import asyncio
import os
from datetime import date, timedelta
from decimal import Decimal
from statistics import median
from time import perf_counter
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app import scheduler
from app.db.seed import seed_categories
from app.models import (
    Account,
    AuditLog,
    BudgetAllocation,
    GoalContribution,
    Notification,
    Transaction,
    Transfer,
    User,
)
from app.repositories.finance_repository import Conflict, FinanceError, NotFound
from app.services import budget_service, goal_service
from app.services.finance_service import local_date
from app.services.financial_calculations import (
    current_account_balance,
    net_savings,
    savings_percentage,
    total_balance,
    total_expenses,
    total_income,
)
from tests import auth_helpers as auth
from tests import postgres
from tests.conftest import alembic_config
from tests.planning_data import sample_expenses

TODAY = local_date("Asia/Kolkata")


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
    with pytest.raises(Conflict, match="already exists"):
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
    assert n1 == 2
    assert n2 == 0
    assert {n.title for n in rows} == {"Budget reached 50%", "Budget reached 100%"}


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
    with pytest.raises(FinanceError, match="Withdrawal exceeds"):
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


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def plan(engine):
    uid = auth.account(engine)
    with Session(engine) as db, db.begin():
        seed_categories(db)
    app = auth.test_app(engine)
    async with auth.client(app) as c:
        await auth.login(c)
        cats = {x["name"]: x["id"] for x in (await c.get("categories")).json()}
        bank, wallet = [
            (
                await c.post(
                    "accounts", json=dict(name=name, account_type=kind, opening_balance=amount)
                )
            ).json()["id"]
            for name, kind, amount in [("Bank", "BANK", "10000"), ("Cash", "CASH", "0")]
        ]
        yield SimpleNamespace(
            c=c,
            uid=uid,
            app=app,
            engine=engine,
            bank=bank,
            wallet=wallet,
            cats=cats,
            budget=dict(
                name="Plan",
                amount="10000",
                period_type="CUSTOM",
                start_date=str(TODAY - timedelta(days=29)),
                end_date=str(TODAY),
            ),
            goal=dict(title="Reserve", target_amount="100.50"),
            deposit=dict(
                account_id=bank,
                amount="50.25",
                contribution_date=str(TODAY),
                idempotency_key=str(uuid4()),
            ),
        )
    app.state.database.dispose()


@pytest.mark.parametrize(
    "kind,start,end,next_end",
    [
        ("WEEKLY", "2024-02-23", "2024-02-29", "2024-03-07"),
        ("MONTHLY", "2024-01-01", "2024-01-31", "2024-02-29"),
        ("QUARTERLY", "2023-10-01", "2023-12-31", "2024-03-31"),
        ("ANNUAL", "2023-01-01", "2023-12-31", "2024-12-31"),
        ("CUSTOM", "2024-01-31", "2024-02-02", "2024-02-05"),
    ],
)
def test_calendar_rollover_and_snapshots(db, ledger, entry, kind, start, end, next_end):
    actor = db.get(User, ledger.user)
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    create = budget_data(
        period_type=kind,
        start_date=start,
        end_date=end,
        rollover_enabled=True,
        rollover_cap=Decimal("9.99"),
    )
    key = budget_service.create_budget(db, actor, create)["id"]
    for day in [start - timedelta(days=1), start, end, end + timedelta(days=1)]:
        db.add(Transaction(**(entry | dict(transaction_date=day))))
    db.flush()
    first = budget_service.comparison(db, actor.id, key)
    assert first["previous_spent"] == Decimal("10.05")
    assert [r["day"] for r in first["trend"]] == [start, end]
    for _ in range(2):
        result = budget_service.apply_rollover(db, actor, key, end)
        assert result["start_date"] == end + timedelta(days=1)
        assert str(result["end_date"]) == next_end
        assert result["effective_amount"] == Decimal("109.99")
    db.add(Transaction(**(entry | dict(transaction_date=start))))
    db.flush()
    comparison = budget_service.comparison(db, actor.id, key)
    current, closed = comparison["periods"]
    assert closed["spent_amount"] == Decimal("20.10") and closed["is_closed"]
    assert current["rollover_in"] == closed["rollover_out"] == Decimal("9.99")
    assert comparison["spending_change"] == Decimal("-10.05")
    assert not current["is_closed"] and current["rollover_out"] is None


