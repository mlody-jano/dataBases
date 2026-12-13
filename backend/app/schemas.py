from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .security import MAX_PASSWORD_BYTES

Role = Literal["PRACOWNIK", "KIEROWNIK", "ARCHIWISTA", "KOMISJA", "ADMIN"]
LoanType = Literal["FIZYCZNE", "CYFROWE"]
LoanStatus = Literal["WNIOSEK", "ZATWIERDZONE", "ODRZUCONE", "WYDANE", "ZWROCONE"]
DocumentStatus = Literal["W_PRZYGOTOWANIU", "PRZEKAZANY", "ZARCHIWIZOWANY", "WYPOZYCZONY", "ZNISZCZONY"]
ProtocolType = Literal["PRZEKAZANIE", "BRAKOWANIE"]
ProtocolStatus = Literal["SZKIC", "WYSLANY", "ZATWIERDZONY", "ODRZUCONY"]
LocationType = Literal["MAGAZYN", "REGAL", "POLKA", "PUDLO"]
ArchivalCategory = Literal["A", "B", "BE", "Bc"]


def _password_ok(v: str) -> str:
    if not v:
        raise ValueError("Hasło nie może być puste")
    if len(v.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError("Hasło może mieć najwyżej 72 bajty")
    return v


class DocumentUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    reference_number: str | None = Field(None, min_length=1, max_length=100)
    sender: str | None = Field(None, max_length=255)
    recipient: str | None = Field(None, max_length=255)
    date_from: date | None = None
    date_to: date | None = None
    closed_at: date | None = None


class MoveDocument(BaseModel):
    location_id: UUID


class TransferCreate(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=1000)


class AcceptTransfer(BaseModel):
    location_id: UUID


class Reason(BaseModel):
    reason: str = Field(min_length=1)


class LoanCreate(BaseModel):
    document_id: UUID
    loan_type: LoanType


class LocationCreate(BaseModel):
    type: LocationType
    name: str = Field(min_length=1, max_length=100)
    parent_id: UUID | None = None


class LocationUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    is_active: bool | None = None
    is_full: bool | None = None


class JrwaCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=255)
    parent_id: UUID | None = None
    archival_category: ArchivalCategory | None = None
    retention_years: int | None = Field(None, gt=0)


class JrwaUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    archival_category: ArchivalCategory | None = None
    retention_years: int | None = Field(None, gt=0)
    is_active: bool | None = None


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    role: Role
    department_id: UUID

    _check_password = field_validator("password")(_password_ok)


class UserUpdate(BaseModel):
    role: Role | None = None
    department_id: UUID | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: str

    _check_password = field_validator("password")(_password_ok)
