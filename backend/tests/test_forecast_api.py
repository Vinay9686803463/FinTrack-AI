from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import Account, Category, SavingsGoal, Transaction, User
from tests import auth_helpers as h

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine)
    yield app
    app.state.database.dispose()


def _seed(engine):
    with Session(engine) as db:
        user = db.query(User).filter(User.email == h.EMAIL).one()
        account = db.query(Account).filter(Account.user_id == user.id).first()
        expense = (
            db.query(Category)
            .filter(Category.user_id == user.id, Category.category_type == "EXPENSE")
            .first()
        )
        income = (
            db.query(Category)
            .filter(Category.user_id == user.id, Category.category_type == "INCOME")
            .first()
        )
        if not account or not expense or not income:
            # create minimal fixtures
            if not account:
                account = Account(
                    user_id=user.id,
                    name="Bank",
                    account_type="BANK",
                    opening_balance=Decimal("0.00"),
                    currency="INR",
                )
                db.add(account)
                db.flush()
            if not expense:
                expense = Category(user_id=user.id, name="Food", category_type="EXPENSE")
                db.add(expense)
                db.flush()
            if not income:
                income = Category(user_id=user.id, name="Salary", category_type="INCOME")
                db.add(income)
                db.flush()
        db.add_all(
            [
                Transaction(
                    user_id=user.id,
                    account_id=account.id,
                    category_id=expense.id,
                    transaction_type="EXPENSE",
                    title="Jan",
                    amount=Decimal("100.00"),
                    transaction_date=date(2026, 1, 10),
                ),
                Transaction(
                    user_id=user.id,
                    account_id=account.id,
                    category_id=expense.id,
                    transaction_type="EXPENSE",
                    title="Feb",
                    amount=Decimal("200.00"),
                    transaction_date=date(2026, 2, 10),
                ),
                Transaction(
                    user_id=user.id,
                    account_id=account.id,
                    category_id=income.id,
                    transaction_type="INCOME",
                    title="Salary",
                    amount=Decimal("500.00"),
                    transaction_date=date(2026, 1, 1),
                ),
                Transaction(
                    user_id=user.id,
                    account_id=account.id,
                    category_id=income.id,
                    transaction_type="INCOME",
                    title="Salary2",
                    amount=Decimal("500.00"),
                    transaction_date=date(2026, 2, 1),
                ),
            ]
        )
        db.commit()


async def test_forecast_summary_and_endpoints_owner_scoped(app, engine):
    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        await h.login(c)
        r = await c.get("forecast/summary?months=3&currency=INR&method=moving_average")
        assert r.status_code == 200
        body = r.json()
        assert body["currency"] == "INR"
        assert len(body["expenses"]) == 3
        assert len(body["income"]) == 3
        assert "backtest" in body
        assert body["insufficient_data"] is False
        balances = await c.get(
            "forecast/account-balances?months=3&currency=inr&method=moving_average"
        )
        assert balances.status_code == 200
        assert balances.json()["forecast"] == body["account_balance"]
        assert balances.json()["method"] == body["method"]

        r2 = await c.get("forecast/monthly-expenses?months=2&currency=INR")
        assert r2.status_code == 200
        assert len(r2.json()["forecast"]) == 2

        r3 = await c.get("forecast/cashflow?months=2&currency=INR")
        assert r3.status_code == 200
        assert len(r3.json()["forecast"]) == 2

        r4 = await c.get("forecast/backtest?currency=INR&method=moving_average&window=1")
        assert r4.status_code == 200
        assert "mae" in r4.json()