def test_eligible_spending_and_database_scope(db, ledger, entry, transfer):
    actor = db.get(User, ledger.user)
    usd = Account(
        user_id=actor.id, name="Dollar", account_type="BANK", currency="USD", opening_balance=500
    )
    db.add(usd)
    db.flush()
    for fields in [
        {},
        dict(is_void=True),
        dict(account_id=usd.id),
        dict(transaction_type="INCOME", title="Refund", category_id=ledger.income),
        dict(user_id=ledger.admin, account_id=ledger.foreign, category_id=ledger.private),
    ]:
        db.add(Transaction(**(entry | fields)))
    db.add(Transfer(**transfer))
    b = budget_service.create_budget(
        db, actor, budget_data(amount=Decimal("10"), rollover_enabled=True)
    )
    assert b["spent_amount"] == Decimal("10.05") and b["is_overspent"]
    assert b["remaining_amount"] == Decimal("-0.05")
    assert b["utilization_percent"] == Decimal("100.50")
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            BudgetAllocation(
                user_id=actor.id, budget_id=b["id"], category_id=ledger.private, amount=1
            )
        )
        db.flush()
    rolled = budget_service.apply_rollover(db, actor, b["id"], b["end_date"])
    assert rolled["rollover_amount"] == 0
    goal = goal_service.create_goal(db, actor, goal_data(currency="USD", linked_account_id=usd.id))
    goal_service.add_contribution(db, actor, goal["id"], contrib(account_id=usd.id))
    assert goal_service.summary(db, actor.id, "USD")["total_saved"] == 10
    assert goal_service.summary(db, actor.id, "INR")["total_saved"] == 0
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            GoalContribution(
                user_id=actor.id,
                goal_id=goal["id"],
                account_id=ledger.bank,
                amount=1,
                contribution_date=TODAY,
                contribution_type="DEPOSIT",
            )
        )
        db.flush()


@pytest.mark.anyio
async def test_budget_validation_overlap_restore_and_replay(plan):
    c, draft = plan.c, plan.budget | dict(rollover_enabled=True)
    for changes in [
        dict(amount="0"),
        dict(amount=1.23),
        dict(amount="1.001"),
        dict(name=" "),
        dict(alert_thresholds=[0]),
        dict(alert_thresholds=[90, 90]),
        dict(alert_thresholds=[]),
        dict(alert_thresholds=[True]),
        dict(rollover_cap="-2"),
        dict(currency="inr"),
        dict(start_date=str(TODAY + timedelta(days=1))),
        dict(user_id=str(uuid4())),
    ]:
        assert (await c.post("budgets", json=draft | changes)).status_code == 422
    for kind in ("WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL"):
        invalid = draft | dict(period_type=kind, start_date=str(TODAY))
        assert (await c.post("budgets", json=invalid)).status_code == 400
    a, b = await asyncio.gather(
        *[
            c.post("budgets", json=draft | dict(start_date=str(day)))
            for day in (TODAY, TODAY - timedelta(days=1))
        ]
    )
    assert sorted([a.status_code, b.status_code]) == [201, 409]
    path = "budgets/" + (a if a.is_success else b).json()["id"]
    assert (await c.post(path + "/rollover", json=dict(period_end=str(TODAY)))).status_code == 400
    assert (await c.patch(path, json={"amount": None})).status_code == 422
    assert (await c.post(path + "/archive")).json()["is_archived"]
    assert (await c.get("budgets")).json() == []
    assert (await c.patch(path, json={"name": "New"})).status_code == 409
    blocker = (await c.post("budgets", json=draft)).json()
    assert (await c.post(path + "/restore")).status_code == 409
    old = draft | dict(
        start_date=str(TODAY - timedelta(days=59)), end_date=str(TODAY - timedelta(days=30))
    )
    old_path = "budgets/" + (await c.post("budgets", json=old)).json()["id"]

    async def roll():
        return await c.post(old_path + "/rollover", json=dict(period_end=old["end_date"]))

    assert (await roll()).status_code == 409
    assert (await c.post(f"budgets/{blocker['id']}/archive")).is_success
    first, second = await asyncio.gather(roll(), roll())
    assert first.json() == second.json() and first.json()["rollover_amount"] == "10000.00"
    assert len((await c.get(old_path + "/periods")).json()) == 2
    assert (await c.post(old_path + "/archive")).is_success
    assert not (await c.post(path + "/restore")).json()["is_archived"]


