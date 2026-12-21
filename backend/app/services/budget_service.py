from __future__ import annotations

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload, selectinload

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
from app.services import schedules
from app.services.finance_service import _audit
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
    if end < start or end.year >= 9999:
        raise repo.FinanceError("end_date must be on or after start_date")
    if period_type == "WEEKLY":
        if (end - start).days != 6:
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
    if not cat.is_active:
        raise repo.FinanceError("Select an active expense category")
    return cat


def _expenses(user_id, budget, *, start=None, end=None):
    query = (
        select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == budget.currency,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.transaction_date.between(
                start or budget.start_date, end or budget.end_date
            ),
        )
    )
    if budget.category_id is not None:
        query = query.where(Transaction.category_id == budget.category_id)
    return query


def _budget_spent(db, user_id, budget):
    return (
        db.scalar(_expenses(user_id, budget).with_only_columns(func.sum(Transaction.amount)))
        or ZERO
    )


def _effective_amount(budget: Budget) -> Decimal:
    return money(budget.amount) + money(budget.rollover_amount or ZERO)


def _payload(budget: Budget, spent: Decimal) -> dict:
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
        "rollover_cap": budget.rollover_cap,
        "unallocated_amount": budget.amount - sum((a.amount for a in budget.allocations), ZERO)
        if budget.category_id is None
        else ZERO,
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


def _page(db, user_id, stmt):
    """One grouped spend query per page; don't multiply ledger rows by allocation joins."""
    budgets = db.scalars(
        stmt.options(
            joinedload(Budget.category),
            selectinload(Budget.thresholds),
            selectinload(Budget.allocations),
        )
    ).all()
    if not budgets:
        return []
    spent = dict(
        db.execute(
            select(Budget.id, func.sum(Transaction.amount))
            .select_from(Budget)
            .join(
                Transaction,
                and_(
                    Transaction.user_id == Budget.user_id,
                    Transaction.transaction_date.between(Budget.start_date, Budget.end_date),
                    or_(
                        Budget.category_id.is_(None), Transaction.category_id == Budget.category_id
                    ),
                ),
            )
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Budget.user_id == user_id,
                Budget.id.in_([b.id for b in budgets]),
                Account.user_id == user_id,
                Account.currency == Budget.currency,
                Transaction.transaction_type == "EXPENSE",
                ~Transaction.is_void,
            )
            .group_by(Budget.id)
        ).all()
    )
    return [_payload(b, spent.get(b.id, ZERO)) for b in budgets]


def list_budgets(
    db,
    user_id: UUID,
    *,
    include_archived: bool = False,
    currency: str | None = None,
    page=1,
    page_size=50,
) -> list[dict]:
    stmt = owned(Budget, user_id)
    if not include_archived:
        stmt = stmt.where(Budget.is_archived.is_(False))
    if currency:
        stmt = stmt.where(Budget.currency == currency)
    stmt = stmt.order_by(Budget.start_date.desc(), Budget.created_at.desc(), Budget.id)
    return _page(db, user_id, stmt.offset((page - 1) * page_size).limit(page_size))


def get_budget(db, user_id: UUID, budget_id: UUID) -> dict:
    budget = repo.record(db, Budget, user_id, budget_id)
    return _payload(budget, _budget_spent(db, user_id, budget))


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
        rollover_cap=getattr(data, "rollover_cap", None) if data.rollover_enabled else None,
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
    period = _record_period(db, budget)
    _audit(db, actor, "CREATE", "BUDGET", budget.id)
    return _payload(budget, period.spent_amount)


def update_budget(db, actor, budget_id: UUID, data) -> dict:
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    if budget.is_archived:
        raise repo.Conflict("Restore the budget before editing")
    changes = data.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        budget.name = changes["name"].strip()
    if "amount" in changes and changes["amount"] is not None:
        if changes["amount"] < sum((a.amount for a in budget.allocations), ZERO):
            raise repo.FinanceError("Reduce category allocations before lowering this limit")
        if changes["amount"] + budget.rollover_amount >= 10**17:
            raise repo.FinanceError("Limit including rollover is too large")
        budget.amount = money(changes["amount"])
    if "rollover_enabled" in changes and changes["rollover_enabled"] is not None:
        budget.rollover_enabled = bool(changes["rollover_enabled"])
    if "rollover_cap" in changes:
        budget.rollover_cap = changes["rollover_cap"]
    if not budget.rollover_enabled:
        budget.rollover_cap = None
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
        _audit(db, actor, "UPDATE", "BUDGET_ALERT", budget.id)
    _audit(db, actor, "UPDATE", "BUDGET", budget.id)
    db.flush()
    db.expire(budget, ["thresholds"])
    return _payload(budget, _record_period(db, budget).spent_amount)


