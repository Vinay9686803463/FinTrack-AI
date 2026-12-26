from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Date, case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from app.db.base import money
from app.models import Account, GoalContribution, Notification, SavingsGoal
from app.repositories import finance_repository as repo
from app.repositories.ownership import ResourceNotFound, owned, require_owned
from app.repositories.user_repository import lock_user
from app.services import reminders, schedules
from app.services.finance_service import _audit
from app.services.financial_calculations import (
    ZERO,
    _percentage,
    current_account_balance,
    saved_amount,
)


def _signed():
    return case(
        (GoalContribution.contribution_type == "DEPOSIT", GoalContribution.amount),
        else_=-GoalContribution.amount,
    )


def _goal_payload(goal, saved, account_name, today, first, last, recent):
    remaining = max(goal.target_amount - saved, ZERO)
    progress = _percentage(saved, goal.target_amount)
    estimate = None
    if (
        first
        and first < last
        and recent > 0
        and remaining
        and goal.status == "ACTIVE"
        and not goal.is_archived
    ):
        days = (remaining * (today - first).days / recent).to_integral_value(
            rounding="ROUND_CEILING"
        )
        if days <= 3650:
            estimate = today + timedelta(days=int(days))
    return {
        "id": goal.id,
        "title": goal.title,
        "description": goal.description,
        "target_amount": goal.target_amount,
        "currency": goal.currency,
        "target_date": goal.target_date,
        "linked_account_id": goal.linked_account_id,
        "linked_account_name": account_name,
        "icon": goal.icon,
        "color": goal.color,
        "status": goal.status,
        "is_archived": goal.is_archived,
        "archived_at": goal.archived_at,
        "completed_at": goal.completed_at,
        "saved_amount": saved,
        "remaining_amount": remaining,
        "progress_percent": progress,
        "estimated_completion_date": estimate,
        "created_at": goal.created_at,
    }


def _payloads(db, uid, stmt):
    day = schedules.today(db, uid)
    goals = db.execute(
        stmt.add_columns(Account.name).outerjoin(
            Account, (Account.id == SavingsGoal.linked_account_id) & (Account.user_id == uid)
        )
    ).all()
    return _with_progress(db, uid, goals, day)


def _with_progress(db, uid, goals, day):
    if not goals:
        return []
    c = GoalContribution
    recent = c.contribution_date.between(day - timedelta(days=90), day)
    deposits = recent & (c.contribution_type == "DEPOSIT")
    totals = {
        key: (saved, first, last, net)
        for key, saved, first, last, net in db.execute(
            select(
                c.goal_id,
                func.sum(_signed()),
                func.min(c.contribution_date).filter(deposits),
                func.max(c.contribution_date).filter(deposits),
                func.sum(_signed()).filter(recent),
            )
            .where(c.user_id == uid, c.goal_id.in_([g.id for g, _ in goals]))
            .group_by(c.goal_id)
        )
    }
    results = []
    for goal, name in goals:
        saved, first, last, net = totals.get(goal.id, (ZERO, None, None, ZERO))
        results.append(_goal_payload(goal, saved, name, day, first, last, net))
    return results


def list_goals(
    db: Session,
    user_id: UUID,
    *,
    include_archived: bool = False,
    page=1,
    page_size=50,
    currency: str | None = None,
) -> list[dict]:
    stmt = repo.owned(SavingsGoal, user_id)
    if currency:
        stmt = stmt.where(SavingsGoal.currency == currency)
    if not include_archived:
        stmt = stmt.where(SavingsGoal.is_archived.is_(False))
    return _payloads(
        db,
        user_id,
        stmt.order_by(SavingsGoal.created_at.desc(), SavingsGoal.id)
        .offset((page - 1) * page_size)
        .limit(page_size),
    )


def get_goal(db: Session, user_id: UUID, goal_id: UUID) -> dict:
    found = _payloads(db, user_id, owned(SavingsGoal, user_id).where(SavingsGoal.id == goal_id))
    if not found:
        raise repo.NotFound("Resource not found")
    return found[0]


