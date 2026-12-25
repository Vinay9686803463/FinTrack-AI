"""Deterministic financial forecasting engine.

Supports future expense/income prediction, cash-flow forecasting,
account balance projections, category-wise spending forecasts,
budget exhaustion analysis, and savings goal projections.

Uses moving averages, weighted historical averages, and trend analysis
appropriately based on data availability. Never fabricates predictions
when historical data is insufficient.

All forecasts are owner-scoped and exclude voided transactions and
internal transfers from income/expense calculations.
"""

from __future__ import annotations

from collections import deque
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, SavingsGoal, Transaction, Transfer
from app.services.financial_calculations import (
    ZERO,
    category_breakdown,
    current_account_balance,
    total_balance,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _month_end(d: date) -> date:
    from calendar import monthrange
    return date(d.year, monthrange(d.year, d.month)[1], 1)


def _previous_month(d: date) -> date:
    if d.month == 1:
        return date(d.year - 1, 12, 1)
    return date(d.year, d.month - 1, 1)


def _same_month_last_year(d: date) -> date:
    return date(d.year - 1, d.month, d.day)


def _is_void(transaction: Transaction) -> bool:
    return transaction.is_void


def _is_internal_transfer(transaction: Transaction) -> bool:
    return transaction.transaction_type in ("TRANSFER_OUT", "TRANSFER_IN")


# ---------------------------------------------------------------------------
# Moving-average / weighted-average forecasting
# ---------------------------------------------------------------------------

def _monthly_spending_history(
    db: Session, user_id: UUID, *, currency: str = "INR", months: int = 24
) -> dict[date, Decimal]:
    """Return a dict of {date (month start): expense_total} for the last N months."""
    first = date.today().replace(day=1) - timedelta(days=365 * 2)
    first = date(first.year, first.month, 1)
    last = date.today().replace(day=1) - timedelta(days=1)
    last = date(last.year, last.month, 1)

    rows = db.execute(
        select(
            func.DATE_TRUNC("month", Transaction.transaction_date).label("m"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type == "EXPENSE",
            Transaction.transaction_date >= first,
            Transaction.transaction_date <= last,
            Transaction.is_void.is_(False),
        )
        .group_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .order_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .all(),
    )
    history: dict[date, Decimal] = {}
    for row in rows:
        history[row.m] = row.total
    return history


def _monthly_income_history(
    db: Session, user_id: UUID, *, currency: str = "INR", months: int = 24
) -> dict[date, Decimal]:
    """Return a dict of {date (month start): income_total} for the last N months."""
    first = date.today().replace(day=1) - timedelta(days=365 * 2)
    first = date(first.year, first.month, 1)
    last = date.today().replace(day=1) - timedelta(days=1)
    last = date(last.year, last.month, 1)

    rows = db.execute(
        select(
            func.DATE_TRUNC("month", Transaction.transaction_date).label("m"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type == "INCOME",
            Transaction.transaction_date >= first,
            Transaction.transaction_date <= last,
            Transaction.is_void.is_(False),
        )
        .group_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .order_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .all(),
    )
    history: dict[date, Decimal] = {}
    for row in rows:
        history[row.m] = row.total
    return history


def _moving_average(values: list[Decimal], window: int) -> Decimal:
    """Simple moving average over the last W months. Returns average or ZERO."""
    if not values:
        return ZERO
    window = min(window, len(values))
    slice_vals = values[-window:]
    return sum(slice_vals) / window


def _weighted_moving_average(
    values: list[Decimal], weights: list[float]
) -> Decimal:
    """Weighted moving average. Weights should sum to 1 (or be normalized)."""
    if not values:
        return ZERO
    n = min(len(values), len(weights))
    weighted_sum = Decimal("0")
    weight_total = Decimal("0")
    for i in range(n):
        w = Decimal(str(weights[i])) if i < len(weights) else Decimal("1")
        weighted_sum += values[-(i + 1)] * w
        weight_total += w
    if weight_total == 0:
        return sum(values) / len(values)
    return (weighted_sum / weight_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _linear_trend(values: list[Decimal]) -> Decimal:
    """Simple linear trend: slope per month. Returns the per-month change."""
    n = len(values)
    if n < 2:
        return Decimal("0")
    # Fit line y = a + b*x where x = 0, 1, ..., n-1
    sum_x = sum(range(n))
    sum_y = sum(values)
    sum_xy = sum(i * v for i, v in enumerate(values))
    sum_x2 = sum(i * i for i in range(n))
    n_f = Decimal(str(n))
    b = (Decimal(str(sum_xy)) - sum_y * sum_x / n_f) / (Decimal(str(sum_x2)) - sum_x * sum_x / n_f) if n_f != 0 else Decimal("0")
    return b.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def forecast_monthly_expenses(
    db: Session,
    user_id: UUID,
    *,
    months: int = 6,
    currency: str = "INR",
    method: str = "weighted_ma",
) -> dict[date, Decimal]:
    """Forecast monthly expenses for the next N months.

    Methods:
    - 'moving_average': simple MA over available history
    - 'weighted_ma': weighted MA giving more recent months higher weight
    - 'trend': linear trend extrapolation
    """
    history = _monthly_spending_history(db, user_id, currency=currency, months=max(months + 6, 24))
    if not history:
        return {}

    # Sort chronologically
    sorted_dates = sorted(history.keys())
    values = [history[d] for d in sorted_dates]

    result: dict[date, Decimal] = {}
    last_date = sorted_dates[-1]

    if method == "moving_average":
        ma = _moving_average(values, window=min(6, len(values)))
        for i in range(1, months + 1):
            m = last_date
            # move to next month
            if m.month == 12:
                m = date(m.year + 1, 1, 1)
            else:
                m = date(m.year, m.month + 1, 1)
            result[m] = ma.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "weighted_ma":
        # Weights: linear recency (1, 2, 3, ...)
        n = min(len(values), 6)
        weights = [float(i + 1) for i in range(n)]
        weight_total = sum(weights)
        weights = [w / weight_total for w in weights]
        wa = _weighted_moving_average(values[-n:], weights) if values else ZERO
        for i in range(1, months + 1):
            m = last_date
            if m.month == 12:
                m = date(m.year + 1, 1, 1)
            else:
                m = date(m.year, m.month + 1, 1)
            result[m] = wa.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "trend":
        trend = _linear_trend(values)
        for i in range(1, months + 1):
            m = last_date
            if m.month == 12:
                m = date(m.year + 1, 1, 1)
            else:
                m = date(m.year, m.month + 1, 1)
            # extrapolate: last_value + trend * i
            last_val = values[-1]
            predicted = last_val + trend * Decimal(str(i))
            # ensure non-negative
            predicted = max(predicted, ZERO)
            result[m] = predicted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return result


def forecast_monthly_income(
    db: Session,
    user_id: UUID,
    *,
    months: int = 6,
    currency: str = "INR",
    method: str = "weighted_ma",
) -> dict[date, Decimal]:
    """Forecast monthly income for the next N months."""
    history = _monthly_income_history(db, user_id, currency=currency, months=max(months + 6, 24))
    if not history:
        return {}

    sorted_dates = sorted(history.keys())
    values = [history[d] for d in sorted_dates]
    result: dict[date, Decimal] = {}
    last_date = sorted_dates[-1]

    if method == "moving_average":
        ma = _moving_average(values, window=min(6, len(values)))
        for i in range(1, months + 1):
            m = last_date
            if m.month == 12:
                m = date(m.year + 1, 1, 1)
            else:
                m = date(m.year, m.month + 1, 1)
            result[m] = ma.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "weighted_ma":
        n = min(len(values), 6)
        weights = [float(i + 1) for i in range(n)]
        weight_total = sum(weights)
        weights = [w / weight_total for w in weights]
        wa = _weighted_moving_average(values[-n:], weights) if values else ZERO
        for i in range(1, months + 1):
            m = last_date
            if m.month == 12:
                m = date(m.year + 1, 1, 1)
            else:
                m = date(m.year, m.month + 1, 1)
            result[m] = wa.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "trend":
        trend = _linear_trend(values)
        for i in range(1, months + 1):
            m = last_date
            if m.month == 12:
                m = date(m.year + 1, 1, 1)
            else:
                m = date(m.year, m.month + 1, 1)
            last_val = values[-1]
            predicted = last_val + trend * Decimal(str(i))
            predicted = max(predicted, ZERO)
            result[m] = predicted.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return result


def forecast_account_balance(
    db: Session,
    user_id: UUID,
    *,
    months: int = 6,
    currency: str = "INR",
) -> dict[date, Decimal]:
    """Forecast account balance for the next N months.

    Uses actual income/expense forecasts plus opening balances and
    any recurring transfers.
    """
    from app.services.analytics_periods import resolve

    # Get actual historical balances
    from app.services.analytics_service import Report as ArbReport
    from app.services.analytics_periods import DAY, buckets, month_start

    window = resolve(db, user_id, currency=currency, start=date.today(), end=date.today() + timedelta(days=365 * 2))
    daily = {row.day: row for row in db.execute(
        select(func.DATE(func.Transaction.transaction_date), func.coalesce(func.sum(Transaction.amount), ZERO)).where(
            Transaction.user_id == user_id,
            Transaction.is_void.is_(False),
        ).group_by(func.DATE(func.Transaction.transaction_date))
    ).all()}

    # Simple: project based on recent monthly net
    income_forecast = forecast_monthly_income(db, user_id, months=months, currency=currency)
    expense_forecast = forecast_monthly_expenses(db, user_id, months=months, currency=currency)

    result: dict[date, Decimal] = {}
    # Start from current balance
    current_bal = current_account_balance(db, user_id, None)  # will be replaced per account

    # Per-account simple projection
    from app.models import Account
    accounts = db.scalars(select(Account).where(Account.user_id == user_id, Account.currency == currency)).all()

    for account in accounts:
        opening = current_account_balance(db, user_id, account.id)
        for i in range(1, months + 1):
            m = list(income_forecast.keys())[i - 1] if i <= len(income_forecast) else list(income_forecast.keys())[-1] if income_forecast else None
            inc = income_forecast.get(m, ZERO) if m else ZERO
            exp = expense_forecast.get(m, ZERO) if m else ZERO
            opening = opening + inc - exp
            result[m] = opening.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return result


def forecast_savings_goal_progress(
    db: Session,
    user_id: UUID,
    *,
    goal_id: UUID,
    months: int = 12,
) -> dict[date, Decimal]:
    """Forecast savings goal progress over N months.

    Projects contributions and target accumulation based on recent
    contribution patterns.
    """
    from app.models import SavingsGoal

    goal = db.get(SavingsGoal, goal_id)
    if goal is None or goal.user_id != user_id:
        return {}

    # Get recent contribution history
    from datetime import date as _date
    five_ago = _date.today() - timedelta(days=180)
    rows = db.execute(
        select(func.coalesce(func.sum(GoalContribution.amount), ZERO))
        .join(GoalContribution.user_id == user_id)
        .filter(
            GoalContribution.user_id == user_id,
            GoalContribution.goal_id == goal_id,
            GoalContribution.created_at >= five_ago,
        )
        .all(),
    )

    # Simple: project based on average monthly contribution
    contributions = [row[0] for row in rows if row[0] is not None]
    if not contributions:
        # No contribution history; project based on goal timeline
        target = goal.target_amount
        now = _date.today()
        months_remaining = max((goal.target_date.year - now.year) * 12 + goal.target_date.month - now.month, 1)
        if goal.target_amount > ZERO and months_remaining > 0:
            monthly_needed = goal.target_amount / months_remaining
            result: dict[date, Decimal] = {}
            for i in range(1, months + 1):
                m = _month_start(_date.today())
                if m.month == 12:
                    m = _date(m.year + 1, 1, 1)
                else:
                    m = _date(m.year, m.month + 1, 1)
                result[m] = (monthly_needed * i).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            return result
        return {}

    avg_monthly = sum(contributions) / len(contributions) if contributions else ZERO
    target = goal.target_amount
    current = db.execute(
        select(func.coalesce(func.sum(GoalContribution.amount), ZERO))
        .where(GoalContribution.user_id == user_id, GoalContribution.goal_id == goal_id)
    ).scalar() or ZERO

    result: dict[date, Decimal] = {}
    for i in range(1, months + 1):
        m = _month_start(_date.today())
        if m.month == 12:
            m = _date(m.year + 1, 1, 1)
        else:
            m = _date(m.year, m.month + 1, 1)
        projected = current + avg_monthly * i
        result[m] = min(projected, target).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return result


# Alias for import compatibility
forecast = forecast_monthly_expenses