@pytest.mark.anyio
async def test_allocations_and_alerts(plan):
    w, c = plan, plan.c
    budget = (await c.post("budgets", json=w.budget)).json()
    url = f"budgets/{budget['id']}"
    rent = dict(category_id=w.cats["Rent"], amount="5000")
    cat = (await c.post("budgets", json=w.budget | rent)).json()
    assert (
        await c.put(f"budgets/{cat['id']}/allocations", json=dict(allocations=[rent]))
    ).status_code == 400
    for rows, code in [
        ([rent, rent], 400),
        ([rent | dict(amount="10001")], 400),
        ([rent | dict(category_id=w.cats["Salary"])], 404),
        ([rent | dict(amount=0)], 422),
    ]:
        assert (await c.put(url + "/allocations", json=dict(allocations=rows))).status_code == code
    for _ in range(2):
        rows = (await c.put(url + "/allocations", json=dict(allocations=[rent]))).json()
        assert len(rows) == 1 and rows[0]["remaining_amount"] == "5000.00"
    assert (await c.patch(url, json=dict(amount="4999.99"))).status_code == 400
    edited = (await c.patch(url, json=dict(alert_thresholds=[70, 50], name="Home"))).json()
    assert edited["alert_thresholds"] == [50, 70] and edited["unallocated_amount"] == "5000.00"
    assert (
        await c.post(
            "transactions",
            json=rent
            | dict(
                title="Housing",
                amount="7000",
                transaction_type="EXPENSE",
                transaction_date=str(TODAY),
                account_id=w.bank,
            ),
        )
    ).is_success
    row = (await c.get(url + "/allocations")).json()[0]
    assert (row["spent_amount"], row["remaining_amount"], row["utilization_percent"]) == (
        "7000.00",
        "-2000.00",
        "140.00",
    )
    assert (await c.get(url + "/comparison")).json()["trend"] == [
        dict(day=str(TODAY), spent_amount="7000.00")
    ]
    summary = (await c.get("budgets/summary")).json()
    assert summary["total_spent"] == "7000.00" and summary["total_allocated"] == "10000.00"
    assert summary["overspent_count"] == 1 and summary["active_count"] == 2
    assert (await c.get("budgets/summary?currency=USD")).json()["active_count"] == 0
    for disabled in ("budget_alerts_enabled", "in_app_enabled"):
        assert (await c.put("notifications/preferences", json={disabled: False})).is_success
        assert (await c.post("notifications/generate")).json()["updated"] == 0
    assert (await c.put("notifications/preferences", json={})).is_success
    with Session(w.engine) as db, db.begin():
        actor = db.get(User, w.uid)
        assert scheduler.run_owner(db, actor, 10) == (0, 0, 7)
        assert scheduler.run_owner(db, actor, 10) == (0, 0, 0)
    alerts = (await c.get("notifications?kind=BUDGET_ALERT")).json()
    assert alerts["unread_count"] == 7
    assert sum(n["title"] == "Budget overspent" for n in alerts["items"]) == 1
    note = alerts["items"][0]
    assert note["action_url"] == "/budgets?id=" + note["entity_id"]
    assert (await c.delete("notifications/" + note["id"])).is_success
    assert (await c.post("notifications/generate")).json()["updated"] == 0
    assert (await c.put(url + "/allocations", json=dict(allocations=[]))).json() == []
    with Session(w.engine) as db:
        kinds = db.scalars(
            select(AuditLog.entity_type).where(AuditLog.entity_id == budget["id"])
        ).all()
        assert kinds.count("BUDGET_ALLOCATION") == 2 and "BUDGET_ALERT" in kinds


