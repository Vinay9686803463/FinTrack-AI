from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.finance import (
    Currency,
    DecimalText,
    Description,
    Flow,
    Input,
    PositiveMoney,
    Response,
    Title,
)

Frequency = Literal["DAILY", "WEEKLY", "BIWEEKLY", "MONTHLY", "QUARTERLY", "HALF_YEARLY", "YEARLY"]
Day = Annotated[date, Field(ge=date(1900, 1, 1), le=date(2200, 12, 31))]
Notice = Annotated[int, Field(ge=0, le=365)]
Provider = Annotated[str, Field(max_length=120)]


class Listing(Input):
    search: str = Field("", max_length=100)
    status: str | None = Field(None, max_length=16)
    currency: Currency | None = None
    account_id: UUID | None = None
    category_id: UUID | None = None
    id: UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    sort: Literal["date", "amount", "title"] = "date"
    order: Literal["asc", "desc"] = "asc"
    page: int = Field(1, ge=1, le=1000000)
    page_size: int = Field(20, ge=1, le=100)


class ScheduleInput(Input):
    title: Title
    description: Description | None = None
    transaction_type: Flow
    account_id: UUID
    category_id: UUID
    currency: Currency = "INR"
    amount: PositiveMoney
    frequency: Frequency
    interval_count: int = Field(1, ge=1, le=365)
    start_date: Day
    end_date: Day | None = None
    mode: Literal["MANUAL", "AUTOMATIC"] = "MANUAL"
    reminder_days_before: Notice = 1

    @model_validator(mode="after")
    def dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("Invalid end date")
        return self


class SubscriptionInput(Input):
    name: Title = Field(max_length=120)
    provider: Provider | None = None
    notes: Description | None = None
    account_id: UUID
    category_id: UUID
    currency: Currency = "INR"
    amount: PositiveMoney = Field(lt=10**12)
    billing_cycle: Frequency
    mode: Literal["MANUAL", "AUTOMATIC"] = "MANUAL"
    start_date: Day
    next_renewal_date: Day
    trial_end_date: Day | None = None
    reminder_days_before: Notice = 3

    @model_validator(mode="after")
    def dates(self):
        if (
            not self.start_date
            <= (self.trial_end_date or self.start_date)
            <= self.next_renewal_date
        ):
            raise ValueError("Check start, trial and renewal dates")
        return self


class ScheduleView(Response):
    id: UUID
    title: str
    description: str | None
    transaction_type: Flow
    account_id: UUID
    category_id: UUID
    currency: str
    amount: DecimalText
    frequency: str
    interval_count: int
    mode: str
    status: str
    start_date: date
    end_date: date | None
    next_execution_date: date | None
    last_execution_date: date | None
    reminder_days_before: int
    timezone: str
    created_at: datetime
    updated_at: datetime


class SubscriptionView(Response):
    id: UUID
    linked_recurring_transaction_id: UUID | None
    name: str
    provider: str | None
    notes: str | None
    amount: DecimalText
    currency: str
    billing_cycle: str
    mode: str
    account_id: UUID | None
    category_id: UUID | None
    next_renewal_date: date | None
    start_date: date
    trial_end_date: date | None
    cancellation_date: date | None
    status: str
    reminder_days_before: int


class Costs(Response):
    active: int
    monthly: DecimalText
    annual: DecimalText
    categories: dict[str, DecimalText]
    paid: dict[str, DecimalText]


class OccurrenceInput(Input):
    scheduled_date: date
    skip: bool = False


class OccurrenceView(Response):
    id: UUID
    scheduled_date: date
    status: str
    transaction_id: UUID | None
    processed_at: datetime | None
    error_message: str | None