def _contribution_months(db, uid, goals, day):
    """Keep older allocations in the lifetime total, outside the six displayed months."""
    c = GoalContribution
    months = [schedules.advance(day.replace(day=1), day, "MONTHLY", i) for i in range(-5, 1)]
    month = case(
        (c.contribution_date >= months[0], func.date_trunc("month", c.contribution_date).cast(Date))
    ).label("month")
    rows = db.execute(
        select(
            month,
            func.sum(c.amount).filter(c.contribution_type == "DEPOSIT"),
            func.sum(c.amount).filter(c.contribution_type == "WITHDRAWAL"),
        )
        .where(c.user_id == uid, c.goal_id.in_(goals.with_only_columns(SavingsGoal.id)))
        .group_by("month")
    )
    amounts = {key: (deposits or ZERO, withdrawals or ZERO) for key, deposits, withdrawals in rows}
    total = sum((d - w for d, w in amounts.values()), ZERO)
    trend = []
    for key in months:
        deposits, withdrawals = amounts.get(key, (ZERO, ZERO))
        trend.append(dict(month=key, deposits=deposits, withdrawals=withdrawals))
    return total, trend


def summary(db, uid, currency):
    g = SavingsGoal
    day = schedules.today(db, uid)
    query = owned(g, uid).where(~g.is_archived, g.currency == currency)
    # Window totals cover all eligible goals before limiting the progress preview.
    preview = db.execute(
        query.add_columns(
            Account.name,
            func.count().over(),
            func.count().filter(g.status == "COMPLETED").over(),
            func.count().filter(g.status == "ACTIVE").over(),
            func.sum(g.target_amount).over(),
        )
        .outerjoin(Account, (Account.id == g.linked_account_id) & (Account.user_id == uid))
        .order_by(g.status != "ACTIVE", g.target_date < day, g.target_date, g.id)
        .limit(5)
    ).all()
    count, completed, active, target = preview[0][2:] if preview else (0, 0, 0, ZERO)
    goals = [(row[0], row[1]) for row in preview if row[0].status == "ACTIVE"]
    total, trend = _contribution_months(db, uid, query, day) if count else (ZERO, [])
    return dict(
        currency=currency,
        goal_count=count,
        completed_count=completed,
        active_count=active,
        total_saved=total or ZERO,
        total_target=target or ZERO,
        active=_with_progress(db, uid, goals, day),
        as_of=day,
        contribution_trend=trend,
    )


def _check_link(account, currency):
    if not account.is_active or account.account_type == "CREDIT_CARD":
        raise repo.FinanceError("Select an active non-credit account")
    if account.currency != currency:
        raise repo.FinanceError("Linked account currency must match goal currency")


def create_goal(db: Session, actor, data) -> dict:
    linked = None
    if data.linked_account_id:
        linked = repo.record(db, Account, actor.id, data.linked_account_id, lock=True)
        _check_link(linked, data.currency)
    goal = SavingsGoal(
        user_id=actor.id,
        title=data.title.strip(),
        description=data.description,
        target_amount=money(data.target_amount),
        currency=data.currency,
        target_date=data.target_date,
        linked_account_id=linked.id if linked else None,
        icon=data.icon,
        color=data.color,
        status="ACTIVE",
    )
    db.add(goal)
    db.flush()
    _audit(db, actor, "CREATE", "GOAL", goal.id)
    return get_goal(db, actor.id, goal.id)


def update_goal(db: Session, actor, goal_id: UUID, data) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    if goal.is_archived or goal.status == "CANCELLED":
        raise repo.Conflict("Goal is not editable")
    saved = saved_amount(db, actor.id, goal_id)
    if "linked_account_id" in changes and changes["linked_account_id"] != goal.linked_account_id:
        linked_id = changes["linked_account_id"]
        if linked_id is None:
            goal.linked_account_id = None
        else:
            linked = repo.record(db, Account, actor.id, linked_id, lock=True)
            _check_link(linked, goal.currency)
            if saved != saved_amount(db, actor.id, goal_id, account_id=linked_id):
                raise repo.Conflict("Withdraw allocations from other accounts before linking")
            goal.linked_account_id = linked.id
    for f in ("title", "description", "target_amount", "target_date", "icon", "color"):
        if f in changes:
            setattr(
                goal,
                f,
                money(changes[f])
                if f == "target_amount"
                else (changes[f].strip() if f == "title" else changes[f]),
            )
    if "target_amount" in changes:
        _sync_completion(db, goal, saved)
    _audit(db, actor, "UPDATE", "GOAL", goal.id)
    db.flush()
    return get_goal(db, actor.id, goal_id)


