"""Forecasting API: deterministic, owner-scoped financial projections."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import DB, Verified
from app.services import forecasting_service as fs

router = APIRouter(prefix="/forecast", tags=["Forecasting"])

Months = Annotated[int, Query(ge=1, le=24)]
Currency = Annotated[str, Query(pattern=r"^[a-zA-Z]{3}$")]
Method = Annotated[Literal["moving_average", "weighted_ma", "trend"], Query()]
Window = Annotated[int, Query(ge=1, le=12)]


@router.get("/summary", response_model=dict)
def forecast_summary(
    db: DB,
    user: Verified,
    months: Months = 6,
    currency: Currency = "INR",
    method: Method = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
):
    return fs.forecast_summary(
        db,
        user.id,
        months=months,
        currency=currency.upper(),
        method=method,
        account_id=account_id,
        category_id=category_id,
    )


@router.get("/monthly-expenses", response_model=dict)
def monthly_expenses(
    db: DB,
    user: Verified,
    months: Months = 6,
    currency: Currency = "INR",
    method: Method = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
):
    result = fs.forecast_monthly_expenses(
        db,
        user.id,
        months=months,
        currency=currency.upper(),
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    return {
        "forecast": {str(k): str(v) for k, v in result.items()},
        "method": method,
        "months": months,
        "currency": currency.upper(),
    }


@router.get("/monthly-income", response_model=dict)
def monthly_income(
    db: DB,
    user: Verified,
    months: Months = 6,
    currency: Currency = "INR",
    method: Method = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
):
    result = fs.forecast_monthly_income(
        db,
        user.id,
        months=months,
        currency=currency.upper(),
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    return {
        "forecast": {str(k): str(v) for k, v in result.items()},
        "method": method,
        "months": months,
        "currency": currency.upper(),
    }


@router.get("/cashflow", response_model=dict)
def cashflow(
    db: DB,
    user: Verified,
    months: Months = 6,
    currency: Currency = "INR",
    method: Method = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
):
    result = fs.forecast_cashflow(
        db,
        user.id,
        months=months,
        currency=currency.upper(),
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    return {
        "forecast": {str(k): {kk: str(vv) for kk, vv in v.items()} for k, v in result.items()},
        "method": method,
        "months": months,
        "currency": currency.upper(),
    }


@router.get("/account-balances", response_model=dict)
def account_balances(
    db: DB,
    user: Verified,
    months: Months = 6,
    currency: Currency = "INR",
    method: Method = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
):
    result = fs.forecast_account_balance(
        db,
        user.id,
        months=months,
        currency=currency.upper(),
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    return {
        "forecast": {str(k): str(v) for k, v in result.items()},
        "method": method,
        "months": months,
        "currency": currency.upper(),
    }


@router.get("/savings-goal/{goal_id}", response_model=dict)
def savings_goal_progress(
    db: DB,
    user: Verified,
    goal_id: UUID,
    months: Months = 12,
):
    result = fs.forecast_savings_goal_progress(db, user.id, goal_id=goal_id, months=months)
    if not result:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Savings goal not found")
    return {
        "forecast": {str(k): str(v) for k, v in result.items()},
        "goal_id": str(goal_id),
        "months": months,
    }


@router.get("/backtest", response_model=dict)
def backtest(
    db: DB,
    user: Verified,
    currency: Currency = "INR",
    method: Method = "weighted_ma",
    window: Window = 3,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
):
    return fs.backtest_expenses(
        db,
        user.id,
        currency=currency.upper(),
        method=method,
        window=window,
        account_id=account_id,
        category_id=category_id,
    )
