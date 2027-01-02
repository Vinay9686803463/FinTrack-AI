from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.finance import Description, Input, Money, PositiveMoney, RequestKey, Title


class ReceiptLineItem(Input):
    description: str = Field(min_length=1, max_length=200)
    quantity: Decimal | None = Field(default=None, ge=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    amount: Decimal | None = Field(default=None, ge=0)


class ReceiptExtraction(Input):
    # Optional review choices. The extraction provider never chooses the posting account.
    title: Title | None = None
    account_id: UUID | None = None
    category_id: UUID | None = None
    merchant_name: str | None = Field(default=None, max_length=200)
    receipt_number: str | None = Field(default=None, max_length=120)
    transaction_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    subtotal: Decimal | None = Field(default=None, ge=0)
    tax: Decimal | None = Field(default=None, ge=0)
    discount: Decimal | None = Field(default=None, ge=0)
    total_amount: Money | None = Field(default=None, ge=0)
    line_items: list[ReceiptLineItem] = Field(default_factory=list)
    suggested_category_id: UUID | None = None
    suggested_category_name: str | None = None
    confidence: str | None = None
    notes: str | None = Field(default=None, max_length=1000)
    warnings: list[str] = Field(default_factory=list)


class ReceiptReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extraction: ReceiptExtraction


class ReceiptConfirmRequest(Input):
    extraction: ReceiptExtraction | None = None
    account_id: UUID
    category_id: UUID
    title: Title
    amount: PositiveMoney
    transaction_date: date
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    description: Description | None = None
    merchant_name: str | None = Field(default=None, max_length=200)
    reference_number: str | None = Field(default=None, max_length=120)
    notes: Description | None = None
    idempotency_key: RequestKey | None = None
