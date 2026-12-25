from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DB, Verified
from app.services import forecasting_service as fs
from app.services.ai_service import AIUnavailable


router = APIRouter(prefix="/forecast", tags=["Forecasting"])


def _ensure_ai_available(request: Request) -> None:
    """Guard: if AI is not configured/consent is missing, raise 503 for AI-reliant methods."""
    ai = getattr(request.app.state, "ai", None)
    if ai is None:
        raise AIUnavailable("Forecasting service is temporarily unavailable.")


@router.get("/monthly-expenses", response_model=dict)
def monthly_expenses(
    db: DB,
    user: Verified,
    months: int = Query(default=6, ge=1, le=24),
    currency: str = Query(default="INR"),
    method: str = Query(default="weighted_ma", pattern="^(moving_average|weighted_ma|trend)$"),
):
    """Forecast monthly expenses for the next N months.

    Methods:
    - moving_average: simple moving average over available history
    - weighted_ma: weighted moving average (more recent months higher weight)
    - trend: linear trend extrapolation
    """
    try:
        result = fs.forecast_monthly_expenses(
            db, user.id, months=months, currency=currency, method=method
        )
        return {"forecast": result, "method": method, "months": months}
    except Exception as exc:
        raise AIUnavailable(str(exc)) from exc


@router.get("/monthly-income", response_model=dict)
def monthly_income(
    db: DB,
    user: Verified,
    months: int = Query(default=6, ge=1, le=24),
    currency: str = Query(default="INR"),
    method: str = Query(default="weighted_ma", pattern="^(moving_average|weighted_ma|trend)$"),
):
    """Forecast monthly income for the next N months."""
    try:
        result = fs.forecast_monthly_income(
            db, user.id, months=months, currency=currency, method=method
        )
        return {"forecast": result, "method": method, "months": months}
    except Exception as exc:
        raise AIUnavailable(str(exc)) from exc


@router.get("/account-balances", response_model=dict)
def account_balances(
    db: DB,
    user: Verified,
    months: int = Query(default=6, ge=1, le=24),
    currency: str = Query(default="INR"),
):
    """Forecast account balance for the next N months."""
    try:
        result = fs.forecast_account_balance(db, user.id, months=months, currency=currency)
        return {"forecast": result, "months": months, "currency": currency}
    except Exception as exc:
        raise AIUnavailable(str(exc)) from exc


@router.get("/savings-goal/{goal_id}", response_model=dict)
def savings_goal_progress(
    db: DB,
    user: Verified,
    goal_id: UUID,
    months: int = Query(default=12, ge=1, le=24),
):
    """Forecast savings goal progress over N months."""
    try:
        result = fs.forecast_savings_goal_progress(db, user.id, goal_id=goal_id, months=months)
        return {"forecast": result, "goal_id": str(goal_id), "months": months}
    except Exception as exc:
        raise AIUnavailable(str(exc)) from exc
