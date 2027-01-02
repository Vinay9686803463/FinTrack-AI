"""Decimal-safe contracts for the authenticated financial workspace."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
)


def exact_money(value):
    # JSON fractions would already have lost precision when decoded as a float.
    if isinstance(value, float | bool):
        raise ValueError("Use a decimal string for money")
    return value


Money = Annotated[
    Decimal,
    Field(max_digits=19, decimal_places=2, allow_inf_nan=False),
    BeforeValidator(exact_money),
]
PositiveMoney = Annotated[Money, Field(gt=0)]
DecimalText = Annotated[
    Decimal,
    PlainSerializer(lambda value: f"{value:.2f}", return_type=str, when_used="json"),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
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

    @model_validator(mode="after")
    def valid_text(self):
        if any(isinstance(value, str) and "\x00" in value for value in self.__dict__.values()):
            raise ValueError("Unsupported control character")
        return self

    def validate_patch(self, *required):
        if not self.model_fields_set or any(
            getattr(self, name) is None for name in self.model_fields_set.intersection(required)
        ):
            raise ValueError("Supply changes without clearing required fields")
        return self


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
        return self.validate_patch("name", "account_type", "currency", "opening_balance")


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
        return self.validate_patch("name")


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
    reference_number: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=128)] | None
    ) = None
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
    reference_number: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=128)] | None
    ) = None

    @model_validator(mode="after")
    def has_change(self):
        return self.validate_patch(
            "account_id",
            "category_id",
            "transaction_type",
            "title",
            "amount",
            "transaction_date",
            "payment_method",
        )


class TransactionResponse(Response):
    id: UUID
    source: str
    account_id: UUID
    account_name: str
    currency: str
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
    voided_at: datetime | None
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
    currency: str
    amount: DecimalText
    transfer_date: date
    description: str | None
    reference_number: str | None
    idempotency_key: str
    is_reversal: bool
    reversed: bool
    created_at: datetime


class Page[T](Response):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class Activity(TransactionResponse):
    """In history a transfer has a destination rather than a category."""

    category_id: UUID | None
    category_name: str | None
    payment_method: str | None
    destination_account_id: UUID | None
    destination_account_name: str | None
    month: str
    tag_ids: list[UUID] = Field(default_factory=list)


class CurrencyTotals(Response):
    currency: str
    income: DecimalText
    expenses: DecimalText


class History(Page[Activity]):
    totals: list[CurrencyTotals]


class ReceiptResponse(Response):
    id: UUID
    transaction_id: UUID
    original_filename: str
    content_type: str
    size_bytes: int
    processing_status: str
    merchant_name: str | None
    extracted_date: date | None
    extracted_amount: DecimalText | None
    extracted_data: dict | None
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
    today: date