@pytest.mark.anyio
async def test_goal_lifecycle_forecast_history_and_retries(plan):
    w, c = plan, plan.c
    goal = (await c.post("goals", json=w.goal | dict(linked_account_id=w.bank))).json()
    path = "goals/" + goal["id"]
    url = path + "/contributions"
    first = w.deposit | dict(contribution_date=str(TODAY - timedelta(days=5)), notes="Private")
    for changes in (
        dict(amount="0"),
        dict(amount="1.001"),
        dict(amount=0.1),
        dict(idempotency_key=" "),
        dict(contribution_type="EXPENSE"),
    ):
        assert (await c.post(url, json=first | changes)).status_code == 422
    assert (
        await c.post(url, json={k: v for k, v in first.items() if k != "idempotency_key"})
    ).status_code == 422
    for changes in [
        dict(account_id=w.wallet),
        dict(contribution_date=str(TODAY + timedelta(days=1))),
    ]:
        assert (await c.post(url, json=first | changes)).status_code == 400
    assert (await c.post(path + "/complete")).status_code == 409
    assert (await c.post(path + "/pause")).json()["status"] == "PAUSED"
    assert (await c.post(url, json=first)).status_code == 400
    assert (await c.post(path + "/resume")).json()["status"] == "ACTIVE"
    a, b = await asyncio.gather(c.post(url, json=first), c.post(url, json=first))
    assert a.status_code == b.status_code == 201 and a.json() == b.json()
    assert a.json()["goal"]["estimated_completion_date"] is None
    for changes in [
        dict(account_id=w.wallet),
        dict(amount="1"),
        dict(notes=None),
        dict(contribution_type="WITHDRAWAL"),
        dict(contribution_date=str(TODAY)),
    ]:
        assert (await c.post(url, json=first | changes)).status_code == 409
    assert (await c.patch(path, json=dict(linked_account_id=w.wallet))).status_code == 409
    second = w.deposit | dict(idempotency_key=str(uuid4()))
    complete = (await c.post(url, json=second)).json()["goal"]
    assert complete["status"] == "COMPLETED" and complete["completed_at"]
    assert complete["progress_percent"] == "100.00"
    assert (await c.post(path + "/pause")).status_code == 409
    assert (await c.post(url, json=first)).json()["contribution"] == a.json()["contribution"]
    withdrawal = second | dict(
        contribution_type="WITHDRAWAL", idempotency_key=str(uuid4()), amount="10.05"
    )
    early = withdrawal | dict(contribution_date=str(TODAY - timedelta(days=7)))
    assert (await c.post(url, json=early)).status_code == 400
    reopened = (await c.post(url, json=withdrawal)).json()["goal"]
    assert reopened["status"] == "ACTIVE" and reopened["completed_at"] is None
    assert reopened["estimated_completion_date"] == str(TODAY + timedelta(days=1))
    assert (await c.patch(path, json=dict(target_amount="90.45"))).json()["status"] == "COMPLETED"
    assert (await c.get("notifications?kind=GOAL_ACHIEVEMENT")).json()["total"] == 1
    assert (await c.post(path + "/archive")).json()["is_archived"]
    assert (await c.get("goals/summary")).json()["total_saved"] == "0.00"
    assert (
        await c.post(url, json=withdrawal | dict(idempotency_key=str(uuid4())))
    ).status_code == 400
    assert not (await c.post(path + "/restore")).json()["is_archived"]
    assert len((await c.get(url)).json()) == 3 and (await c.get(url + "?page=2")).json() == []
    with Session(w.engine) as db:
        records = db.scalars(
            select(AuditLog).where(AuditLog.entity_type == "GOAL_CONTRIBUTION")
        ).all()
        assert len(records) == 3 and all(r.metadata_json == {"outcome": "SUCCESS"} for r in records)


@pytest.mark.anyio
async def test_goal_account_limits_and_concurrent_reservations(plan):
    w, c = plan, plan.c
    assert (
        await c.post("goals", json=w.goal | dict(linked_account_id=w.bank, currency="USD"))
    ).status_code == 400
    keys = [
        (await c.post("goals", json=w.goal | dict(title=t, target_amount="20000"))).json()["id"]
        for t in ("Rain", "Travel")
    ]

    async def reserve(index, key):
        return await c.post(
            f"goals/{keys[index]}/contributions",
            json=w.deposit | dict(amount="6000", idempotency_key=key),
        )

    results = await asyncio.gather(reserve(0, "a"), reserve(1, "b"))
    assert sorted(r.status_code for r in results) == [201, 400]
    winner = 0 if results[0].is_success else 1
    assert (await reserve(1 - winner, "ab"[winner])).status_code == 409
    assert (await c.get("goals/summary")).json()["total_saved"] == "6000.00"
    assert (await c.post(f"accounts/{w.bank}/archive")).is_success
    assert (await c.post("goals", json=w.goal | dict(linked_account_id=w.bank))).status_code == 400
    assert (await c.post(f"goals/{keys[winner]}/contributions", json=w.deposit)).status_code == 400