def archive_budget(db, actor, budget_id: UUID, *, archived: bool) -> dict:
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    if budget.is_archived == archived:
        return get_budget(db, actor.id, budget_id)
    if not archived:
        _ensure_no_overlap(
            db,
            actor.id,
            category_id=budget.category_id,
            currency=budget.currency,
            start=budget.start_date,
            end=budget.end_date,
            exclude_id=budget.id,
        )
    budget.is_archived = archived
    budget.archived_at = datetime.now(UTC) if archived else None
    _audit(db, actor, "ARCHIVE" if archived else "UPDATE", "BUDGET", budget.id)
    db.flush()
    return get_budget(db, actor.id, budget.id)


def _record_period(db, budget: Budget) -> BudgetPeriodRecord:
    spent = _budget_spent(db, budget.user_id, budget)
    if spent >= 10**17:
        raise repo.FinanceError("Spending exceeds the period snapshot limit")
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
            is_closed=False,
        )
        db.add(rec)
    else:
        rec.allocated_amount = budget.amount
        rec.rollover_in = budget.rollover_amount or ZERO
        rec.effective_amount = effective
        rec.spent_amount = spent
        rec.currency = budget.currency
        rec.is_closed = False
    db.flush()
    return rec


def list_periods(db, user_id: UUID, budget_id: UUID, *, page=1) -> list[dict]:
    budget = repo.record(db, Budget, user_id, budget_id)
    return _periods(db, budget, page=page, size=24)