def _sync_completion(db, goal, saved):
    if saved >= goal.target_amount and goal.status != "COMPLETED":
        goal.status = "COMPLETED"
        goal.completed_at = datetime.now(UTC)
        if reminders.preferences(db, goal.user_id).in_app_enabled:
            db.execute(
                insert(Notification)
                .values(
                    user_id=goal.user_id,
                    notification_type="GOAL_ACHIEVEMENT",
                    title="Savings target reached",
                    message=f"You reached your target for {goal.title}.",
                    entity_type="goal",
                    entity_id=goal.id,
                    action_url=f"/goals?id={goal.id}",
                    dedupe_key=f"goal:{goal.id}:completed",
                )
                .on_conflict_do_nothing(
                    index_elements=["user_id", "dedupe_key"],
                    index_where=Notification.dedupe_key.is_not(None),
                )
            )
    elif saved < goal.target_amount and goal.status == "COMPLETED":
        goal.status = "ACTIVE"
        goal.completed_at = None


def set_goal_status(db: Session, actor, goal_id: UUID, *, status: str) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    if goal.is_archived:
        raise repo.Conflict("Restore the goal before changing status")
    if goal.status == status:
        return get_goal(db, actor.id, goal_id)
    allowed = {"ACTIVE": {"PAUSED", "COMPLETED"}, "PAUSED": {"ACTIVE"}}
    if status not in allowed.get(goal.status, set()):
        raise repo.Conflict("Invalid goal transition")
    if status == "COMPLETED":
        saved = saved_amount(db, actor.id, goal_id)
        if saved < goal.target_amount:
            raise repo.Conflict("Reach the target before completing the goal")
        _sync_completion(db, goal, saved)
    else:
        goal.status = status
        goal.completed_at = None
    _audit(db, actor, "UPDATE", "GOAL", goal.id)
    db.flush()
    return get_goal(db, actor.id, goal_id)


def archive_goal(db: Session, actor, goal_id: UUID, *, archived: bool) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    if goal.is_archived == archived:
        return get_goal(db, actor.id, goal_id)
    goal.is_archived = archived
    goal.archived_at = datetime.now(UTC) if archived else None
    _audit(db, actor, "ARCHIVE" if archived else "UPDATE", "GOAL", goal.id)
    db.flush()
    return get_goal(db, actor.id, goal_id)


def _withdrawable(db, uid, goal_id, account_id, day):
    # A backdated withdrawal must leave a nonnegative balance on every later day too.
    c = GoalContribution
    balances = (
        select(
            c.contribution_date.label("day"),
            func.sum(func.sum(_signed())).over(order_by=c.contribution_date).label("balance"),
        )
        .where(
            c.user_id == uid,
            c.goal_id == goal_id,
            c.account_id == account_id,
        )
        .group_by(c.contribution_date)
        .subquery()
    )
    current = (
        select(balances.c.balance)
        .where(balances.c.day <= day)
        .order_by(balances.c.day.desc())
        .limit(1)
        .scalar_subquery()
    )
    return db.scalar(
        select(
            func.least(
                func.coalesce(current, ZERO),
                func.min(balances.c.balance).filter(balances.c.day > day),
            )
        )
    )


