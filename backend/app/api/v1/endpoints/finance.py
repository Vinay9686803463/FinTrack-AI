from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DB, Verified, csrf
from app.repositories import finance_repository as repo
from app.repositories.user_repository import audit
from app.schemas.finance import (
    Breakdown,
    FinanceSummary,
    MonthlySummary,
    SettingsResponse,
    SettingsUpdate,
)
from app.services import finance_service as finance

router = APIRouter(prefix="/finance", tags=["Finance"], dependencies=[Depends(csrf)])


@router.get("/summary", response_model=FinanceSummary)
def get_summary(
    user: Verified,
    db: DB,
    currency: Annotated[str, Query(pattern="^[A-Z]{3}$")] = "INR",
):
    return finance.summary(db, user.id, currency)


@router.get("/monthly-summary", response_model=list[MonthlySummary])
def get_monthly_summary(
    user: Verified,
    db: DB,
    currency: Annotated[str, Query(pattern="^[A-Z]{3}$")] = "INR",
    months: Annotated[int, Query(ge=1, le=24)] = 6,
):
    return finance.monthly_summaries(db, user.id, currency, months)


@router.get("/breakdown", response_model=list[Breakdown])
def get_breakdown(
    user: Verified,
    db: DB,
    currency: Annotated[str, Query(pattern="^[A-Z]{3}$")] = "INR",
    kind: Annotated[str, Query(pattern="^(INCOME|EXPENSE)$")] = "EXPENSE",
    group_by: Literal["category", "account"] = "category",
):
    return finance.breakdowns(db, user.id, currency, kind, group_by)


@router.get("/settings", response_model=SettingsResponse)
def get_settings(user: Verified, db: DB):
    return finance.settings_payload(repo.settings(db, user.id))


@router.patch("/settings", response_model=SettingsResponse)
def update_settings(data: SettingsUpdate, user: Verified, db: DB):
    current = repo.settings(db, user.id)
    current.theme = data.theme
    audit(db, user, "UPDATE")
    db.commit()
    db.refresh(current)
    return finance.settings_payload(current)
