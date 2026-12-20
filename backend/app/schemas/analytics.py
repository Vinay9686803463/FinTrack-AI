"""Read-only analytics contracts. Money and ratios retain two decimal places."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.schemas.finance import Breakdown, Currency, DecimalText, Input, MonthlySummary, Response

Period = Literal[
    "today",
    "yesterday",
    "last_7_days",
    "last_30_days",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "last_3_months",
    "last_6_months",
    "this_year",
    "last_year",
    "custom",
]
Interval = Literal["daily", "weekly", "monthly", "yearly"]


class DashboardFilters(Input):
    interval: Interval | None = None
    currency: Currency | None = None


class Filters(DashboardFilters):
    period: Period | None = None
    start_date: date | None = Field(None, ge=date(1900, 1, 1))
    end_date: date | None = None
    timezone: str | None = Field(None, min_length=1, max_length=64)
    account_id: UUID | None = None
    category_id: UUID | None = None

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def calendar_dates(cls, value):
        if isinstance(value, str) and (len(value) != 10 or value[4] != "-" or value[7] != "-"):
            raise ValueError("Use YYYY-MM-DD")
        return value


class Window(Response):
    start: date
    end: date
    previous_start: date
    previous_end: date
    today: date
    interval: Interval
    timezone: str
    currency: str
    account_id: UUID | None
    category_id: UUID | None


class Change(Response):
    difference: DecimalText | None
    percent: DecimalText | None
    reason: str | None


class Position(Response):
    assets: DecimalText | None
    liabilities: DecimalText | None
    net_worth: DecimalText | None


class Metrics(Position):
    income: DecimalText
    expenses: DecimalText
    net_savings: DecimalText
    savings_rate: DecimalText | None
    daily_expenses: DecimalText
    monthly_income: DecimalText
    monthly_expenses: DecimalText
    transactions: int
    daily_frequency: DecimalText


class Comparison(Response):
    window: Window
    current: Metrics
    previous: Metrics
    changes: dict[str, Change]


class FlowPoint(Response):
    start: date
    end: date
    income: DecimalText
    expenses: DecimalText
    previous_start: date | None
    previous_end: date | None
    previous_income: DecimalText | None
    previous_expenses: DecimalText | None
    cumulative_savings: DecimalText


class WorthPoint(Position):
    end: date


class Day(Response):
    day: date
    expenses: DecimalText
    count: int


class CategorySpend(Response):
    id: UUID | None
    name: str
    color: str | None
    amount: DecimalText
    share: DecimalText
    previous: DecimalText
    change: Change


class Spending(Response):
    categories: list[CategorySpend]
    slices: list[CategorySpend]


class AccountStats(Response):
    id: UUID
    name: str
    account_type: str
    is_active: bool
    opened: date
    balance: DecimalText | None
    transactions: int
    income: DecimalText
    expenses: DecimalText


class Entry(Response):
    id: UUID
    title: str
    account_name: str
    category_name: str | None
    transaction_type: str
    transaction_date: date
    amount: DecimalText
    description: str | None


class DashboardExtras(Response):
    monthly: list[MonthlySummary]
    all_time_accounts: list[Breakdown]
    all_time_categories: list[Breakdown]
    all_time_income: DecimalText
    all_time_expenses: DecimalText
    all_time_savings: DecimalText
    recent: list[Entry]


class Overview(Comparison, Spending):
    currencies: list[str]
    accounts: list[AccountStats]
    series: list[FlowPoint]
    worth: list[WorthPoint]
    calendar: list[Day]
    top_expenses: list[Entry]
    dashboard: DashboardExtras | None = None
