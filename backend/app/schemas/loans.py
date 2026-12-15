"""Wypożyczenia (T4)."""
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import LoanType


class LoanCreate(BaseModel):
    document_id: UUID = Field(examples=["50000000-0000-0000-0000-000000000003"])
    loan_type: LoanType = Field(examples=["FIZYCZNE"])
