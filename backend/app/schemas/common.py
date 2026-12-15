"""Typy wspólne: dozwolone wartości kolumn z CHECK w 01_schema.sql."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Role = Literal["PRACOWNIK", "KIEROWNIK", "ARCHIWISTA", "KOMISJA", "ADMIN"]
DocumentStatus = Literal["W_PRZYGOTOWANIU", "PRZEKAZANY", "ZARCHIWIZOWANY", "WYPOZYCZONY", "ZNISZCZONY"]
ProtocolStatus = Literal["SZKIC", "WYSLANY", "ZATWIERDZONY", "ODRZUCONY"]
LoanType = Literal["FIZYCZNE", "CYFROWE"]
LoanStatus = Literal["WNIOSEK", "ZATWIERDZONE", "ODRZUCONE", "WYDANE", "ZWROCONE"]
LocationType = Literal["MAGAZYN", "REGAL", "POLKA", "PUDLO"]
ArchivalCategory = Literal["A", "B", "BE", "Bc"]


class Reason(BaseModel):
    """Powód odrzucenia (spisu T3, protokołu brakowania WF.19)."""
    reason: str = Field(min_length=1, max_length=1000, examples=["Brak dokumentu FIN.31.2.2025 w przekazanej paczce"])

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Powód nie może być pusty")
        return v.strip()
