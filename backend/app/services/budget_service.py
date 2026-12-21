from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.base import money
from app.models import (
    Account,
    Budget,
    BudgetAllocation,
    BudgetPeriodRecord,
    BudgetThreshold,
    Category,
    Notification,
    Transaction,
)
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.services.financial_calculations import ZERO, _percentage

DEFAULT_THRESHOLDS = [50, 75, 90, 100]


def _normalize_thresholds(values: list[int] | None) -> list[int]:
    vals = sorted(set(values or DEFAULT_THRESHOLDS))
    if not vals:
        vals = DEFAULT_THRESHOLDS.copy()
    for v in vals:
        if v < 1 or v > 1000:
            raise repo.FinanceError("Threshold must be between 1 and 1000")
    return vals


def _period_bounds(period_type: str, start: date, end: date) -> tuple[date, date]:
    if end < start:
        raise repo.FinanceError("end_date must be on or after start_date")
    if period_type == "WEEKLY":
        expected = start + timedelta(days=6)
        if end != expected:
            raise repo.FinanceError("Weekly budgets must span 7 days")
    elif period_type == "MONTHLY":
        # expect calendar month
        if start.day != 1:
            raise repo.FinanceError("Monthly budgets must start on the 1st")
        next_month = date(start.year + (start.month // 12), (start.month % 12) + 1, 1)
        expected = next_month - timedelta(days=1)
        if end != expected:
            raise repo.FinanceError("Monthly budgets must cover a full calendar month")
    elif period_type == "QUARTERLY":
        if start.day != 1 or start.month not in (1, 4, 7, 10):
            raise repo.FinanceError("Quarterly budgets must start on a quarter boundary")
        end_month = start.month + 2
        next_month = date(start.year + (end_month // 12), (end_month % 12) + 1, 1)
        expected = next_month - timedelta(days=1)
        if end != expected:
            raise repo.FinanceError("Quarterly budgets must cover a full quarter")
    elif period_type == "ANNUAL":
        if start.month != 1 or start.day != 1 or end != date(start.year, 12, 31):
            raise repo.FinanceError("Annual budgets must cover a full calendar year")
    elif period_type == "CUSTOM":
        if (end - start).days > 366:
            raise repo.FinanceError("Custom budget period is too long")
    else:
        raise repo.FinanceError("Invalid period type")
    return start, end


def _category_for_budget(db, user_id: UUID, category_id: UUID | None):
    if category_id is None:
        return None
    cat = repo.category(db, user_id, category_id, kind="EXPENSE")
    if not cat.is_active and False:
        pass
    return cat


def _budget_spent(
    db, user_id: UUID, budget: Budget, *, start: date | None = None, end: date | None = None
) -> Decimal:
    start = start or budget.start_date
    end = end or budget.end_date
    query = (
        select(func.coalesce(func.sum(Transaction.amount), ZERO))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == budget.currency,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
    )
    if budget.category_id is not None:
        query = query.where(Transaction.category_id == budget.category_id)
    return db.scalar(query) or ZERO


def _effective_amount(budget: Budget) -> Decimal:
    return money(budget.amount) + money(budget.rollover_amount or ZERO)


def _payload(db, budget: Budget) -> dict:
    spent = _budget_spent(db, budget.user_id, budget)
    effective = _effective_amount(budget)
    remaining = effective - spent
    utilization = _percentage(spent, effective) if effective > 0 else ZERO
    cat_name = budget.category.name if budget.category else None
    thresholds = (
        sorted([t.percentage for t in (budget.thresholds or [])]) or DEFAULT_THRESHOLDS.copy()
    )
    return {
        "id": budget.id,
        "name": budget.name,
        "category_id": budget.category_id,
        "category_name": cat_name,
        "amount": budget.amount,
        "currency": budget.currency,
        "period_type": budget.period_type,
        "start_date": budget.start_date,
        "end_date": budget.end_date,
        "rollover_enabled": budget.rollover_enabled,
        "rollover_amount": budget.rollover_amount or ZERO,
        "is_archived": budget.is_archived,
        "archived_at": budget.archived_at,
        "alert_thresholds": thresholds,
        "spent_amount": spent,
        "effective_amount": effective,
        "remaining_amount": remaining,
        "utilization_percent": utilization,
        "is_overspent": spent > effective,
        "created_at": budget.created_at,
    }


def _ensure_no_overlap(
    db,
    user_id: UUID,
    *,
    category_id: UUID | None,
    currency: str,
    start: date,
    end: date,
    exclude_id: UUID | None = None,
):
    stmt = owned(Budget, user_id).where(
        Budget.currency == currency,
        Budget.is_archived.is_(False),
        Budget.start_date <= end,
        Budget.end_date >= start,
    )
    if category_id is None:
        stmt = stmt.where(Budget.category_id.is_(None))
    else:
        stmt = stmt.where(Budget.category_id == category_id)
    if exclude_id is not None:
        stmt = stmt.where(Budget.id != exclude_id)
    existing = db.scalar(stmt.with_for_update().limit(1))
    if existing is not None:
        raise repo.Conflict("A matching budget already exists for this period")


def list_budgets(
    db, user_id: UUID, *, include_archived: bool = False, currency: str | None = None
) -> list[dict]:
    stmt = owned(Budget, user_id)
    if not include_archived:
        stmt = stmt.where(Budget.is_archived.is_(False))
    if currency:
        stmt = stmt.where(Budget.currency == currency)
    budgets = db.scalars(stmt.order_by(Budget.start_date.desc(), Budget.created_at.desc())).all()
    # load categories/thresholds
    for b in budgets:
        _ = b.category
        _ = b.thresholds
    return [_payload(db, b) for b in budgets]


def get_budget(db, user_id: UUID, budget_id: UUID) -> dict:
    budget = repo.record(db, Budget, user_id, budget_id)
    _ = budget.category
    _ = budget.thresholds
    return _payload(db, budget)


def create_budget(db, actor, data) -> dict:
    start, end = _period_bounds(data.period_type, data.start_date, data.end_date)
    category = _category_for_budget(db, actor.id, data.category_id)
    _ensure_no_overlap(
        db, actor.id, category_id=data.category_id, currency=data.currency, start=start, end=end
    )
    budget = Budget(
        user_id=actor.id,
        name=data.name.strip(),
        category_id=category.id if category else None,
        amount=money(data.amount),
        currency=data.currency,
        period_type=data.period_type,
        start_date=start,
        end_date=end,
        rollover_enabled=bool(data.rollover_enabled),
        rollover_amount=ZERO,
        month=start.month if data.period_type == "MONTHLY" else None,
        year=start.year if data.period_type == "MONTHLY" else None,
        alert_threshold=max(
            [t for t in (data.alert_thresholds or DEFAULT_THRESHOLDS) if t <= 100], default=80
        ),
    )
    db.add(budget)
    db.flush()
    for pct in _normalize_thresholds(data.alert_thresholds):
        db.add(BudgetThreshold(user_id=actor.id, budget_id=budget.id, percentage=pct))
    db.flush()
    _record_period(db, budget)
    db.refresh(budget)
    _ = budget.thresholds
    return _payload(db, budget)


def update_budget(db, actor, budget_id: UUID, data) -> dict:
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        budget.name = changes["name"].strip()
    if "amount" in changes and changes["amount"] is not None:
        budget.amount = money(changes["amount"])
    if "rollover_enabled" in changes and changes["rollover_enabled"] is not None:
        budget.rollover_enabled = bool(changes["rollover_enabled"])
    if "is_archived" in changes and changes["is_archived"] is not None:
        budget.is_archived = bool(changes["is_archived"])
        budget.archived_at = datetime.now(UTC) if budget.is_archived else None
    if "alert_thresholds" in changes and changes["alert_thresholds"] is not None:
        db.execute(
            delete(BudgetThreshold).where(
                BudgetThreshold.user_id == actor.id, BudgetThreshold.budget_id == budget.id
            )
        )
        for pct in _normalize_thresholds(changes["alert_thresholds"]):
            db.add(BudgetThreshold(user_id=actor.id, budget_id=budget.id, percentage=pct))
        budget.alert_threshold = max(
            [p for p in _normalize_thresholds(changes["alert_thresholds"]) if p <= 100], default=80
        )
    db.flush()
    _record_period(db, budget)
    db.refresh(budget)
    _ = budget.category
    _ = budget.thresholds
    return _payload(db, budget)


def archive_budget(db, actor, budget_id: UUID, *, archived: bool) -> dict:
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    budget.is_archived = archived
    budget.archived_at = datetime.now(UTC) if archived else None
    db.flush()
    _ = budget.category
    _ = budget.thresholds
    return _payload(db, budget)


def _record_period(db, budget: Budget) -> BudgetPeriodRecord:
    spent = _budget_spent(db, budget.user_id, budget)
    effective = _effective_amount(budget)
    stmt = (
        select(BudgetPeriodRecord)
        .where(
            BudgetPeriodRecord.user_id == budget.user_id,
            BudgetPeriodRecord.budget_id == budget.id,
            BudgetPeriodRecord.start_date == budget.start_date,
            BudgetPeriodRecord.end_date == budget.end_date,
        )
        .with_for_update()
    )
    rec = db.scalar(stmt)
    if rec is None:
        rec = BudgetPeriodRecord(
            user_id=budget.user_id,
            budget_id=budget.id,
            start_date=budget.start_date,
            end_date=budget.end_date,
            allocated_amount=budget.amount,
            rollover_in=budget.rollover_amount or ZERO,
            effective_amount=effective,
            spent_amount=spent,
            currency=budget.currency,
            is_closed=budget.end_date < date.today(),
        )
        db.add(rec)
    else:
        rec.allocated_amount = budget.amount
        rec.rollover_in = budget.rollover_amount or ZERO
        rec.effective_amount = effective
        rec.spent_amount = spent
        rec.currency = budget.currency
        rec.is_closed = budget.end_date < date.today()
    db.flush()
    return rec


def list_periods(db, user_id: UUID, budget_id: UUID) -> list[dict]:
    budget = repo.record(db, Budget, user_id, budget_id)
    _record_period(db, budget)
    rows = db.scalars(
        owned(BudgetPeriodRecord, user_id)
        .where(BudgetPeriodRecord.budget_id == budget.id)
        .order_by(BudgetPeriodRecord.start_date.desc())
    ).all()
    out = []
    for r in rows:
        remaining = money(r.effective_amount) - money(r.spent_amount)
        util = (
            _percentage(money(r.spent_amount), money(r.effective_amount))
            if money(r.effective_amount) > 0
            else ZERO
        )
        out.append(
            {
                "id": r.id,
                "budget_id": r.budget_id,
                "start_date": r.start_date,
                "end_date": r.end_date,
                "allocated_amount": r.allocated_amount,
                "rollover_in": r.rollover_in,
                "effective_amount": r.effective_amount,
                "spent_amount": r.spent_amount,
                "currency": r.currency,
                "is_closed": r.is_closed,
                "remaining_amount": remaining,
                "utilization_percent": util,
            }
        )
    return out


def set_allocations(db, actor, budget_id: UUID, allocations: list[dict]) -> list[dict]:
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    if budget.category_id is not None:
        raise repo.FinanceError("Category allocations apply to overall budgets only")
    # validate categories
    total = ZERO
    seen = set()
    rows = []
    for item in allocations:
        cid = item["category_id"]
        if cid in seen:
            raise repo.FinanceError("Duplicate category allocation")
        seen.add(cid)
        cat = repo.category(db, actor.id, cid, kind="EXPENSE")
        amt = money(item["amount"])
        if amt <= 0:
            raise repo.FinanceError("Allocation amount must be positive")
        total += amt
        rows.append((cat, amt))
    if total > money(budget.amount):
        raise repo.FinanceError("Category allocations exceed budget amount")
    db.execute(
        delete(BudgetAllocation).where(
            BudgetAllocation.user_id == actor.id, BudgetAllocation.budget_id == budget.id
        )
    )
    for cat, amt in rows:
        db.add(
            BudgetAllocation(user_id=actor.id, budget_id=budget.id, category_id=cat.id, amount=amt)
        )
    db.flush()
    return list_allocations(db, actor.id, budget_id)


def list_allocations(db, user_id: UUID, budget_id: UUID) -> list[dict]:
    budget = repo.record(db, Budget, user_id, budget_id)
    rows = db.scalars(
        owned(BudgetAllocation, user_id)
        .where(BudgetAllocation.budget_id == budget.id)
        .order_by(BudgetAllocation.created_at)
    ).all()
    out = []
    for r in rows:
        cat = db.get(Category, r.category_id)
        out.append(
            {
                "id": r.id,
                "budget_id": r.budget_id,
                "category_id": r.category_id,
                "category_name": cat.name if cat else None,
                "amount": r.amount,
            }
        )
    return out


def summary(db, user_id: UUID, *, currency: str = "INR") -> dict:
    items = list_budgets(db, user_id, include_archived=False, currency=currency)
    total_allocated = sum((money(i["effective_amount"]) for i in items), ZERO)
    total_spent = sum((money(i["spent_amount"]) for i in items), ZERO)
    return {
        "currency": currency,
        "budget_count": len(items),
        "active_count": len([i for i in items if not i["is_archived"]]),
        "total_allocated": total_allocated,
        "total_spent": total_spent,
        "total_remaining": total_allocated - total_spent,
        "overspent_count": len([i for i in items if i["is_overspent"]]),
    }


def generate_budget_alerts(db, user_id: UUID) -> int:
    # Owner-scoped; called by scheduler/reminders. Deduped by notifications.dedupe_key.
    budgets = db.scalars(owned(Budget, user_id).where(Budget.is_archived.is_(False))).all()
    created = 0
    for b in budgets:
        _ = b.category
        _ = b.thresholds
        spent = _budget_spent(db, user_id, b)
        effective = _effective_amount(b)
        if effective <= 0:
            continue
        util = (spent / effective) * Decimal("100")
        thresholds = (
            sorted([t.percentage for t in (b.thresholds or [])]) or DEFAULT_THRESHOLDS.copy()
        )
        for threshold in thresholds:
            if util < Decimal(threshold):
                continue
            period_key = f"{b.start_date.isoformat()}_{b.end_date.isoformat()}"
            dedupe = f"budget:{b.id}:{period_key}:{threshold}"
            title = "Budget overspent" if util >= Decimal("100") else f"Budget reached {threshold}%"
            name = b.name
            msg = (
                f"{name}: spent {spent:.2f} {b.currency} of {effective:.2f} {b.currency} "
                f"({util.quantize(Decimal('0.01'))}%)."
            )
            stmt = (
                insert(Notification)
                .values(
                    user_id=user_id,
                    title=title,
                    message=msg,
                    notification_type="BUDGET_ALERT",
                    entity_type="budget",
                    entity_id=b.id,
                    action_url=f"/budgets?id={b.id}",
                    dedupe_key=dedupe,
                )
                .on_conflict_do_nothing(
                    index_elements=["user_id", "dedupe_key"],
                    index_where=Notification.dedupe_key.is_not(None),
                )
            )
            result = db.execute(stmt)
            if result.rowcount:
                created += result.rowcount
    return created


def apply_rollover(db, actor, budget_id: UUID) -> dict:
    """Close current period and roll unused amount into next period (idempotent)."""
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    if not budget.rollover_enabled:
        raise repo.FinanceError("Rollover is not enabled for this budget")
    today = date.today()
    if today < budget.end_date:
        raise repo.FinanceError("Budget period has not ended yet")
    # record current period
    current = _record_period(db, budget)
    current.is_closed = True
    unused = money(current.effective_amount) - money(current.spent_amount)
    if unused < 0:
        unused = ZERO
    # compute next period
    start = budget.end_date + timedelta(days=1)
    if budget.period_type == "MONTHLY":
        end = date(start.year + (start.month // 12), (start.month % 12) + 1, 1) - timedelta(days=1)
    elif budget.period_type == "WEEKLY":
        end = start + timedelta(days=6)
    elif budget.period_type == "QUARTERLY":
        end_month = start.month + 2
        end = date(start.year + (end_month // 12), (end_month % 12) + 1, 1) - timedelta(days=1)
    elif budget.period_type == "ANNUAL":
        end = date(start.year, 12, 31)
    else:
        # custom: repeat same duration
        duration = (budget.end_date - budget.start_date).days
        end = start + timedelta(days=duration)
    # idempotent: if next period record exists, don't duplicate
    existing = db.scalar(
        select(BudgetPeriodRecord)
        .where(
            BudgetPeriodRecord.user_id == actor.id,
            BudgetPeriodRecord.budget_id == budget.id,
            BudgetPeriodRecord.start_date == start,
            BudgetPeriodRecord.end_date == end,
        )
        .with_for_update()
    )
    budget.start_date = start
    budget.end_date = end
    budget.rollover_amount = unused
    budget.month = start.month if budget.period_type == "MONTHLY" else None
    budget.year = start.year if budget.period_type == "MONTHLY" else None
    if existing is None:
        rec = BudgetPeriodRecord(
            user_id=actor.id,
            budget_id=budget.id,
            start_date=start,
            end_date=end,
            allocated_amount=budget.amount,
            rollover_in=unused,
            effective_amount=money(budget.amount) + unused,
            spent_amount=ZERO,
            currency=budget.currency,
            is_closed=False,
        )
        db.add(rec)
    else:
        existing.rollover_in = unused
        existing.allocated_amount = budget.amount
        existing.effective_amount = money(budget.amount) + unused
    db.flush()
    _ = budget.category
    _ = budget.thresholds
    return _payload(db, budget)
