"""hasla, tokeny JWT i sprawdzanie rol"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from app.config import TOKEN_EXPIRE_HOURS, TOKEN_SECRET
from app.db import get_conn, run

ALGORITHM = "HS256"

# role z tabeli users (CHECK w 01_schema.sql)
PRACOWNIK, KIEROWNIK, ARCHIWISTA, KOMISJA, ADMIN = "PRACOWNIK", "KIEROWNIK", "ARCHIWISTA", "KOMISJA", "ADMIN"
STAFF_ROLES = (ARCHIWISTA, KOMISJA, ADMIN)       # widzą dokumenty wszystkich wydziałów (T11)
REPORT_ROLES = (KIEROWNIK, ARCHIWISTA, ADMIN)    # raporty T9, T10 (WNF.12)

MAX_PASSWORD_BYTES = 72  # bcrypt bierze pod uwagę najwyżej 72 bajty hasła

# skrót do porównania, gdy konto nie istnieje: logowanie trwa wtedy tyle samo,
# więc po czasie odpowiedzi nie da się zgadnąć, które loginy istnieją
_DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt(rounds=12)).decode()

# wyciąga token z nagłówka "Authorization: Bearer ..."; tokenUrl mówi Swaggerowi, gdzie się logować
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(password: str) -> str:
    """Skrót bcrypt nowego hasła (WNF.08)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    """Sprawdza hasło z formularza ze skrótem bcrypt z bazy (WNF.08)."""
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    # konto zanonimizowane (WF.26) albo nieistniejące: liczymy bcrypt na atrapie i zwracamy False
    matches = bcrypt.checkpw(raw, (password_hash or _DUMMY_HASH).encode("utf-8"))
    return matches and password_hash is not None

def create_access_token(user_id) -> str:
    """tworzy token JWT z id użytkownika i datą wygaśnięcia"""
    expire = datetime.now(tz=timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS)
    payload = {"sub": str(user_id), "exp": expire}
    return jwt.encode(payload, TOKEN_SECRET, algorithm=ALGORITHM)

def _unauthorized(detail: str) -> HTTPException:
    """zwraca wyjątek 401"""
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})

def get_current_user(token: str = Depends(oauth2_scheme), conn=Depends(get_conn)) -> dict:
    """zwraca aktualnego użytkownika na podstawie tokena lub 401"""
    try:
        payload = jwt.decode(token, TOKEN_SECRET, algorithms=[ALGORITHM])
        user_id = UUID(payload.get("sub") or "")
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token wygasł")
    except (jwt.InvalidTokenError, ValueError):
        raise _unauthorized("Nieprawidłowy token")

    user = run(conn, "auth_get_user_by_id", user_id=user_id).fetchone()
    if not user or not user["is_active"]:
        raise _unauthorized("Użytkownik nie istnieje")
    return user

def require_role(*roles: str):
    """sprawdza, czy użytkownik ma odpowiednie uprawnienia"""
    def checker(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in roles:
            raise HTTPException(status_code=403, detail="Brak uprawnień")
        return user
    return checker


def can_see_department(user: dict, department_id) -> bool:
    """Kontrola dostępu z T11 (WB.14): archiwista, komisja i administrator widzą wszystko,
    pozostali tylko dokumenty swojego wydziału."""
    return user["role"] in STAFF_ROLES or user["department_id"] == department_id
