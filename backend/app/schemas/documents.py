"""Dokumenty: edycja metadanych (WF.04) i przeniesienie (WF.09)."""
from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentUpdate(BaseModel):
    """Pełna podmiana pól opisowych dokumentu (PUT)."""
    reference_number: str = Field(min_length=1, max_length=100, examples=["FIN.31.1.2025"])
    title: str = Field(min_length=1, max_length=255, examples=["Faktury zakupowe 2025, I półrocze"])
    sender: str | None = Field(None, max_length=255)
    recipient: str | None = Field(None, max_length=255)
    date_from: date
    date_to: date | None = None
    closed_at: date | None = None


class MoveDocument(BaseModel):
    location_id: UUID = Field(examples=["40000000-0000-0000-0000-000000000005"])
