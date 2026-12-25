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

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, Category, GoalContribution, SavingsGoal, Transaction
from app.services.financial_calculations import (
    ZERO,
    current_account_balance,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _month_end(d: date) -> date:
    from calendar import monthrange

    return date(d.year, d.month, monthrange(d.year, d.month)[1])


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


def _add_months(d: date, n: int) -> date:
    month = d.month - 1 + n
    year = d.year + month // 12
    month = month % 12 + 1
    return date(year, month, 1)


# ---------------------------------------------------------------------------
# Moving-average / weighted-average forecasting
# ---------------------------------------------------------------------------


def _history_window(months: int) -> tuple[date, date]:
    """Return inclusive first/last day of the last `months` complete calendar months."""
    current_month = _month_start(date.today())
    first = _add_months(current_month, -max(months, 1))
    last = current_month - timedelta(days=1)
    return first, last


def _month_key(value: object) -> date:
    return value.date() if hasattr(value, "date") else value  # type: ignore[no-any-return]


def _monthly_spending_history(
    db: Session,
    user_id: UUID,
    *,
    currency: str = "INR",
    months: int = 24,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[date, Decimal]:
    """Return a dict of {date (month start): expense_total} for the last N complete months."""
    first, last = _history_window(months)
    month = func.date_trunc("month", Transaction.transaction_date)
    rows = db.execute(
        select(
            month.label("m"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Account.is_active.is_(True),
            Transaction.transaction_type == "EXPENSE",
            Transaction.transaction_date >= first,
            Transaction.transaction_date <= last,
            Transaction.is_void.is_(False),
            *([Transaction.account_id == account_id] if account_id else []),
            *([Transaction.category_id == category_id] if category_id else []),
        )
        .group_by(month)
        .order_by(month)
    ).all()
    return {_month_key(row.m): row.total for row in rows}


def _monthly_income_history(
    db: Session,
    user_id: UUID,
    *,
    currency: str = "INR",
    months: int = 24,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[date, Decimal]:
    """Return a dict of {date (month start): income_total} for the last N complete months."""
    first, last = _history_window(months)
    month = func.date_trunc("month", Transaction.transaction_date)
    rows = db.execute(
        select(
            month.label("m"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Account.is_active.is_(True),
            Transaction.transaction_type == "INCOME",
            Transaction.transaction_date >= first,
            Transaction.transaction_date <= last,
            Transaction.is_void.is_(False),
            *([Transaction.account_id == account_id] if account_id else []),
            *([Transaction.category_id == category_id] if category_id else []),
        )
        .group_by(month)
        .order_by(month)
    ).all()
    return {_month_key(row.m): row.total for row in rows}


def _moving_average(values: list[Decimal], window: int) -> Decimal:
    """Simple moving average over the last W months. Returns average or ZERO."""
    if not values:
        return ZERO
    window = min(window, len(values))
    slice_vals = values[-window:]
    return sum(slice_vals) / window


def _weighted_moving_average(values: list[Decimal], weights: list[float]) -> Decimal:
    """Weighted moving average in chronological order; later weights should be larger."""
    if not values:
        return ZERO
    n = min(len(values), len(weights))
    window = values[-n:]
    weighted_sum = Decimal("0")
    weight_total = Decimal("0")
    for value, weight in zip(window, weights[-n:], strict=True):
        w = Decimal(str(weight))
        weighted_sum += value * w
        weight_total += w
    if weight_total == 0:
        return sum(window) / n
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
    b = (
        (Decimal(str(sum_xy)) - sum_y * sum_x / n_f) / (Decimal(str(sum_x2)) - sum_x * sum_x / n_f)
        if n_f != 0
        else Decimal("0")
    )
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
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[date, Decimal]:
    """Forecast monthly expenses for the next N months.

    Methods:
    - 'moving_average': simple MA over available history
    - 'weighted_ma': weighted MA giving more recent months higher weight
    - 'trend': linear trend extrapolation
    """
    history = _monthly_spending_history(
        db,
        user_id,
        currency=currency,
        months=max(months + 6, 24),
        account_id=account_id,
        category_id=category_id,
    )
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
            m = _add_months(last_date, i)
            result[m] = ma.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "weighted_ma":
        # Weights: linear recency (1, 2, 3, ...)
        n = min(len(values), 6)
        weights = [float(i + 1) for i in range(n)]
        weight_total = sum(weights)
        weights = [w / weight_total for w in weights]
        wa = _weighted_moving_average(values[-n:], weights) if values else ZERO
        for i in range(1, months + 1):
            m = _add_months(last_date, i)
            result[m] = wa.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "trend":
        trend = _linear_trend(values)
        for i in range(1, months + 1):
            m = _add_months(last_date, i)
            last_val = values[-1]
            predicted = last_val + trend * Decimal(str(i))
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
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[date, Decimal]:
    """Forecast monthly income for the next N months."""
    history = _monthly_income_history(
        db,
        user_id,
        currency=currency,
        months=max(months + 6, 24),
        account_id=account_id,
        category_id=category_id,
    )
    if not history:
        return {}

    sorted_dates = sorted(history.keys())
    values = [history[d] for d in sorted_dates]
    result: dict[date, Decimal] = {}
    last_date = sorted_dates[-1]

    if method == "moving_average":
        ma = _moving_average(values, window=min(6, len(values)))
        for i in range(1, months + 1):
            m = _add_months(last_date, i)
            result[m] = ma.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "weighted_ma":
        n = min(len(values), 6)
        weights = [float(i + 1) for i in range(n)]
        weight_total = sum(weights)
        weights = [w / weight_total for w in weights]
        wa = _weighted_moving_average(values[-n:], weights) if values else ZERO
        for i in range(1, months + 1):
            m = _add_months(last_date, i)
            result[m] = wa.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    elif method == "trend":
        trend = _linear_trend(values)
        for i in range(1, months + 1):
            m = _add_months(last_date, i)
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
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[date, Decimal]:
    """Forecast total account balance for the next N months (currency-scoped)."""
    income_forecast = forecast_monthly_income(
        db,
        user_id,
        months=months,
        currency=currency,
        account_id=account_id,
        category_id=category_id,
    )
    expense_forecast = forecast_monthly_expenses(
        db,
        user_id,
        months=months,
        currency=currency,
        account_id=account_id,
        category_id=category_id,
    )
    accounts = db.scalars(
        select(Account).where(
            Account.user_id == user_id,
            Account.currency == currency,
            Account.is_active.is_(True),
            *([Account.id == account_id] if account_id else []),
        )
    ).all()
    opening = sum((current_account_balance(db, user_id, a.id) for a in accounts), ZERO)
    result: dict[date, Decimal] = {}
    months_keys = sorted(set(income_forecast.keys()) | set(expense_forecast.keys()))
    if not months_keys:
        start_month = _month_start(date.today())
        months_keys = [_add_months(start_month, i) for i in range(1, months + 1)]
    running = opening
    for m in months_keys[:months]:
        running = running + income_forecast.get(m, ZERO) - expense_forecast.get(m, ZERO)
        result[m] = running.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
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
    goal = db.get(SavingsGoal, goal_id)
    if goal is None or goal.user_id != user_id:
        return {}

    five_ago = date.today() - timedelta(days=180)
    contributions = (
        db.execute(
            select(func.coalesce(func.sum(GoalContribution.amount), ZERO)).where(
                GoalContribution.user_id == user_id,
                GoalContribution.goal_id == goal_id,
                GoalContribution.contribution_date >= five_ago,
            )
        ).scalar()
        or ZERO
    )

    current = (
        db.execute(
            select(func.coalesce(func.sum(GoalContribution.amount), ZERO)).where(
                GoalContribution.user_id == user_id, GoalContribution.goal_id == goal_id
            )
        ).scalar()
        or ZERO
    )

    avg_monthly = (contributions / Decimal("6")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    target = goal.target_amount
    start = _month_start(date.today())
    result: dict[date, Decimal] = {}

    if avg_monthly <= ZERO:
        if goal.target_date:
            months_remaining = max(
                (goal.target_date.year - start.year) * 12 + goal.target_date.month - start.month, 1
            )
            monthly_needed = (
                (target / Decimal(months_remaining)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if target > ZERO
                else ZERO
            )
        else:
            monthly_needed = ZERO
        for i in range(1, months + 1):
            m = _add_months(start, i)
            projected = (monthly_needed * i) if monthly_needed > ZERO else current
            result[m] = (
                min(projected, target).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if target > ZERO
                else projected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )
        return result

    for i in range(1, months + 1):
        m = _add_months(start, i)
        projected = current + avg_monthly * i
        result[m] = (
            min(projected, target).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if target > ZERO
            else projected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
    return result


# Alias for import compatibility
forecast = forecast_monthly_expenses


def _series_stats(values: list[Decimal]) -> dict[str, Decimal]:
    if not values:
        return {"mean": ZERO, "min": ZERO, "max": ZERO}
    mean = (sum(values) / Decimal(len(values))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"mean": mean, "min": min(values), "max": max(values)}


def forecast_cashflow(
    db: Session,
    user_id: UUID,
    *,
    months: int = 6,
    currency: str = "INR",
    method: str = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[date, dict[str, Decimal]]:
    income = forecast_monthly_income(
        db,
        user_id,
        months=months,
        currency=currency,
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    expenses = forecast_monthly_expenses(
        db,
        user_id,
        months=months,
        currency=currency,
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    keys = sorted(set(income.keys()) | set(expenses.keys()))
    return {
        m: {
            "income": income.get(m, ZERO),
            "expenses": expenses.get(m, ZERO),
            "net": (income.get(m, ZERO) - expenses.get(m, ZERO)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            ),
        }
        for m in keys[:months]
    }


def backtest_expenses(
    db: Session,
    user_id: UUID,
    *,
    currency: str = "INR",
    method: str = "weighted_ma",
    window: int = 3,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[str, object]:
    """Simple backtest: forecast each of last `window` months from prior history."""
    history = _monthly_spending_history(
        db, user_id, currency=currency, months=24, account_id=account_id, category_id=category_id
    )
    dates = sorted(history.keys())
    if len(dates) < window + 2:
        return {"mae": None, "wape": None, "samples": 0, "insufficient_data": True}
    actuals: list[Decimal] = []
    preds: list[Decimal] = []
    for i in range(len(dates) - window, len(dates)):
        train = {d: history[d] for d in dates[:i]}
        if len(train) < 2:
            continue
        values = [train[d] for d in sorted(train.keys())]
        if method == "moving_average":
            pred = _moving_average(values, window=min(6, len(values)))
        elif method == "trend":
            trend = _linear_trend(values)
            pred = max(values[-1] + trend, ZERO)
        else:
            n = min(len(values), 6)
            weights = [float(j + 1) for j in range(n)]
            total_w = sum(weights)
            weights = [w / total_w for w in weights]
            pred = _weighted_moving_average(values[-n:], weights)
        preds.append(pred.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        actuals.append(history[dates[i]])
    if not actuals:
        return {"mae": None, "wape": None, "samples": 0, "insufficient_data": True}
    errors = [abs(a - p) for a, p in zip(actuals, preds, strict=True)]
    mae = (sum(errors) / Decimal(len(errors))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    denom = sum(actuals)
    wape = (
        ((sum(errors) / denom) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if denom > 0
        else None
    )
    return {
        "mae": str(mae),
        "wape": str(wape) if wape is not None else None,
        "samples": len(actuals),
        "insufficient_data": False,
    }


_FREQUENCY_MONTHS = {
    "DAILY": Decimal("30") / Decimal("1"),
    "WEEKLY": Decimal("52") / Decimal("12"),
    "BIWEEKLY": Decimal("26") / Decimal("12"),
    "MONTHLY": Decimal("1"),
    "QUARTERLY": Decimal("1") / Decimal("3"),
    "HALF_YEARLY": Decimal("1") / Decimal("6"),
    "YEARLY": Decimal("1") / Decimal("12"),
}


def _monthly_equivalent(amount: Decimal, frequency: str, interval_count: int) -> Decimal:
    factor = _FREQUENCY_MONTHS.get(frequency, Decimal("0"))
    return (amount * factor / Decimal(max(interval_count, 1))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def forecast_budget_utilization(
    db: Session,
    user_id: UUID,
    *,
    currency: str = "INR",
    account_id: UUID | None = None,
) -> list[dict[str, object]]:
    from app.models import Budget

    today = date.today()
    start = _month_start(today)
    end = _month_end(today)
    budgets = db.scalars(
        select(Budget).where(
            Budget.user_id == user_id,
            Budget.currency == currency,
            Budget.is_archived.is_(False),
            Budget.start_date <= end,
            Budget.end_date >= start,
        )
    ).all()
    elapsed_days = Decimal((today - start).days + 1)
    total_days = Decimal((end - start).days + 1)
    out = []
    for b in budgets:
        q = (
            select(func.coalesce(func.sum(Transaction.amount), ZERO))
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Transaction.user_id == user_id,
                Account.user_id == user_id,
                Account.currency == currency,
                Account.is_active.is_(True),
                Transaction.transaction_type == "EXPENSE",
                Transaction.is_void.is_(False),
                Transaction.transaction_date >= start,
                Transaction.transaction_date <= end,
                *([Transaction.account_id == account_id] if account_id else []),
            )
        )
        if getattr(b, "category_id", None):
            q = q.where(Transaction.category_id == b.category_id)
        spent = Decimal(db.execute(q).scalar() or ZERO).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        limit = Decimal(getattr(b, "amount", ZERO) or ZERO)
        remaining = (limit - spent).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pct = (
            ((spent / limit) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if limit > 0
            else None
        )
        projected_month_end = (
            (spent * total_days / elapsed_days).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if elapsed_days > 0
            else spent
        )
        out.append(
            {
                "budget_id": str(b.id),
                "category_id": str(b.category_id) if getattr(b, "category_id", None) else None,
                "name": getattr(b, "name", "Budget"),
                "currency": currency,
                "limit": str(limit),
                "spent_this_month": str(spent),
                "remaining": str(remaining),
                "utilization_percent": str(pct) if pct is not None else None,
                "projected_month_end": str(projected_month_end),
                "projected_exhausted": bool(limit > 0 and projected_month_end >= limit),
            }
        )
    return out


def forecast_recurring_impact(
    db: Session,
    user_id: UUID,
    *,
    currency: str = "INR",
    account_id: UUID | None = None,
) -> dict[str, object]:
    from app.models import RecurringTransaction

    rows = db.scalars(
        select(RecurringTransaction).where(
            RecurringTransaction.user_id == user_id,
            RecurringTransaction.is_active.is_(True),
            RecurringTransaction.currency == currency,
            *([RecurringTransaction.account_id == account_id] if account_id else []),
        )
    ).all()
    income = ZERO
    expense = ZERO
    items = []
    for r in rows:
        amt = Decimal(getattr(r, "amount", ZERO) or ZERO)
        monthly = _monthly_equivalent(
            amt, getattr(r, "frequency", "MONTHLY"), int(getattr(r, "interval_count", 1) or 1)
        )
        ttype = getattr(r, "transaction_type", "")
        if ttype == "INCOME":
            income += monthly
        elif ttype == "EXPENSE":
            expense += monthly
        items.append(
            {
                "id": str(r.id),
                "title": getattr(r, "title", ""),
                "type": ttype,
                "amount": str(amt),
                "monthly_amount": str(monthly),
                "frequency": getattr(r, "frequency", None),
                "interval_count": int(getattr(r, "interval_count", 1) or 1),
            }
        )
    return {
        "monthly_income": str(income.quantize(Decimal("0.01"))),
        "monthly_expense": str(expense.quantize(Decimal("0.01"))),
        "items": items[:10],
    }


def forecast_savings_goals(
    db: Session, user_id: UUID, *, months: int = 6
) -> list[dict[str, object]]:
    goals = db.scalars(
        select(SavingsGoal).where(
            SavingsGoal.user_id == user_id, SavingsGoal.is_archived.is_(False)
        )
    ).all()
    out = []
    for g in goals:
        proj = forecast_savings_goal_progress(db, user_id, goal_id=g.id, months=months)
        out.append(
            {
                "goal_id": str(g.id),
                "title": g.title,
                "target_amount": str(g.target_amount),
                "currency": g.currency,
                "projection": {str(k): str(v) for k, v in proj.items()},
            }
        )
    return out


def forecast_category_spending(
    db: Session,
    user_id: UUID,
    *,
    months: int = 6,
    currency: str = "INR",
    method: str = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> list[dict[str, object]]:
    # average recent monthly spend per category (last 3 complete months)
    from datetime import date as _date

    end = _month_start(_date.today()) - timedelta(days=1)
    start = _add_months(_month_start(end), -2)
    rows = db.execute(
        select(
            Category.id,
            Category.name,
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Account.is_active.is_(True),
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
            *([Transaction.account_id == account_id] if account_id else []),
            *([Transaction.category_id == category_id] if category_id else []),
        )
        .group_by(Category.id, Category.name)
        .order_by(func.sum(Transaction.amount).desc())
    ).all()
    out = []
    for cid, name, total in rows:
        monthly_avg = (Decimal(total) / Decimal(3)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        out.append(
            {
                "category_id": str(cid) if cid else None,
                "category_name": name or "Uncategorized",
                "average_monthly": str(monthly_avg),
                "projected_next_month": str(monthly_avg),
            }
        )
    return out[:10]


def forecast_summary(
    db: Session,
    user_id: UUID,
    *,
    months: int = 6,
    currency: str = "INR",
    method: str = "weighted_ma",
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> dict[str, object]:
    expense_hist = _monthly_spending_history(
        db, user_id, currency=currency, months=24, account_id=account_id, category_id=category_id
    )
    income_hist = _monthly_income_history(
        db, user_id, currency=currency, months=24, account_id=account_id, category_id=category_id
    )
    min_months = 2
    insufficient = len(expense_hist) < min_months and len(income_hist) < min_months
    expenses = (
        forecast_monthly_expenses(
            db,
            user_id,
            months=months,
            currency=currency,
            method=method,
            account_id=account_id,
            category_id=category_id,
        )
        if len(expense_hist) >= min_months
        else {}
    )
    income = (
        forecast_monthly_income(
            db,
            user_id,
            months=months,
            currency=currency,
            method=method,
            account_id=account_id,
            category_id=category_id,
        )
        if len(income_hist) >= min_months
        else {}
    )
    cashflow = (
        forecast_cashflow(
            db,
            user_id,
            months=months,
            currency=currency,
            method=method,
            account_id=account_id,
            category_id=category_id,
        )
        if not insufficient
        else {}
    )
    balances = forecast_account_balance(
        db,
        user_id,
        months=months,
        currency=currency,
        account_id=account_id,
        category_id=category_id,
    )
    backtest = backtest_expenses(
        db,
        user_id,
        currency=currency,
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    exp_vals = list(expenses.values())
    inc_vals = list(income.values())
    uncertainty = {
        "expense": {k: str(v) for k, v in _series_stats(exp_vals).items()},
        "income": {k: str(v) for k, v in _series_stats(inc_vals).items()},
        "method": method,
        "history_months": {"expenses": len(expense_hist), "income": len(income_hist)},
    }
    explanation = []
    if insufficient:
        explanation.append(
            "Insufficient historical data (need at least 2 months of income or expense history)."
        )
    else:
        explanation.append(
            f"Forecast uses {method.replace('_', ' ')} over available owner-scoped history."
        )
        explanation.append(
            "Voided transactions and archived accounts are excluded; "
            "transfers are not counted as income/expense."
        )
        explanation.append("Category projections use recent 3-month average spending per category.")
        if backtest.get("samples", 0):
            explanation.append(
                f"Backtest on recent months: MAE={backtest['mae']}, "
                f"WAPE={backtest['wape']}% ({backtest['samples']} samples)."
            )
    categories = forecast_category_spending(
        db,
        user_id,
        months=months,
        currency=currency,
        method=method,
        account_id=account_id,
        category_id=category_id,
    )
    budgets = forecast_budget_utilization(db, user_id, currency=currency, account_id=account_id)
    if category_id:
        budgets = [b for b in budgets if b.get("category_id") in (None, str(category_id))]
    recurring = forecast_recurring_impact(db, user_id, currency=currency, account_id=account_id)
    goals = forecast_savings_goals(db, user_id, months=months)
    return {
        "currency": currency,
        "months": months,
        "method": method,
        "filters": {
            "account_id": str(account_id) if account_id else None,
            "category_id": str(category_id) if category_id else None,
        },
        "insufficient_data": insufficient,
        "explanation": explanation,
        "uncertainty": uncertainty,
        "income": {str(k): str(v) for k, v in income.items()},
        "expenses": {str(k): str(v) for k, v in expenses.items()},
        "cashflow": {str(k): {kk: str(vv) for kk, vv in v.items()} for k, v in cashflow.items()},
        "account_balance": {str(k): str(v) for k, v in balances.items()},
        "category_projections": categories,
        "budget_projections": budgets,
        "recurring_impact": recurring,
        "savings_goal_projections": goals,
        "backtest": backtest,
    }
