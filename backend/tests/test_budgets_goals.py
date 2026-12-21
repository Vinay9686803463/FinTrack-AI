from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import GoalContribution, Notification, Transaction, User
from app.services import budget_service, goal_service
from app.services.financial_calculations import (
    net_savings,
    savings_percentage,
    total_balance,
    total_expenses,
    total_income,
)


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def user(session, email="u@example.test"):
    u = User(email=email, full_name="User", is_verified=True)
    session.add(u)
    session.flush()
    return u


def budget_data(**overrides):
    base = dict(
        name="Monthly",
        category_id=None,
        amount=Decimal("100.00"),
        currency="INR",
        period_type="MONTHLY",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
        rollover_enabled=False,
        alert_thresholds=[50, 100],
    )
    base.update(overrides)
    return Obj(**base)


def goal_data(**overrides):
    base = dict(
        title="Goal",
        description=None,
        target_amount=Decimal("100.00"),
        currency="INR",
        target_date=None,
        linked_account_id=None,
        icon=None,
        color=None,
    )
    base.update(overrides)
    return Obj(**base)


def contrib(**overrides):
    base = dict(
        account_id=None,
        amount=Decimal("10.00"),
        contribution_date=date(2026, 5, 1),
        contribution_type="DEPOSIT",
        notes=None,
        idempotency_key=None,
    )
    base.update(overrides)
    return Obj(**base)


def test_budget_crud_and_spending(db, ledger):
    actor = db.get(User, ledger.user)
    b = budget_service.create_budget(db, actor, budget_data())
    db.commit()
    assert b["spent_amount"] == Decimal("0.00")
    db.add(
        Transaction(
            user_id=ledger.user,
            account_id=ledger.bank,
            category_id=ledger.expense,
            title="Food",
            amount=Decimal("30.00"),
            transaction_date=date(2026, 2, 10),
            transaction_type="EXPENSE",
            payment_method="CASH",
        )
    )
    db.commit()
    b2 = budget_service.get_budget(db, ledger.user, b["id"])
    assert b2["spent_amount"] == Decimal("30.00")
    assert b2["remaining_amount"] == Decimal("70.00")


def test_budget_overlap_prevented(db, ledger):
    actor = db.get(User, ledger.user)
    budget_service.create_budget(db, actor, budget_data(name="M1"))
    db.commit()
    with pytest.raises(Exception, match="already exists"):
        budget_service.create_budget(db, actor, budget_data(name="M2"))


def test_budget_alerts_deduped(db, ledger):
    actor = db.get(User, ledger.user)
    budget_service.create_budget(
        db,
        actor,
        budget_data(
            name="Alert",
            amount=Decimal("10.00"),
            start_date=date(2026, 4, 1),
            end_date=date(2026, 4, 30),
        ),
    )
    db.add(
        Transaction(
            user_id=ledger.user,
            account_id=ledger.bank,
            category_id=ledger.expense,
            title="Big",
            amount=Decimal("10.00"),
            transaction_date=date(2026, 4, 5),
            transaction_type="EXPENSE",
            payment_method="CASH",
        )
    )
    db.commit()
    n1 = budget_service.generate_budget_alerts(db, ledger.user)
    db.commit()
    n2 = budget_service.generate_budget_alerts(db, ledger.user)
    db.commit()
    rows = db.scalars(
        select(Notification).where(
            Notification.user_id == ledger.user,
            Notification.notification_type == "BUDGET_ALERT",
        )
    ).all()
    assert n1 >= 1
    assert n2 == 0
    assert len(rows) >= 1


def test_goal_contribution_idempotency(db, ledger):
    actor = db.get(User, ledger.user)
    goal = goal_service.create_goal(db, actor, goal_data(title="Trip"))
    db.commit()
    payload = contrib(account_id=ledger.bank, amount=Decimal("20.00"), idempotency_key="same-key")
    goal_service.add_contribution(db, actor, goal["id"], payload)
    db.commit()
    r2 = goal_service.add_contribution(db, actor, goal["id"], payload)
    db.commit()
    rows = db.scalars(
        select(GoalContribution).where(
            GoalContribution.user_id == ledger.user, GoalContribution.goal_id == goal["id"]
        )
    ).all()
    assert len(rows) == 1
    assert Decimal(str(r2["goal"]["saved_amount"])) == Decimal("20.00")


def test_goal_rejects_over_withdrawal_and_cross_user(db, ledger):
    actor = db.get(User, ledger.user)
    other = user(db, "other@example.test")
    goal = goal_service.create_goal(db, actor, goal_data(title="Save"))
    db.commit()
    goal_service.add_contribution(
        db, actor, goal["id"], contrib(account_id=ledger.bank, amount=Decimal("10.00"))
    )
    db.commit()
    with pytest.raises(Exception, match="exceeds|Withdrawal"):
        goal_service.add_contribution(
            db,
            actor,
            goal["id"],
            contrib(
                account_id=ledger.bank,
                amount=Decimal("11.00"),
                contribution_date=date(2026, 5, 2),
                contribution_type="WITHDRAWAL",
            ),
        )
    from app.repositories.finance_repository import NotFound
    with pytest.raises(NotFound):
        goal_service.get_goal(db, other.id, goal["id"])


def test_planning_does_not_change_ledger_totals(db, ledger):
    actor = db.get(User, ledger.user)
    before_income = total_income(db, ledger.user)
    before_expenses = total_expenses(db, ledger.user)
    before_balance = total_balance(db, ledger.user)
    before_net = net_savings(before_income, before_expenses)
    before_rate = savings_percentage(before_income, before_expenses)

    budget_service.create_budget(
        db,
        actor,
        budget_data(
            name="Plan",
            amount=Decimal("500.00"),
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 30),
            alert_thresholds=[80],
        ),
    )
    goal = goal_service.create_goal(
        db, actor, goal_data(title="Goal", target_amount=Decimal("1000.00"))
    )
    goal_service.add_contribution(
        db,
        actor,
        goal["id"],
        contrib(account_id=ledger.bank, amount=Decimal("50.00"), idempotency_key="k1"),
    )
    db.commit()

    assert before_income == total_income(db, ledger.user)
    assert before_expenses == total_expenses(db, ledger.user)
    assert before_balance == total_balance(db, ledger.user)
    assert before_net == net_savings(total_income(db, ledger.user), total_expenses(db, ledger.user))
    assert before_rate == savings_percentage(
        total_income(db, ledger.user), total_expenses(db, ledger.user)
    )