@pytest.mark.anyio
async def test_api_isolation_session_csrf_and_limits(plan):
    w, c = plan, plan.c
    b = "budgets/" + (await c.post("budgets", json=w.budget)).json()["id"]
    g = "goals/" + (await c.post("goals", json=w.goal)).json()["id"]
    for url in (b, g):
        assert (await c.post(url + "/archive", headers={"X-FinTrack-CSRF": "0"})).status_code == 403
        assert (
            await c.post(url + "/archive", headers={"Origin": "https://example.test"})
        ).status_code == 403
        assert (await c.get(url)).headers["cache-control"] == "no-store"
    email = "admin@example.com"
    auth.account(w.engine, email=email, role="ADMIN")
    async with auth.client(w.app) as other:
        for route in ("budgets", "goals"):
            assert (await other.get(route)).status_code == 401
        await auth.login(other, email=email)
        for route in ("budgets", "goals"):
            assert (await other.get(route)).json() == []
        for url in (
            b,
            g,
            b + "/periods",
            b + "/comparison",
            b + "/allocations",
            g + "/contributions",
        ):
            assert (await other.get(url)).status_code == 404
        for url in (b + "/archive", g + "/pause", g + "/archive"):
            assert (await other.post(url)).status_code == 404
        assert (await other.post(g + "/contributions", json=w.deposit)).status_code == 404
        assert (await other.put(b + "/allocations", json=dict(allocations=[]))).status_code == 404
        assert (await other.patch(g, json=dict(title="Stolen"))).status_code == 404
        assert (
            await other.post("goals", json=w.goal | dict(linked_account_id=w.bank))
        ).status_code == 404
    with Session(w.engine) as db, db.begin():
        db.get(User, w.uid).is_verified = False
    assert (await c.get(b)).status_code == (await c.get(g)).status_code == 403
    with Session(w.engine) as db, db.begin():
        db.get(User, w.uid).is_verified = True
    # Two creates and two authenticated detail requests consumed four slots.
    for _ in range(236):
        w.app.state.limiter.take("workflows", str(w.uid), 240, 60)
    assert (await c.get(b)).status_code == (await c.get(g)).status_code == 429


@pytest.mark.anyio
async def test_goal_summary_months_deadlines_and_isolation(plan):
    w, c = plan, plan.c
    first = TODAY.replace(day=1)
    previous = first - timedelta(days=1)
    for i in range(7):
        draft = w.goal | dict(title=f"Trip {i}", target_date=str(TODAY + timedelta(days=i - 1)))
        g = (await c.post("goals", json=draft)).json()
    url = f"goals/{g['id']}/contributions"
    for day, amount, kind in (
        (first - timedelta(days=190), "0.05", "DEPOSIT"),
        (previous, "35.10", "DEPOSIT"),
        (TODAY, "5.25", "WITHDRAWAL"),
    ):
        data = w.deposit | dict(
            amount=amount,
            contribution_date=str(day),
            contribution_type=kind,
            idempotency_key=str(uuid4()),
        )
        assert (await c.post(url, json=data)).is_success
    summary = (await c.get("goals/summary")).json()
    assert summary["active_count"] == summary["goal_count"] == 7
    assert summary["total_saved"] == "29.90" and summary["total_target"] == "703.50"
    assert [goal["title"] for goal in summary["active"]] == [f"Trip {i}" for i in range(1, 6)]
    trend = summary["contribution_trend"]
    assert len(trend) == 6 and summary["as_of"] == str(TODAY)
    assert all(m["deposits"] == m["withdrawals"] == "0.00" for m in trend[:-2])
    assert trend[-2:] == [
        dict(month=str(previous.replace(day=1)), deposits="35.10", withdrawals="0.00"),
        dict(month=str(first), deposits="0.00", withdrawals="5.25"),
    ]
    assert (await c.get("goals/summary?currency=USD")).json()["contribution_trend"] == []
    email = "other@example.com"
    auth.account(w.engine, email=email)
    async with auth.client(w.app) as other:
        await auth.login(other, email=email)
        assert (await other.post("goals", json=w.goal)).is_success
        assert (await other.get("goals/summary")).json()["total_saved"] == "0.00"
    assert (await c.post(f"goals/{g['id']}/archive")).is_success
    archived = (await c.get("goals/summary")).json()
    assert archived["total_saved"] == "0.00"
    assert all(m["deposits"] == m["withdrawals"] == "0.00" for m in archived["contribution_trend"])


