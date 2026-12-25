from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ReceiptLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1, max_length=200)
    quantity: Decimal | None = Field(default=None, ge=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    amount: Decimal | None = Field(default=None, ge=0)


class ReceiptExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_name: str | None = Field(default=None, max_length=200)
    receipt_number: str | None = Field(default=None, max_length=120)
    transaction_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    subtotal: Decimal | None = Field(default=None, ge=0)
    tax: Decimal | None = Field(default=None, ge=0)
    discount: Decimal | None = Field(default=None, ge=0)
    total_amount: Decimal | None = Field(default=None, ge=0)
    line_items: list[ReceiptLineItem] = Field(default_factory=list)
    suggested_category_id: UUID | None = None
    suggested_category_name: str | None = None
    confidence: str | None = None
    notes: str | None = Field(default=None, max_length=1000)
    warnings: list[str] = Field(default_factory=list)


class ReceiptReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extraction: ReceiptExtraction


class ReceiptConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: UUID
    category_id: UUID
    title: str = Field(min_length=1, max_length=200)
    amount: Decimal = Field(gt=0)
    transaction_date: date
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    description: str | None = Field(default=None, max_length=2000)
    merchant_name: str | None = Field(default=None, max_length=200)
    reference_number: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
