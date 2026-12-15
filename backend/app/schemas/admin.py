"""Administracja: konta (WF.20), klasy JRWA (WF.02), lokalizacje (WF.05)."""
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ArchivalCategory, LocationType, Role
from app.security import MAX_PASSWORD_BYTES


def _password_ok(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Hasło musi mieć co najmniej 8 znaków")
    if len(v.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("Hasło może mieć najwyżej 72 bajty (ograniczenie bcrypt)")
    return v


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=50, examples=["tnowicki"])
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+$", examples=["tomasz.nowicki@firma.pl"])
    password: str = Field(examples=["Archiwum123!"])
    first_name: str = Field(min_length=1, max_length=100, examples=["Tomasz"])
    last_name: str = Field(min_length=1, max_length=100, examples=["Nowicki"])
    role: Role
    department_id: UUID = Field(examples=["10000000-0000-0000-0000-000000000001"])

    _check_password = field_validator("password")(_password_ok)


class UserUpdate(BaseModel):
    """Pole pominięte = bez zmian."""
    role: Role | None = None
    department_id: UUID | None = None


class PasswordReset(BaseModel):
    password: str

    _check_password = field_validator("password")(_password_ok)


class JrwaCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20, examples=["33"])
    name: str = Field(min_length=1, max_length=255, examples=["Umowy z kontrahentami"])
    parent_id: UUID | None = Field(None, examples=["30000000-0000-0000-0000-000000000005"])
    archival_category: ArchivalCategory | None = Field(None, examples=["B"])
    retention_years: int | None = Field(None, gt=0, examples=[10])


class JrwaUpdate(BaseModel):
    """Pełna podmiana (PUT): kategoria i okres przechowywania zmieniają się razem."""
    name: str = Field(min_length=1, max_length=255)
    archival_category: ArchivalCategory | None = None
    retention_years: int | None = Field(None, gt=0)
    is_active: bool = True


class LocationCreate(BaseModel):
    type: LocationType = Field(examples=["PUDLO"])
    name: str = Field(min_length=1, max_length=100, examples=["Pudło P-1000"])
    parent_id: UUID | None = Field(None, examples=["40000000-0000-0000-0000-000000000003"])


class LocationUpdate(BaseModel):
    """Pole pominięte = bez zmian."""
    name: str | None = Field(None, min_length=1, max_length=100)
    is_full: bool | None = None
    is_active: bool | None = None