@pytest.mark.anyio
async def test_reservations_survive_archive_and_protect_later_withdrawals(plan):
    w, c = plan, plan.c
    g, other = [
        (await c.post("goals", json=w.goal | dict(target_amount="20000"))).json()["id"]
        for _ in range(2)
    ]

    async def enter(goal, amount, days, kind="DEPOSIT"):
        return await c.post(
            f"goals/{goal}/contributions",
            json=w.deposit
            | dict(
                amount=amount,
                contribution_date=str(TODAY - timedelta(days=days)),
                contribution_type=kind,
                idempotency_key=str(uuid4()),
            ),
        )

    assert (await enter(g, "100", 3)).is_success
    assert (await enter(g, "90", 1, "WITHDRAWAL")).is_success
    assert (await enter(g, "100", 0)).is_success
    assert (await enter(g, "10.01", 2, "WITHDRAWAL")).status_code == 400
    assert (await enter(g, "10", 2, "WITHDRAWAL")).is_success
    assert (await c.post(f"goals/{g}/archive")).is_success
    assert (await enter(other, "9900.01", 0)).status_code == 400
    assert (await enter(other, "9900", 0)).is_success


@pytest.mark.anyio
async def test_step7_reconciliation(plan):
    w, c = plan, plan.c
    for flow, name, amount in [
        ("INCOME", "Salary", 25000),
        ("INCOME", "Salary", 5000),
        ("EXPENSE", "Rent", 8000),
        ("EXPENSE", "Rent", 1000),
        ("EXPENSE", "Rent", 500),
    ]:
        assert (
            await c.post(
                "transactions",
                json=dict(
                    account_id=w.bank,
                    category_id=w.cats[name],
                    title=f"{name} {amount}",
                    transaction_type=flow,
                    transaction_date=str(TODAY),
                    amount=str(amount),
                ),
            )
        ).is_success
    assert (
        await c.post(
            "transfers",
            json=dict(
                source_account_id=w.bank,
                destination_account_id=w.wallet,
                amount="5000",
                transfer_date=str(TODAY),
                idempotency_key=str(uuid4()),
            ),
        )
    ).is_success

    async def reconcile():
        data = (await c.get("finance/summary")).json()
        assert data["transaction_count"] == 5
        expected = ("30000.00", "9500.00", "30500.00", "20500.00", "68.33")
        assert (
            tuple(
                data[k]
                for k in (
                    "total_income",
                    "total_expenses",
                    "net_worth",
                    "net_savings",
                    "savings_percentage",
                )
            )
            == expected
        )
        for endpoint in ("analytics/dashboard", "analytics/overview"):
            values = (await c.get(endpoint)).json()["current"]
            assert (
                tuple(
                    values[k]
                    for k in ("income", "expenses", "net_worth", "net_savings", "savings_rate")
                )
                == expected
            )
        with Session(w.engine) as db:
            assert total_balance(db, w.uid) == 30500
            assert current_account_balance(db, w.uid, UUID(w.bank)) == Decimal("25500.00")
            assert current_account_balance(db, w.uid, UUID(w.wallet)) == Decimal("5000.00")
            assert db.scalar(select(func.count()).select_from(Transaction)) == 5
            assert db.scalar(select(func.count()).select_from(Transfer)) == 1
        return (await c.get("exports/transactions?currency=INR")).content

    before = await reconcile()
    b = (await c.post("budgets", json=w.budget)).json()
    assert b["spent_amount"] == "9500.00"
    assert (
        await c.put(
            f"budgets/{b['id']}/allocations",
            json=dict(allocations=[dict(category_id=w.cats["Rent"], amount="9500")]),
        )
    ).is_success
    g = (await c.post("goals", json=w.goal)).json()
    for data in [
        w.deposit,
        w.deposit,
        w.deposit
        | dict(idempotency_key=str(uuid4()), contribution_type="WITHDRAWAL", amount="5.25"),
    ]:
        assert (await c.post(f"goals/{g['id']}/contributions", json=data)).is_success
    assert (await c.get("goals/summary")).json()["total_saved"] == "45.00"
    assert (await c.post("notifications/generate")).json()["updated"] == 3
    assert await reconcile() == before
    for resource, item in (("budgets", b), ("goals", g)):
        assert (await c.post(f"{resource}/{item['id']}/archive")).is_success
    assert (await c.get("budgets/summary")).json()["active_count"] == 0
    assert (await c.get("goals/summary")).json()["goal_count"] == 0
    assert await reconcile() == before


