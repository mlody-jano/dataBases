"""hasla, tokeny JWT i sprawdzanie rol"""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from app.config import TOKEN_EXPIRE_HOURS, TOKEN_SECRET
from app.db import get_conn, run

ALGORITHM = "HS256"

# wyciąga token z nagłówka "Authorization: Bearer ..."; tokenUrl mówi Swaggerowi, gdzie się logować
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def verify_password(password: str, password_hash: str | None) -> bool:
    """Sprawdza hasło z formularza ze skrótem bcrypt z bazy (WNF.08)."""
    if password_hash is None:          # konto zanonimizowane (WF.26) nie ma hasła
        return False
    if len(password.encode("utf-8")) > 72:
        return False
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))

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
        user_id = payload.get("sub")
        if user_id is None:
            raise _unauthorized("Nieprawidłowy token")
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token wygasł")
    except jwt.InvalidTokenError:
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
