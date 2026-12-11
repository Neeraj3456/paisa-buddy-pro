"""Pydantic models shared by the vision pipeline, agent tools and API."""
from datetime import date as _date
from datetime import datetime
from typing import List

from pydantic import BaseModel, Field, field_validator

from pipeline.config import CATEGORIES

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y")


def normalize_date(value) -> str:
    """Return an ISO date string; fall back to today when missing or unparseable."""
    text = str(value or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return _date.today().isoformat()


class ReceiptItem(BaseModel):
    name: str
    quantity: float = Field(1, gt=0)
    price: float = Field(0, ge=0, description="Line total in the receipt currency")


class Receipt(BaseModel):
    """Structured output of the vision LLM (validated before anything is saved)."""

    merchant: str = Field("Unknown", description="Shop / restaurant / service name")
    date: str = Field("", validate_default=True, description="Purchase date, ISO YYYY-MM-DD if possible")
    items: List[ReceiptItem] = Field(default_factory=list)
    total: float = Field(..., ge=0, description="Grand total paid")
    currency: str = "PKR"
    category: str = Field("Other", description=f"One of: {', '.join(CATEGORIES)}")

    @field_validator("date", mode="before")
    @classmethod
    def _date(cls, v):
        return normalize_date(v)

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, v):
        lookup = {c.lower(): c for c in CATEGORIES}
        return lookup.get(str(v or "").strip().lower(), "Other")

    @field_validator("merchant", mode="before")
    @classmethod
    def _merchant(cls, v):
        return (str(v).strip() if v else "") or "Unknown"


class ExpenseIn(Receipt):
    note: str = ""


class ExpenseOut(ExpenseIn):
    id: int


class BudgetIn(BaseModel):
    category: str
    monthly_limit: float = Field(..., gt=0)

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, v):
        lookup = {c.lower(): c for c in CATEGORIES}
        key = str(v or "").strip().lower()
        if key not in lookup:
            raise ValueError(f"category must be one of {CATEGORIES}")
        return lookup[key]


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field("default", max_length=64)