async def test_forecast_requires_auth_and_validates_params(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        r = await c.get("forecast/summary")
        assert r.status_code == 401
        await h.login(c)
        bad = await c.get("forecast/summary?method=bad")
        assert bad.status_code == 422
        bad2 = await c.get("forecast/summary?months=0")
        assert bad2.status_code == 422


async def test_savings_goal_forecast_owner_scoped(app, engine):
    h.account(engine)
    # create goal directly
    with Session(engine) as db:
        user = db.query(User).filter(User.email == h.EMAIL).one()
        goal = SavingsGoal(
            user_id=user.id,
            title="Trip",
            target_amount=Decimal("1000.00"),
            currency="INR",
            target_date=date(2027, 1, 1),
            status="ACTIVE",
        )
        db.add(goal)
        db.commit()
        goal_id = goal.id
    async with h.client(app) as c:
        await h.login(c)
        r = await c.get(f"forecast/savings-goal/{goal_id}?months=3")
        assert r.status_code == 200
        body = r.json()
        assert body["goal_id"] == str(goal_id)
        assert len(body["forecast"]) == 3


async def test_forecast_owner_isolation(app, engine):
    h.account(engine)
    _seed(engine)
    h.account(engine, email="other-forecast@example.com", full_name="Other")
    async with h.client(app) as c:
        res = await c.post(
            "auth/login", json={"email": "other-forecast@example.com", "password": h.PASSWORD}
        )
        assert res.status_code == 200
        c.headers["Authorization"] = "Bearer " + res.json()["access_token"]
        r = await c.get("forecast/summary?months=3&currency=INR")
        assert r.status_code == 200
        body = r.json()
        assert body["insufficient_data"] is True
        assert body["expenses"] == {}


async def test_forecast_invalid_goal_id_and_params(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        bad = await c.get("forecast/savings-goal/not-a-uuid")
        assert bad.status_code == 422
        missing = await c.get("forecast/savings-goal/00000000-0000-0000-0000-000000000000")
        assert missing.status_code == 404


async def test_forecast_summary_account_filter_and_invalid_uuid(app, engine):
    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        await h.login(c)
        # invalid UUID
        bad = await c.get("forecast/summary?account_id=not-a-uuid")
        assert bad.status_code == 422
        # unknown but valid UUID should not leak data; returns insufficient/empty
        r = await c.get(
            "forecast/summary?months=3&currency=INR&account_id=00000000-0000-0000-0000-000000000000"
        )
        assert r.status_code == 200
        body = r.json()
        assert body["expenses"] == {}


async def test_forecast_summary_positive_filter_and_cross_owner_account(app, engine):
    h.account(engine)
    _seed(engine)
    # get own account id
    with Session(engine) as db:
        from app.core.security import hasher

        user = db.query(User).filter(User.email == h.EMAIL).one()
        own_account = db.query(Account).filter(Account.user_id == user.id).first()
        # other user + their account
        other = User(
            email="other2@example.com",
            password_hash=hasher.hash(h.PASSWORD),
            full_name="Other2",
            is_active=True,
            is_verified=True,
        )
        db.add(other)
        db.flush()
        other_acc = Account(
            user_id=other.id,
            name="OtherAcc",
            account_type="BANK",
            opening_balance=Decimal("0.00"),
            currency="INR",
        )
        other_cat = Category(user_id=other.id, name="OtherCat", category_type="EXPENSE")
        db.add_all([other_acc, other_cat])
        db.flush()
        db.add(
            Transaction(
                user_id=other.id,
                account_id=other_acc.id,
                category_id=other_cat.id,
                transaction_type="EXPENSE",
                title="x",
                amount=Decimal("999.00"),
                transaction_date=date(2026, 1, 10),
            )
        )
        db.commit()
        own_account_id = own_account.id
        other_account_id = other_acc.id

    async with h.client(app) as c:
        await h.login(c)
        ok = await c.get(f"forecast/summary?months=3&currency=INR&account_id={own_account_id}")
        assert ok.status_code == 200
        assert ok.json()["insufficient_data"] is False

        cross = await c.get(f"forecast/summary?months=3&currency=INR&account_id={other_account_id}")
        assert cross.status_code == 200
        body = cross.json()
        # must not leak other user's data
        assert body["expenses"] == {}
        assert body["insufficient_data"] is True


@pytest.mark.parametrize(
    "query",
    [
        "forecast/summary?months=0",
        "forecast/summary?months=25",
        "forecast/summary?currency=IN",
        "forecast/summary?currency=IN1",
        "forecast/monthly-expenses?method=unknown",
        "forecast/cashflow?method=unknown",
        "forecast/backtest?window=0",
        "forecast/backtest?window=13",
        "forecast/monthly-expenses?account_id=not-a-uuid",
        "forecast/monthly-expenses?category_id=not-a-uuid",
        "forecast/account-balances?months=99",
    ],
)
async def test_forecast_invalid_query_params(app, engine, query):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        r = await c.get(query)
        assert r.status_code == 422


async def test_forecast_api_account_and_category_filters(app, engine):
    h.account(engine)
    _seed(engine)
    with Session(engine) as db:
        user = db.query(User).filter(User.email == h.EMAIL).one()
        accounts = db.query(Account).filter(Account.user_id == user.id).all()
        bank = (
            next(a for a in accounts if a.name == "Bank")
            if any(a.name == "Bank" for a in accounts)
            else accounts[0]
        )
        other = Category(user_id=user.id, name="Travel", category_type="EXPENSE")
        db.add(other)
        db.flush()
        for month in (1, 2):
            db.add(
                Transaction(
                    user_id=user.id,
                    account_id=bank.id,
                    category_id=other.id,
                    transaction_type="EXPENSE",
                    title="Travel",
                    amount=Decimal("20.00"),
                    transaction_date=date(2026, month, 5),
                )
            )
        db.commit()
        cat_id, acc_id = str(other.id), str(bank.id)

    async with h.client(app) as c:
        await h.login(c)
        r = await c.get(
            f"forecast/summary?months=2&currency=INR&account_id={acc_id}&category_id={cat_id}"
        )
        assert r.status_code == 200
        body = r.json()
        assert body["filters"] == {"account_id": acc_id, "category_id": cat_id}
        assert all(v == "20.00" for v in body["expenses"].values())
        assert all(row["category_id"] == cat_id for row in body["category_projections"])
        bt = await c.get(f"forecast/backtest?currency=INR&account_id={acc_id}&category_id={cat_id}")
        assert bt.status_code == 200
        assert bt.json()["insufficient_data"] is True


async def test_forecast_cross_owner_category_id_does_not_leak(app, engine):
    h.account(engine)
    _seed(engine)
    with Session(engine) as db:
        from app.core.security import hasher

        other = User(
            email="other3@example.com",
            password_hash=hasher.hash(h.PASSWORD),
            full_name="Other3",
            is_active=True,
            is_verified=True,
        )
        db.add(other)
        db.flush()
        other_acc = Account(
            user_id=other.id,
            name="OA",
            account_type="BANK",
            opening_balance=Decimal("0.00"),
            currency="INR",
        )
        other_cat = Category(user_id=other.id, name="OC", category_type="EXPENSE")
        db.add_all([other_acc, other_cat])
        db.flush()
        db.add(
            Transaction(
                user_id=other.id,
                account_id=other_acc.id,
                category_id=other_cat.id,
                transaction_type="EXPENSE",
                title="x",
                amount=Decimal("999.00"),
                transaction_date=date(2026, 1, 10),
            )
        )
        db.commit()
        other_category_id = other_cat.id
    async with h.client(app) as c:
        await h.login(c)
        r = await c.get(f"forecast/summary?months=3&currency=INR&category_id={other_category_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["expenses"] == {}
        assert body["insufficient_data"] is True
