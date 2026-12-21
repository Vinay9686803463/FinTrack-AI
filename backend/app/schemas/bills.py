from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.finance import (
    Currency,
    DecimalText,
    Description,
    Input,
    PositiveMoney,
    Response,
    Title,
)
from app.schemas.schedules import Day, Frequency, Notice, Provider, ScheduleView, SubscriptionView

BillType = Literal[
    "ELECTRICITY",
    "WATER",
    "INTERNET",
    "MOBILE",
    "RENT",
    "INSURANCE",
    "LOAN",
    "CREDIT_CARD",
    "TRANSFER",
    "CUSTOM",
]


class BillInput(Input):
    title: Title
    bill_type: BillType = "CUSTOM"
    provider: Provider | None = None
    notes: Description | None = None
    account_id: UUID
    destination_account_id: UUID | None = None
    category_id: UUID | None = None
    currency: Currency = "INR"
    amount: PositiveMoney
    due_date: Day
    frequency: Frequency | None = None
    reminder_days: list[Notice] = Field(default_factory=lambda: [3, 0], max_length=10)

    @model_validator(mode="after")
    def payment(self):
        if self.bill_type in ("CREDIT_CARD", "TRANSFER"):
            if (
                not self.destination_account_id
                or self.category_id
                or self.destination_account_id == self.account_id
            ):
                raise ValueError("Choose another account for repayment")
        elif not self.category_id or self.destination_account_id:
            raise ValueError("An expense category is required")
        return self


class BillView(Response):
    id: UUID
    series_id: UUID | None
    title: str
    bill_type: str
    provider: str | None
    notes: str | None
    account_id: UUID | None
    destination_account_id: UUID | None
    category_id: UUID | None
    currency: str
    amount: DecimalText
    due_date: date
    next_due_date: date | None
    frequency: str | None
    reminder_days: str
    status: str
    paid_at: datetime | None
    payment_transaction_id: UUID | None
    payment_transfer_id: UUID | None
    created_at: datetime
    updated_at: datetime


class Upcoming(Response):
    bills: list[BillView]
    overdue: int
    subscriptions: list[SubscriptionView]
    recurring: list[ScheduleView]