def record_contribution(
    session: Session,
    *,
    user_id: UUID,
    goal_id: UUID,
    account_id: UUID,
    amount: Decimal,
    contribution_type: str,
    contribution_date: date,
    notes: str | None = None,
    idempotency_key: str | None = None,
) -> GoalContribution:
    """Earmark funds toward a goal without changing ledger balances."""
    amount = money(amount)
    if amount <= 0 or contribution_type not in {"DEPOSIT", "WITHDRAWAL"}:
        raise ValueError("Invalid contribution")
    with session.begin_nested() if session.in_transaction() else session.begin():
        # Serialize the owner-wide replay namespace, then lock account before goal.
        actor = lock_user(session, user_id)
        if idempotency_key:
            prior = session.scalar(
                owned(GoalContribution, user_id).where(
                    GoalContribution.idempotency_key == idempotency_key
                )
            )
            if prior:
                if (
                    prior.goal_id,
                    prior.account_id,
                    prior.amount,
                    prior.contribution_type,
                    prior.contribution_date,
                    prior.notes,
                ) != (goal_id, account_id, amount, contribution_type, contribution_date, notes):
                    raise repo.Conflict(
                        "Request key already used with different contribution details"
                    )
                return prior
        account = require_owned(session, Account, user_id, account_id, lock=True)
        goal = require_owned(session, SavingsGoal, user_id, goal_id, lock=True)
        if goal.linked_account_id and account_id != goal.linked_account_id:
            raise ValueError("Use the linked account for this goal")
        if contribution_date > schedules.today(session, user_id):
            raise ValueError("Contributions cannot be in the future")
        if account.currency != goal.currency:
            raise ValueError("Account currency must match goal currency")
        if goal.is_archived or goal.status == "CANCELLED":
            raise ValueError("Archived goals cannot accept contributions")
        if contribution_type == "DEPOSIT" and (not account.is_active or goal.status != "ACTIVE"):
            raise ValueError("Deposits require an active account and active goal")
        if contribution_type == "DEPOSIT":
            reserved = (
                session.scalar(
                    select(func.sum(_signed())).where(
                        GoalContribution.user_id == user_id,
                        GoalContribution.account_id == account_id,
                    )
                )
                or ZERO
            )
            if account.account_type == "CREDIT_CARD" or reserved + amount > current_account_balance(
                session, user_id, account_id
            ):
                raise ValueError("Deposit exceeds unallocated account funds")
        if contribution_type == "WITHDRAWAL" and amount > _withdrawable(
            session, user_id, goal_id, account_id, contribution_date
        ):
            raise ValueError("Withdrawal exceeds allocated savings")
        contribution = GoalContribution(
            user_id=user_id,
            goal_id=goal_id,
            account_id=account_id,
            amount=amount,
            contribution_type=contribution_type,
            contribution_date=contribution_date,
            notes=notes,
            idempotency_key=idempotency_key,
        )
        session.add(contribution)
        session.flush()
        _audit(session, actor, "CREATE", "GOAL_CONTRIBUTION", contribution.id)
        before = goal.status
        _sync_completion(session, goal, saved_amount(session, user_id, goal_id))
        if goal.status != before:
            _audit(session, actor, "UPDATE", "GOAL", goal.id)
        return contribution


def add_contribution(db: Session, actor, goal_id: UUID, data) -> dict:
    try:
        contribution = record_contribution(
            db,
            user_id=actor.id,
            goal_id=goal_id,
            account_id=data.account_id,
            amount=data.amount,
            contribution_type=data.contribution_type,
            contribution_date=data.contribution_date,
            notes=data.notes,
            idempotency_key=getattr(data, "idempotency_key", None),
        )
    except ResourceNotFound as e:
        raise repo.NotFound("Resource not found") from e
    except repo.FinanceError:
        raise
    except ValueError as e:
        raise repo.FinanceError(str(e)) from e
    return {
        "contribution": {
            "id": contribution.id,
            "goal_id": contribution.goal_id,
            "account_id": contribution.account_id,
            "account_name": contribution.account.name if contribution.account else None,
            "amount": contribution.amount,
            "contribution_date": contribution.contribution_date,
            "contribution_type": contribution.contribution_type,
            "notes": contribution.notes,
            "created_at": contribution.created_at,
        },
        "goal": get_goal(db, actor.id, goal_id),
    }


def list_contributions(db: Session, user_id: UUID, goal_id: UUID, *, page=1) -> list[dict]:
    repo.record(db, SavingsGoal, user_id, goal_id)
    rows = db.scalars(
        select(GoalContribution)
        .where(GoalContribution.user_id == user_id, GoalContribution.goal_id == goal_id)
        .options(joinedload(GoalContribution.account))
        .order_by(
            GoalContribution.contribution_date.desc(),
            GoalContribution.created_at.desc(),
            GoalContribution.id.desc(),
        )
        .offset((page - 1) * 50)
        .limit(50)
    ).all()
    out = []
    for r in rows:
        out.append(
            {
                "id": r.id,
                "goal_id": r.goal_id,
                "account_id": r.account_id,
                "account_name": r.account.name if r.account else None,
                "amount": r.amount,
                "contribution_date": r.contribution_date,
                "contribution_type": r.contribution_type,
                "notes": r.notes,
                "created_at": r.created_at,
            }
        )
    return out
