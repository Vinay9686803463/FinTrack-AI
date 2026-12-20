"""Decimal-safe contracts for the authenticated financial workspace."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
)

Money = Annotated[
    Decimal, Field(max_digits=19, decimal_places=2, allow_inf_nan=False)
]
PositiveMoney = Annotated[Money, Field(gt=0)]
DecimalText = Annotated[
    Decimal,
    PlainSerializer(lambda value: f"{value:.2f}", return_type=str, when_used="json"),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
Icon = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,63}$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
RequestKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]

AccountType = Literal["CASH", "BANK", "SAVINGS", "CREDIT_CARD", "WALLET", "OTHER"]
CategoryType = Literal["INCOME", "EXPENSE"]
Flow = Literal["INCOME", "EXPENSE"]
PaymentMethod = Literal[
    "CASH", "UPI", "CREDIT_CARD", "DEBIT_CARD", "NET_BANKING", "WALLET", "OTHER"
]
Theme = Literal["DARK", "LIGHT", "SYSTEM"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AccountCreate(Input):
    name: Name
    account_type: AccountType
    opening_balance: Money = Decimal("0.00")
    currency: Currency = "INR"
    institution_name: Annotated[str, StringConstraints(max_length=150)] | None = None
    description: Description | None = None
    credit_limit: PositiveMoney | None = None
    color: Color | None = None
    icon: Icon | None = None


class AccountUpdate(Input):
    name: Name | None = None
    account_type: AccountType | None = None
    opening_balance: Money | None = None
    currency: Currency | None = None
    institution_name: Annotated[str, StringConstraints(max_length=150)] | None = None
    description: Description | None = None
    credit_limit: PositiveMoney | None = None
    color: Color | None = None
    icon: Icon | None = None

    @model_validator(mode="after")
    def has_change(self):
        if not self.model_fields_set:
            raise ValueError("No account fields supplied")
        return self


class AccountResponse(Response):
    id: UUID
    name: str
    account_type: str
    opening_balance: DecimalText
    current_balance: DecimalText
    available_balance: DecimalText
    currency: str
    institution_name: str | None
    description: str | None
    credit_limit: DecimalText | None
    color: str | None
    icon: str | None
    is_active: bool
    created_at: datetime


class CategoryCreate(Input):
    name: Name
    category_type: CategoryType
    icon: Icon | None = None
    color: Color | None = None


class CategoryUpdate(Input):
    name: Name | None = None
    icon: Icon | None = None
    color: Color | None = None

    @model_validator(mode="after")
    def has_change(self):
        if not self.model_fields_set:
            raise ValueError("No category fields supplied")
        return self


class CategoryResponse(Response):
    id: UUID
    name: str
    category_type: str
    icon: str | None
    color: str | None
    is_default: bool
    is_active: bool
    usage_count: int


class TransactionCreate(Input):
    account_id: UUID
    category_id: UUID
    transaction_type: Flow
    title: Title
    amount: PositiveMoney
    transaction_date: date
    payment_method: PaymentMethod = "OTHER"
    description: Description | None = None
    merchant_name: Annotated[str, StringConstraints(max_length=200)] | None = None
    reference_number: Annotated[str, StringConstraints(max_length=128)] | None = None
    idempotency_key: RequestKey | None = None


class TransactionUpdate(Input):
    account_id: UUID | None = None
    category_id: UUID | None = None
    transaction_type: Flow | None = None
    title: Title | None = None
    amount: PositiveMoney | None = None
    transaction_date: date | None = None
    payment_method: PaymentMethod | None = None
    description: Description | None = None
    merchant_name: Annotated[str, StringConstraints(max_length=200)] | None = None
    reference_number: Annotated[str, StringConstraints(max_length=128)] | None = None

    @model_validator(mode="after")
    def has_change(self):
        if not self.model_fields_set:
            raise ValueError("No transaction fields supplied")
        return self


class TransactionResponse(Response):
    id: UUID
    account_id: UUID
    account_name: str
    category_id: UUID
    category_name: str
    transaction_type: str
    title: str
    amount: DecimalText
    transaction_date: date
    payment_method: str
    description: str | None
    merchant_name: str | None
    reference_number: str | None
    is_void: bool
    receipt_count: int
    created_at: datetime


class TransferCreate(Input):
    source_account_id: UUID
    destination_account_id: UUID
    amount: PositiveMoney
    transfer_date: date
    description: Description | None = None
    reference_number: Annotated[str, StringConstraints(max_length=128)] | None = None
    idempotency_key: RequestKey


class TransferResponse(Response):
    id: UUID
    source_account_id: UUID
    source_account_name: str
    destination_account_id: UUID
    destination_account_name: str
    amount: DecimalText
    transfer_date: date
    description: str | None
    reference_number: str | None
    idempotency_key: str
    created_at: datetime


class ReceiptResponse(Response):
    id: UUID
    transaction_id: UUID
    original_filename: str
    content_type: str
    size_bytes: int
    processing_status: str
    created_at: datetime


class FinanceSummary(Response):
    currency: str
    total_income: DecimalText
    total_expenses: DecimalText
    net_savings: DecimalText
    savings_percentage: DecimalText
    total_assets: DecimalText
    total_liabilities: DecimalText
    net_worth: DecimalText
    account_count: int
    active_account_count: int
    transaction_count: int


class MonthlySummary(Response):
    month: str
    income: DecimalText
    expenses: DecimalText
    net_savings: DecimalText
    savings_percentage: DecimalText


class Breakdown(Response):
    id: UUID | None
    name: str
    amount: DecimalText


class SettingsUpdate(Input):
    theme: Theme


class SettingsResponse(Response):
    currency: str
    language: str
    timezone: str
    theme: str
