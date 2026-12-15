"""Spisy zdawczo-odbiorcze (T2, T3)."""
from uuid import UUID

from pydantic import BaseModel, Field


class TransferCreate(BaseModel):
    document_ids: list[UUID] = Field(
        min_length=1, max_length=1000,
        examples=[["50000000-0000-0000-0000-000000000007", "50000000-0000-0000-0000-000000000008"]],
    )


class AcceptTransfer(BaseModel):
    location_id: UUID = Field(examples=["40000000-0000-0000-0000-000000000004"])
