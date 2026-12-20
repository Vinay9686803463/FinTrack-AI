from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.base import money
from app.models import Account, GoalContribution, SavingsGoal
from app.repositories.ownership import require_owned
from app.services.financial_calculations import saved_amount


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
) -> GoalContribution:
    """Earmark INR in an account without booking an expense or changing cash."""
    amount = money(amount)
    if amount <= 0 or contribution_type not in {"DEPOSIT", "WITHDRAWAL"}:
        raise ValueError("Invalid contribution")
    with session.begin_nested() if session.in_transaction() else session.begin():
        # All allocation writers lock account first, then goal, before reading totals.
        account = require_owned(session, Account, user_id, account_id, lock=True)
        goal = require_owned(session, SavingsGoal, user_id, goal_id, lock=True)
        if account.currency != "INR":
            raise ValueError("Savings goals require INR")
        if contribution_type == "DEPOSIT" and (not account.is_active or goal.status != "ACTIVE"):
            raise ValueError("Deposits require an active account and goal")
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
        )
        session.add(contribution)
        session.flush()
        return contribution
