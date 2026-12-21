from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import money
from app.models import Account, GoalContribution, SavingsGoal
from app.repositories import finance_repository as repo
from app.repositories.ownership import require_owned
from app.services.financial_calculations import ZERO, _percentage, saved_amount


def _goal_payload(db: Session, goal: SavingsGoal) -> dict:
    saved = saved_amount(db, goal.user_id, goal.id)
    remaining = money(goal.target_amount) - saved
    if remaining < 0:
        remaining = ZERO
    progress = (
        _percentage(saved, money(goal.target_amount)) if money(goal.target_amount) > 0 else ZERO
    )
    estimate = _estimate_completion(db, goal, saved)
    account_name = None
    if goal.linked_account_id:
        acc = db.get(Account, goal.linked_account_id)
        account_name = acc.name if acc else None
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


def _estimate_completion(db: Session, goal: SavingsGoal, saved: Decimal) -> date | None:
    if saved >= money(goal.target_amount):
        return date.today()
    rows = db.scalars(
        select(GoalContribution)
        .where(GoalContribution.user_id == goal.user_id, GoalContribution.goal_id == goal.id)
        .order_by(GoalContribution.contribution_date.asc(), GoalContribution.created_at.asc())
    ).all()
    if not rows:
        return None
    # net pace per day based on contribution history
    net = ZERO
    first = rows[0].contribution_date
    last = rows[-1].contribution_date
    for r in rows:
        amt = money(r.amount)
        net += amt if r.contribution_type == "DEPOSIT" else -amt
    days = max((last - first).days, 1)
    if net <= 0:
        return None
    daily = net / Decimal(days)
    remaining = money(goal.target_amount) - saved
    if remaining <= 0:
        return date.today()
    days_needed = int((remaining / daily).to_integral_value(rounding="ROUND_CEILING"))
    if days_needed > 3650:
        return None
    return date.today() + timedelta(days=days_needed)


def list_goals(db: Session, user_id: UUID, *, include_archived: bool = False) -> list[dict]:
    stmt = repo.owned(SavingsGoal, user_id)
    if not include_archived:
        stmt = stmt.where(SavingsGoal.is_archived.is_(False))
    goals = db.scalars(stmt.order_by(SavingsGoal.created_at.desc())).all()
    return [_goal_payload(db, g) for g in goals]


def get_goal(db: Session, user_id: UUID, goal_id: UUID) -> dict:
    goal = repo.record(db, SavingsGoal, user_id, goal_id)
    return _goal_payload(db, goal)


def create_goal(db: Session, actor, data) -> dict:
    linked = None
    if data.linked_account_id:
        linked = repo.record(db, Account, actor.id, data.linked_account_id, lock=True)
        if linked.currency != data.currency:
            raise repo.FinanceError("Linked account currency must match goal currency")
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
    return _goal_payload(db, goal)


def update_goal(db: Session, actor, goal_id: UUID, data) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    if "linked_account_id" in changes:
        linked_id = changes["linked_account_id"]
        if linked_id is None:
            goal.linked_account_id = None
        else:
            linked = repo.record(db, Account, actor.id, linked_id, lock=True)
            if linked.currency != goal.currency:
                raise repo.FinanceError("Linked account currency must match goal currency")
            goal.linked_account_id = linked.id
    for f in ("title", "description", "target_amount", "target_date", "icon", "color"):
        if f in changes and changes[f] is not None:
            setattr(
                goal,
                f,
                money(changes[f])
                if f == "target_amount"
                else (changes[f].strip() if f == "title" else changes[f]),
            )
    if changes.get("is_archived") is True:
        goal.is_archived = True
        goal.archived_at = datetime.now(UTC)
    elif changes.get("is_archived") is False:
        goal.is_archived = False
        goal.archived_at = None
    db.flush()
    return _goal_payload(db, goal)


def set_goal_status(db: Session, actor, goal_id: UUID, *, status: str) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    if status not in {"ACTIVE", "PAUSED", "COMPLETED", "CANCELLED"}:
        raise repo.FinanceError("Invalid status")
    goal.status = status
    if status == "COMPLETED":
        goal.completed_at = datetime.now(UTC)
    elif status == "ACTIVE":
        goal.completed_at = None
    db.flush()
    return _goal_payload(db, goal)


def archive_goal(db: Session, actor, goal_id: UUID, *, archived: bool) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    goal.is_archived = archived
    goal.archived_at = datetime.now(UTC) if archived else None
    db.flush()
    return _goal_payload(db, goal)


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
        # All allocation writers lock account first, then goal, before reading totals.
        account = require_owned(session, Account, user_id, account_id, lock=True)
        goal = require_owned(session, SavingsGoal, user_id, goal_id, lock=True)
        if account.currency != goal.currency:
            raise ValueError("Account currency must match goal currency")
        if goal.is_archived:
            raise ValueError("Archived goals cannot accept contributions")
        if contribution_type == "DEPOSIT" and (not account.is_active or goal.status != "ACTIVE"):
            raise ValueError("Deposits require an active account and active goal")
        if contribution_type == "WITHDRAWAL" and amount > saved_amount(
            session, user_id, goal_id, account_id=account_id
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
        return contribution


def add_contribution(db: Session, actor, goal_id: UUID, data) -> dict:
    goal = repo.record(db, SavingsGoal, actor.id, goal_id, lock=True)
    if goal.is_archived:
        raise repo.FinanceError("Archived goals cannot accept contributions")
    account_id = data.account_id
    if goal.linked_account_id and account_id != goal.linked_account_id:
        raise repo.FinanceError("Contributions must use the linked account for this goal")
    if getattr(data, "idempotency_key", None):
        existing = db.scalar(
            select(GoalContribution).where(
                GoalContribution.user_id == actor.id,
                GoalContribution.idempotency_key == data.idempotency_key,
            )
        )
        if existing is not None:
            if existing.goal_id != goal.id:
                raise repo.Conflict("Idempotency key already used for a different contribution")
            return {
                "contribution": {
                    "id": existing.id,
                    "goal_id": existing.goal_id,
                    "account_id": existing.account_id,
                    "account_name": existing.account.name if existing.account else None,
                    "amount": existing.amount,
                    "contribution_date": existing.contribution_date,
                    "contribution_type": existing.contribution_type,
                    "notes": existing.notes,
                    "created_at": existing.created_at,
                },
                "goal": _goal_payload(db, goal),
            }
    try:
        contribution = record_contribution(
            db,
            user_id=actor.id,
            goal_id=goal.id,
            account_id=account_id,
            amount=data.amount,
            contribution_type=data.contribution_type,
            contribution_date=data.contribution_date,
            notes=data.notes,
            idempotency_key=getattr(data, "idempotency_key", None),
        )
    except ValueError as e:
        raise repo.FinanceError(str(e)) from e
    # auto-complete
    if saved_amount(db, actor.id, goal.id) >= money(goal.target_amount) and goal.status == "ACTIVE":
        goal.status = "COMPLETED"
        goal.completed_at = datetime.now(UTC)
    db.flush()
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
        "goal": _goal_payload(db, goal),
    }


def list_contributions(db: Session, user_id: UUID, goal_id: UUID) -> list[dict]:
    repo.record(db, SavingsGoal, user_id, goal_id)
    rows = db.scalars(
        select(GoalContribution)
        .where(GoalContribution.user_id == user_id, GoalContribution.goal_id == goal_id)
        .order_by(GoalContribution.contribution_date.desc(), GoalContribution.created_at.desc())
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
