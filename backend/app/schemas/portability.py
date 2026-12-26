from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.finance import Currency, Input, Money, Response


class Mapping(Input):
    columns: dict[str, str] = Field(default_factory=dict, max_length=10)
    accounts: dict[str, UUID] = Field(default_factory=dict, max_length=500)
    categories: dict[str, UUID] = Field(default_factory=dict, max_length=500)


class ImportLine(Response):
    number: int
    status: str
    error: str | None = None
    account: str
    category: str
    date: str
    type: str
    amount: str
    currency: str
    description: str
    tags: str = ""
    reference: str = ""
    suggested_category_id: UUID | None = None
    suggested_category_name: str | None = None
    suggestion_confidence: str | None = None
    suggestion_explanation: str | None = None
    suggestion_source: str | None = None


class Preview(Response):
    id: UUID | None
    headers: list[str]
    rows: list[ImportLine]
    missing: list[str]
    seen_file: bool


class Confirm(Input):
    import_possible: list[int] = Field(default_factory=list, max_length=500)
    skip: list[int] = Field(default_factory=list, max_length=500)
    category_overrides: dict[int, UUID] = Field(default_factory=dict, max_length=500)


class Batch(Response):
    id: UUID
    file_name: str
    status: str
    total_rows: int
    failed_rows: int
    imported_rows: int
    duplicate_rows: int
    summary: str | None
    created_at: datetime


class Export(Input):
    date_from: date | None = None
    date_to: date | None = None
    account_id: UUID | None = None
    category_id: UUID | None = None
    currency: Currency | None = None
    tag_id: UUID | None = None
    source: Literal["IMPORT", "MANUAL", "RECURRING", "SUBSCRIPTION", "BILL"] | None = None
    kind: Literal["INCOME", "EXPENSE", "TRANSFER"] | None = None
    search: str | None = Field(None, max_length=100)
    min_amount: Annotated[Money, Field(ge=0)] | None = None
    max_amount: Annotated[Money, Field(ge=0)] | None = None
    include_void: bool = False
    void_only: bool = False
    include_transfers: bool = True
    selected: list[UUID] = Field(default_factory=list, max_length=100)
    sort: Literal["date", "title", "amount", "created"] = "date"
    order: Literal["asc", "desc"] = "desc"


class PdfFilters(Input):
    start_date: date | None = Field(None, ge=date(1900, 1, 1))
    end_date: date | None = None
    currency: Currency | None = None
    account_id: UUID | None = None
    category_id: UUID | None = None
    report: Literal[
        "monthly",
        "annual",
        "custom",
        "statement",
        "income",
        "expenses",
        "categories",
        "accounts",
        "transactions",
        "cashflow",
        "budgets",
        "goals",
        "forecast",
        "anomalies",
        "savings",
        "commitments",
    ] = "monthly"