def _periods(db, budget, *, page, size):
    user_id = budget.user_id
    # The successor's carry-in is the actual historical carry-out, even if the cap changes.
    r = BudgetPeriodRecord
    rows = db.execute(
        select(r, func.lead(r.rollover_in).over(order_by=r.start_date))
        .where(r.user_id == user_id, r.budget_id == budget.id)
        .order_by(r.start_date.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    out = []
    for r, carry_out in rows:
        current = r.start_date == budget.start_date
        spent = _budget_spent(db, user_id, budget) if current else r.spent_amount
        remaining = r.effective_amount - spent
        util = _percentage(spent, r.effective_amount) if r.effective_amount else ZERO
        out.append(
            {
                "id": r.id,
                "budget_id": r.budget_id,
                "start_date": r.start_date,
                "end_date": r.end_date,
                "allocated_amount": r.allocated_amount,
                "rollover_in": r.rollover_in,
                "rollover_out": carry_out,
                "effective_amount": r.effective_amount,
                "spent_amount": spent,
                "currency": r.currency,
                "is_closed": not current,
                "remaining_amount": remaining,
                "utilization_percent": util,
            }
        )
    return out


def comparison(db, user_id, budget_id):
    budget = repo.record(db, Budget, user_id, budget_id)
    periods = _periods(db, budget, page=1, size=12)
    day = Transaction.transaction_date
    daily = (
        _expenses(user_id, budget)
        .with_only_columns(day.label("day"), func.sum(Transaction.amount).label("spent_amount"))
        .group_by(day)
        .order_by(day)
    )
    start = end = previous = None
    if len(periods) >= 2:
        start, end, previous = (periods[1][k] for k in ("start_date", "end_date", "spent_amount"))
    elif budget.start_date > date.min:
        end = budget.start_date - timedelta(days=1)
        months = {"MONTHLY": 1, "QUARTERLY": 3, "ANNUAL": 12}.get(budget.period_type)
        if months:
            start = end.replace(month=end.month - months + 1, day=1)
        elif end - date.min >= budget.end_date - budget.start_date:
            start = end - (budget.end_date - budget.start_date)
        if start:
            previous = (
                db.scalar(
                    _expenses(user_id, budget, start=start, end=end).with_only_columns(
                        func.sum(Transaction.amount)
                    )
                )
                or ZERO
            )
    return {
        "currency": budget.currency,
        "periods": periods,
        "previous_start": start,
        "previous_end": end if start else None,
        "previous_spent": previous,
        "spending_change": periods[0]["spent_amount"] - previous
        if periods and previous is not None
        else None,
        "trend": db.execute(daily).mappings().all(),
    }


def set_allocations(db, actor, budget_id: UUID, allocations: list[dict]) -> list[dict]:
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    if budget.is_archived:
        raise repo.Conflict("Restore the budget before editing")
    if budget.category_id is not None:
        raise repo.FinanceError("Category allocations apply to overall budgets only")
    previous = {a.category_id: a.amount for a in budget.allocations}
    categories = {
        c.id: c
        for c in db.scalars(
            select(Category).where(
                Category.id.in_([a["category_id"] for a in allocations]),
                Category.category_type == "EXPENSE",
                or_(Category.user_id == actor.id, Category.is_default),
            )
        )
    }
    total = ZERO
    seen = set()
    rows = []
    for item in allocations:
        cid = item["category_id"]
        if cid in seen:
            raise repo.FinanceError("Duplicate category allocation")
        seen.add(cid)
        cat = categories.get(cid)
        if not cat:
            raise repo.NotFound("Category not found")
        amt = money(item["amount"])
        if not cat.is_active and previous.get(cid, ZERO) < amt:
            raise repo.FinanceError("Cannot add or increase an archived allocation")
        if amt <= 0:
            raise repo.FinanceError("Allocation amount must be positive")
        total += amt
        rows.append((cat, amt))
    if total > money(budget.amount):
        raise repo.FinanceError("Category allocations exceed budget amount")
    if previous == {cat.id: amt for cat, amt in rows}:
        return list_allocations(db, actor.id, budget_id)
    db.execute(
        delete(BudgetAllocation).where(
            BudgetAllocation.user_id == actor.id, BudgetAllocation.budget_id == budget.id
        )
    )
    for cat, amt in rows:
        db.add(
            BudgetAllocation(user_id=actor.id, budget_id=budget.id, category_id=cat.id, amount=amt)
        )
    _audit(db, actor, "UPDATE", "BUDGET_ALLOCATION", budget_id)
    db.flush()
    db.expire(budget, ["allocations"])
    return list_allocations(db, actor.id, budget_id)


def list_allocations(db, user_id: UUID, budget_id: UUID) -> list[dict]:
    budget = repo.record(db, Budget, user_id, budget_id)
    amounts = dict(
        db.execute(
            _expenses(user_id, budget)
            .with_only_columns(Transaction.category_id, func.sum(Transaction.amount))
            .group_by(Transaction.category_id)
        ).all()
    )
    rows = db.execute(
        select(BudgetAllocation, Category)
        .join(Category, Category.id == BudgetAllocation.category_id)
        .where(
            BudgetAllocation.user_id == user_id,
            BudgetAllocation.budget_id == budget.id,
            or_(Category.user_id == user_id, Category.is_default),
        )
        .order_by(Category.name, Category.id)
    ).all()
    out = []
    for r, cat in rows:
        spent = amounts.get(cat.id, ZERO)
        out.append(
            {
                "id": r.id,
                "budget_id": r.budget_id,
                "category_id": r.category_id,
                "category_name": cat.name if cat else None,
                "amount": r.amount,
                "is_active": cat.is_active,
                "spent_amount": spent,
                "remaining_amount": r.amount - spent,
                "utilization_percent": _percentage(spent, r.amount),
            }
        )
    return out


def _batches(db, uid, stmt):
    after = None
    while True:
        query = stmt.where(Budget.id > after) if after else stmt
        batch = _page(db, uid, query.order_by(Budget.id).limit(100))
        if batch:
            yield batch
        if len(batch) < 100:
            break
        after = batch[-1]["id"]


def summary(db, user_id: UUID, *, currency: str = "INR") -> dict:
    day = schedules.today(db, user_id)
    query = owned(Budget, user_id).where(
        ~Budget.is_archived,
        Budget.currency == currency,
        Budget.start_date <= day,
        Budget.end_date >= day,
    )
    total_allocated = total_spent = ZERO
    overall = None
    count = overspent = 0
    items = []
    for batch in _batches(db, user_id, query):
        for item in batch:
            count += 1
            overspent += int(item["is_overspent"])
            if item["category_id"] is None:
                overall = item
            else:
                total_allocated += item["effective_amount"]
                total_spent += item["spent_amount"]
                if len(items) < 100:
                    items.append(item)
    # Category budgets are comparisons, not extra spending on top of the overall plan.
    if overall:
        total_allocated, total_spent = overall["effective_amount"], overall["spent_amount"]
        items.insert(0, overall)
    return {
        "currency": currency,
        "budget_count": count,
        "active_count": count,
        "total_allocated": total_allocated,
        "total_spent": total_spent,
        "total_remaining": total_allocated - total_spent,
        "overspent_count": overspent,
        "items": items,
        "utilization_percent": _percentage(total_spent, total_allocated)
        if total_allocated
        else None,
    }


def generate_budget_alerts(db, user_id: UUID, *, budget_id=None) -> int:
    from app.services.reminders import preferences

    pref = preferences(db, user_id)
    if not (pref.in_app_enabled and pref.budget_alerts_enabled):
        return 0
    query = owned(Budget, user_id).where(
        ~Budget.is_archived, Budget.start_date <= schedules.today(db, user_id)
    )
    if budget_id:
        query = query.where(Budget.id == budget_id)
    created = 0
    for batch in _batches(db, user_id, query):
        rows = []
        for b in batch:
            spent, effective = b["spent_amount"], b["effective_amount"]
            key = f"budget:{b['id']}:{b['start_date']}_{b['end_date']}"
            reached = {
                str(t): f"Budget reached {t}%"
                for t in b["alert_thresholds"]
                if spent * 100 >= effective * t
            }
            if spent > effective:
                reached["over"] = "Budget overspent"
            for suffix, title in reached.items():
                rows.append(
                    dict(
                        user_id=user_id,
                        title=title,
                        message=f"{b['name']}: {spent:.2f} of {effective:.2f} {b['currency']}.",
                        notification_type="BUDGET_ALERT",
                        entity_type="budget",
                        entity_id=b["id"],
                        action_url=f"/budgets?id={b['id']}",
                        dedupe_key=f"{key}:{suffix}",
                    )
                )
        if rows:
            stmt = (
                insert(Notification)
                .values(rows)
                .on_conflict_do_nothing(
                    index_elements=["user_id", "dedupe_key"],
                    index_where=Notification.dedupe_key.is_not(None),
                )
                .returning(Notification.id)
            )
            created += len(db.scalars(stmt).all())
    return created


def apply_rollover(db, actor, budget_id: UUID, period_end: date) -> dict:
    """Close current period and roll unused amount into next period (idempotent)."""
    budget = repo.record(db, Budget, actor.id, budget_id, lock=True)
    if period_end != budget.end_date:
        closed = db.scalar(
            owned(BudgetPeriodRecord, actor.id).where(
                BudgetPeriodRecord.budget_id == budget_id,
                BudgetPeriodRecord.is_closed,
                BudgetPeriodRecord.end_date == period_end,
            )
        )
        if closed:
            return get_budget(db, actor.id, budget_id)
        raise repo.Conflict("Refresh the budget before rolling over")
    if budget.is_archived:
        raise repo.Conflict("Restore the budget before rolling over")
    if not budget.rollover_enabled:
        raise repo.FinanceError("Rollover is not enabled for this budget")
    if schedules.today(db, actor.id) <= budget.end_date:
        raise repo.FinanceError("Budget period has not ended yet")
    # record current period
    current = _record_period(db, budget)
    current.is_closed = True
    unused = money(current.effective_amount) - money(current.spent_amount)
    if unused < 0:
        unused = ZERO
    if budget.rollover_cap is not None:
        unused = min(unused, budget.rollover_cap)
    if budget.amount + unused >= 10**17:
        raise repo.FinanceError("Limit including rollover is too large")
    # compute next period
    start = budget.end_date + timedelta(days=1)
    if budget.period_type == "MONTHLY":
        end = start.replace(day=monthrange(start.year, start.month)[1])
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
    _ensure_no_overlap(
        db,
        actor.id,
        category_id=budget.category_id,
        currency=budget.currency,
        start=start,
        end=end,
        exclude_id=budget_id,
    )
    generate_budget_alerts(db, actor.id, budget_id=budget_id)
    budget.start_date = start
    budget.end_date = end
    budget.rollover_amount = unused
    budget.month = start.month if budget.period_type == "MONTHLY" else None
    budget.year = start.year if budget.period_type == "MONTHLY" else None
    rec = _record_period(db, budget)
    _audit(db, actor, "CREATE", "BUDGET_PERIOD", rec.id)
    return _payload(budget, rec.spent_amount)
