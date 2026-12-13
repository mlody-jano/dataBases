from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from . import db
from .config import settings

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

PRACOWNIK, KIEROWNIK, ARCHIWISTA, KOMISJA, ADMIN = "PRACOWNIK", "KIEROWNIK", "ARCHIWISTA", "KOMISJA", "ADMIN"
DEPARTMENT_ROLES = (PRACOWNIK, KIEROWNIK)           # widzą tylko własny wydział (T11, WF.21)
STAFF_ROLES = (ARCHIWISTA, KOMISJA, ADMIN)          # widzą wszystkie dokumenty (T11)
REPORT_ROLES = (KIEROWNIK, ARCHIWISTA, ADMIN)       # WNF.12

MAX_PASSWORD_BYTES = 72  # ograniczenie algorytmu bcrypt (WNF.08)
_DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt(rounds=12)).decode()


def hash_password(password: str) -> str:
    raw = password.encode()
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError("Hasło może mieć najwyżej 72 bajty")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), (hashed or _DUMMY_HASH).encode()) and hashed is not None
    except ValueError:
        return False


def create_access_token(user_id: UUID) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=settings.jwt_expire_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


@dataclass
class CurrentUser:
    id: UUID
    username: str
    role: str
    department_id: UUID
    first_name: str
    last_name: str

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


def get_current_user(token: str = Depends(oauth2_scheme)) -> CurrentUser:
    """Token niesie tylko identyfikator. Rolę i aktywność konta czytamy z bazy przy każdym żądaniu (WNF.09)."""
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Nieprawidłowy lub wygasły token", headers={"WWW-Authenticate": "Bearer"}
    )
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        user_id = UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    row = db.query_one(
        "SELECT id, username, role, department_id, first_name, last_name FROM users WHERE id = %s AND is_active",
        (user_id,),
    )
    if row is None:
        raise unauthorized
    return CurrentUser(**row)


def require_roles(*roles: str):
    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Brak uprawnień do tej operacji")
        return user

    return dependency