def inspect_plans(engine, statements):
    """Explain only captured read-only aggregates against the disposable fixture."""
    with engine.connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        for sql, params, is_select in statements:
            if not is_select or not any(
                table in sql for table in ("transactions.", "goal_contributions.")
            ):
                continue
            plan = conn.exec_driver_sql(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params
            ).scalar()[0]
            root = plan["Plan"]
            indexes = sorted({s for s in str(plan).split("'") if s.startswith("ix_")})
            print(
                "plan",
                root["Node Type"],
                root["Actual Rows"],
                "rows",
                plan["Execution Time"],
                "ms",
                root["Shared Hit Blocks"],
                "hits",
                indexes,
            )


def timing(label, times, statements, size):
    warm = sorted(times[1:])
    print(
        label,
        len(statements),
        "SQL",
        size,
        "bytes",
        len(warm),
        "warm",
        round(median(warm), 2),
        "median ms",
        round(warm[(95 * len(warm) - 1) // 100], 2),
        "p95 ms",
    )


@pytest.mark.anyio
async def test_bounded_planning_queries(plan):
    w, c = plan, plan.c
    with Session(w.engine) as db, db.begin():
        sample_expenses(db, w.uid, w.bank, w.cats["Rent"], TODAY)
    key = (await c.post("budgets", json=w.budget)).json()["id"]
    splits = f"budgets/{key}/allocations"
    assert (await c.get(splits)).json() == []
    rent = dict(category_id=w.cats["Rent"], amount="3000")
    assert (await c.put(splits, json=dict(allocations=[rent]))).is_success
    category_ids = {}
    for name in ("Rent", "Food and Dining"):
        result = await c.post("budgets", json=w.budget | dict(category_id=w.cats[name]))
        assert result.is_success
        category_ids[name] = result.json()["id"]
    for i in range(10):
        g = (await c.post("goals", json=w.goal | dict(title=f"Trip {i}"))).json()
        assert (
            await c.post(
                f"goals/{g['id']}/contributions",
                json=w.deposit | dict(idempotency_key=str(uuid4())),
            )
        ).is_success
    statements = []
    event.listen(
        w.app.state.database.session_factory.kw["bind"],
        "before_cursor_execute",
        lambda conn, cursor, sql, params, ctx, many: statements.append(
            (sql, params, ctx.compiled is not None and ctx.compiled.statement.is_select)
        ),
    )
    runs = 21 if os.getenv("FINTRACK_BENCHMARK") == "1" else 2
    for path, limit in [
        ("budgets", 6),
        ("budgets/summary", 7),
        (f"budgets/{key}/comparison", 7),
        (splits, 5),
        ("goals", 5),
        ("goals/summary", 6),
        (f"goals/{g['id']}/contributions", 4),
        ("analytics/dashboard", 13),
        ("analytics/overview?period=last_30_days", 9),
    ]:
        times = []
        for _ in range(runs):
            statements.clear()
            start = perf_counter()
            response = await c.get(path)
            times.append((perf_counter() - start) * 1000)
            assert response.is_success and len(statements) <= limit
            assert statements and all(is_select for _, _, is_select in statements)
            if not path.startswith("analytics/"):
                assert {q.split()[0] for q, _, _ in statements} == {"SELECT"}
            assert len(response.content) < 50000
        if path == "budgets/summary":
            assert response.json()["total_spent"] == "2500.00"
        if path == splits:
            assert response.json()[0]["remaining_amount"] == "500.00"
        if path.startswith("analytics/"):
            assert response.json()["current"]["net_worth"] == "7500.00"
        timing(path.split("/")[-1], times, statements, len(response.content))
        if runs == 21:
            inspect_plans(w.engine, statements)

    # Alternate amounts and advance distinct daily periods to measure real writes, not retries.
    assert (await c.post(f"budgets/{category_ids['Rent']}/archive")).is_success
    day = TODAY - timedelta(days=runs)
    draft = w.budget | dict(
        category_id=w.cats["Rent"],
        start_date=str(day),
        end_date=str(day),
        rollover_enabled=True,
        rollover_cap="10.25",
    )
    daily = (await c.post("budgets", json=draft)).json()["id"]
    for action in ("allocate", "rollover"):
        times = []
        for i in range(runs):
            statements.clear()
            start = perf_counter()
            if action == "allocate":
                row = rent | dict(amount=str(3001 + i % 2))
                response = await c.put(splits, json=dict(allocations=[row]))
            else:
                response = await c.post(f"budgets/{daily}/rollover", json=dict(period_end=str(day)))
                day += timedelta(days=1)
            times.append((perf_counter() - start) * 1000)
            assert response.is_success
            if action == "allocate":
                assert response.json()[0]["spent_amount"] == "2500.00"
            else:
                assert response.json()["rollover_amount"] == "10.25"
                assert response.json()["start_date"] == str(day)
        timing(action, times, statements, len(response.content))


def test_populated_0005_upgrade(pg_server):
    with (
        postgres.fresh_database(pg_server) as url,
        create_engine(url, poolclass=NullPool).connect() as conn,
    ):
        config = alembic_config(conn)
        command.upgrade(config, "0005_ledger_workflows")
        with Session(conn) as db, db.begin():
            seed_categories(db)
        conn.execute(
            text("""
            WITH u AS (INSERT INTO users(email,full_name) VALUES
               ('legacy@example.test','Owner') RETURNING id),
            a AS (INSERT INTO accounts(user_id,name,account_type,opening_balance)
               SELECT id,'Cash','CASH',100 FROM u RETURNING id,user_id),
            b AS (INSERT INTO budgets(user_id,year,month,amount,alert_threshold)
               SELECT id,2024,2,123.45,73 FROM u),
            g AS (INSERT INTO savings_goals(user_id,title,target_amount)
               SELECT id,'Goal',100 FROM u RETURNING id),
            t AS (INSERT INTO transactions(user_id,account_id,category_id,title,
                 transaction_type,amount,transaction_date)
               SELECT a.user_id,a.id,c.id,'Rent','EXPENSE',10,current_date
               FROM a,categories c WHERE c.name='Rent')
            INSERT INTO goal_contributions(user_id,account_id,goal_id,contribution_type,
               amount,contribution_date) SELECT a.user_id,a.id,g.id,'DEPOSIT',50,current_date
               FROM a,g
        """)
        )
        snapshot = text("""
            SELECT a.user_id,a.id,a.opening_balance,t.id,t.amount,t.category_id,
                b.id,b.amount,g.id,g.target_amount,c.id,c.amount
            FROM accounts a,transactions t,budgets b,savings_goals g,goal_contributions c
        """)
        before = conn.execute(snapshot).one()
        conn.commit()
        for iteration in range(2):
            command.upgrade(config, "head")
            command.check(config)
            assert conn.execute(snapshot).one() == before
            assert conn.scalar(text("SELECT count(*) FROM categories WHERE is_default")) == 30
            assert conn.scalar(text("SELECT end_date FROM budget_period_records")) == date(
                2024, 2, 29
            )
            assert conn.scalar(text("SELECT percentage FROM budget_thresholds")) == 73
            conn.commit()
            if not iteration:
                command.downgrade(config, "0005_ledger_workflows")
                assert conn.execute(snapshot).one() == before
                conn.commit()
