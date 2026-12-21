from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, model_validator

from app.schemas.finance import (
    Currency,
    DecimalText,
    Input,
    Name,
    PositiveMoney,
    Response,
)

PeriodType = Literal["WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL", "CUSTOM"]


class BudgetAllocationInput(Input):
    category_id: UUID
    amount: PositiveMoney


class BudgetCreate(Input):
    name: Name = "Budget"
    category_id: UUID | None = None
    amount: PositiveMoney
    currency: Currency = "INR"
    period_type: PeriodType = "MONTHLY"
    start_date: date
    end_date: date
    rollover_enabled: bool = False
    rollover_cap: PositiveMoney | None = None
    alert_thresholds: list[StrictInt] = Field(
        default_factory=lambda: [50, 75, 90, 100], min_length=1, max_length=20
    )

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date or self.end_date.year == 9999:
            raise ValueError("end_date must be on or after start_date")
        for t in self.alert_thresholds:
            if t < 1 or t > 1000:
                raise ValueError("threshold must be between 1 and 1000")
        if len(set(self.alert_thresholds)) != len(self.alert_thresholds):
            raise ValueError("duplicate thresholds")
        return self


class BudgetUpdate(Input):
    name: Name | None = None
    amount: PositiveMoney | None = None
    rollover_enabled: bool | None = None
    rollover_cap: PositiveMoney | None = None
    alert_thresholds: list[StrictInt] | None = Field(None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def has_change(self):
        self.validate_patch("name", "amount", "rollover_enabled", "alert_thresholds")
        if self.alert_thresholds is not None:
            for t in self.alert_thresholds:
                if t < 1 or t > 1000:
                    raise ValueError("threshold must be between 1 and 1000")
            if len(set(self.alert_thresholds)) != len(self.alert_thresholds):
                raise ValueError("duplicate thresholds")
        return self


class BudgetResponse(Response):
    id: UUID
    name: str
    category_id: UUID | None
    category_name: str | None = None
    amount: DecimalText
    currency: str
    period_type: str
    start_date: date
    end_date: date
    rollover_enabled: bool
    rollover_amount: DecimalText
    rollover_cap: DecimalText | None
    unallocated_amount: DecimalText
    is_archived: bool
    archived_at: datetime | None
    alert_thresholds: list[int] = Field(default_factory=list)
    spent_amount: DecimalText = Decimal("0.00")
    effective_amount: DecimalText = Decimal("0.00")
    remaining_amount: DecimalText = Decimal("0.00")
    utilization_percent: DecimalText = Decimal("0.00")
    is_overspent: bool = False
    created_at: datetime


class BudgetAllocationResponse(Response):
    id: UUID
    budget_id: UUID
    category_id: UUID
    category_name: str | None = None
    amount: DecimalText
    spent_amount: DecimalText
    remaining_amount: DecimalText
    utilization_percent: DecimalText
    is_active: bool


class BudgetAllocationUpdate(Input):
    allocations: list[BudgetAllocationInput] = Field(max_length=100)


class Rollover(Input):
    period_end: date


class BudgetPeriodRecordResponse(Response):
    id: UUID
    budget_id: UUID
    start_date: date
    end_date: date
    allocated_amount: DecimalText
    rollover_in: DecimalText
    rollover_out: DecimalText | None
    effective_amount: DecimalText
    spent_amount: DecimalText
    currency: str
    is_closed: bool
    remaining_amount: DecimalText = Decimal("0.00")
    utilization_percent: DecimalText = Decimal("0.00")


class BudgetSummary(Response):
    currency: str
    budget_count: int
    active_count: int
    total_allocated: DecimalText
    total_spent: DecimalText
    total_remaining: DecimalText
    overspent_count: int
    utilization_percent: DecimalText | None
    items: list[BudgetResponse]


class SpendingPoint(Response):
    day: date
    spent_amount: DecimalText


class Comparison(Response):
    currency: str
    periods: list[BudgetPeriodRecordResponse]
    previous_start: date | None
    previous_end: date | None
    previous_spent: DecimalText | None
    spending_change: DecimalText | None
    trend: list[SpendingPoint]
