from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.finance import (
    Currency,
    DecimalText,
    Description,
    Input,
    Name,
    PositiveMoney,
    RequestKey,
    Response,
)


class GoalCreate(Input):
    title: Name
    description: Description | None = None
    target_amount: PositiveMoney
    currency: Currency = "INR"
    target_date: date | None = None
    linked_account_id: UUID | None = None
    icon: str | None = Field(default=None, max_length=64)
    color: str | None = Field(default=None, max_length=7)


class GoalUpdate(Input):
    title: Name | None = None
    description: Description | None = None
    target_amount: PositiveMoney | None = None
    target_date: date | None = None
    linked_account_id: UUID | None = None
    icon: str | None = Field(default=None, max_length=64)
    color: str | None = Field(default=None, max_length=7)

    @model_validator(mode="after")
    def has_change(self):
        return self.validate_patch("title", "target_amount")


class GoalContributionCreate(Input):
    account_id: UUID
    amount: PositiveMoney
    contribution_date: date
    contribution_type: str = "DEPOSIT"
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: RequestKey

    @model_validator(mode="after")
    def validate_type(self):
        if self.contribution_type not in {"DEPOSIT", "WITHDRAWAL"}:
            raise ValueError("contribution_type must be DEPOSIT or WITHDRAWAL")
        return self


class GoalContributionResponse(Response):
    id: UUID
    goal_id: UUID
    account_id: UUID
    account_name: str | None = None
    amount: DecimalText
    contribution_date: date
    contribution_type: str
    notes: str | None
    created_at: datetime


class GoalResponse(Response):
    id: UUID
    title: str
    description: str | None
    target_amount: DecimalText
    currency: str
    target_date: date | None
    linked_account_id: UUID | None
    linked_account_name: str | None = None
    icon: str | None
    color: str | None
    status: str
    is_archived: bool
    archived_at: datetime | None
    completed_at: datetime | None
    saved_amount: DecimalText = Decimal("0.00")
    remaining_amount: DecimalText = Decimal("0.00")
    progress_percent: DecimalText = Decimal("0.00")
    estimated_completion_date: date | None = None
    created_at: datetime


class ContributionResult(Response):
    contribution: GoalContributionResponse
    goal: GoalResponse


class ContributionMonth(Response):
    month: date
    deposits: DecimalText
    withdrawals: DecimalText


class GoalSummary(Response):
    currency: str
    goal_count: int
    completed_count: int
    active_count: int
    total_saved: DecimalText
    total_target: DecimalText
    active: list[GoalResponse]
    as_of: date
    contribution_trend: list[ContributionMonth]
