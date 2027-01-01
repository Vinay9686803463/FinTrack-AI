from datetime import UTC, date, datetime
from decimal import Decimal
from statistics import median
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.models import Account, Category, Transaction, Transfer
from app.repositories import analytics_repository as queries
from app.schemas.analytics import Filters
from app.services.analytics_periods import dates
from app.services.analytics_service import Report, compare
from app.services.finance_service import local_date
from tests.auth_helpers import account, client, login
from tests.auth_helpers import test_app as build_app

PATHS = (
    "overview",
    "dashboard",
    "income-expenses",
    "spending-trends",
    "savings",
    "expense-categories",
    "accounts",
    "heatmap",
    "comparison",
    "net-worth",
    "top-expenses",
)
OPENED = datetime(2024, 1, 1, tzinfo=UTC)
FEB = dict(start_date=date(2024, 2, 1), end_date=date(2024, 2, 29))


@pytest.fixture
def anyio_backend():
    return "asyncio"


def add(db, ledger, amount, day, *, income=False, bank=None, category=None, void=False):
    db.add(
        Transaction(
            user_id=ledger.user,
            account_id=bank or ledger.bank,
            category_id=category or (ledger.income if income else ledger.expense),
            amount=Decimal(amount),
            title=f"Entry {amount}",
            transaction_date=date.fromisoformat(day),
            transaction_type="INCOME" if income else "EXPENSE",
            is_void=void,
        )
    )


@pytest.fixture
def portfolio(db, ledger):
    bank = db.get(Account, ledger.bank)
    wallet = db.get(Account, ledger.cash)
    bank.opening_balance = 10000
    bank.created_at = wallet.created_at = OPENED
    wallet.account_type = "WALLET"
    bank.account_type = "SAVINGS"
    add(db, ledger, "25000", "2024-02-02", income=True)
    add(db, ledger, "6000", "2024-02-12")
    add(db, ledger, "2000", "2024-02-29")
    add(db, ledger, "1000", "2024-02-27", void=True)
    db.add(
        Transfer(
            user_id=ledger.user,
            amount=5000,
            source_account_id=bank.id,
            destination_account_id=wallet.id,
            transfer_date=date(2024, 2, 14),
            idempotency_key=str(uuid4()),
        )
    )
    db.flush()
    return ledger


def test_reconcile_and_historical_closes(db, portfolio):
    report = Report(db, portfolio.user, Filters(**FEB)).overview()
    current = report["current"]
    assert (current["income"], current["expenses"], current["transactions"]) == (25000, 8000, 3)
    assert (current["net_savings"], current["savings_rate"]) == (17000, 68)
    assert (current["assets"], current["liabilities"], current["net_worth"]) == (27000, 0, 27000)
    assert current["daily_expenses"] == Decimal("275.86")
    assert [a["balance"] for a in report["accounts"]] == [22000, 5000]
    assert [a["transactions"] for a in report["accounts"]] == [3, 0]
    assert report["worth"][0]["net_worth"] == 10000
    assert report["worth"][1]["net_worth"] == 35000
    assert report["worth"][13]["net_worth"] == 29000
    assert report["worth"][-1]["net_worth"] == 27000
    assert report["changes"]["net_worth"]["percent"] == 170
    assert report["changes"]["income"]["percent"] is None
    assert report["series"][-1]["cumulative_savings"] == 17000
    assert len(report["calendar"]) == 29
    assert report["calendar"][26]["count"] == report["calendar"][26]["expenses"] == 0
    assert report["calendar"][-1]["count"] == 1
    assert report["calendar"][-1]["expenses"] == 2000
    assert [row["amount"] for row in report["top_expenses"]] == [6000, 2000]
    wallet = Report(db, portfolio.user, Filters(**FEB, account_id=portfolio.cash)).overview()
    assert wallet["worth"][12]["assets"] == 0
    assert wallet["worth"][13]["assets"] == 5000
    assert wallet["current"]["transactions"] == 0


@pytest.mark.parametrize(
    "interval,count", [("daily", 61), ("weekly", 10), ("monthly", 3), ("yearly", 2)]
)
def test_bucket_boundaries_and_carry(db, portfolio, interval, count):
    report = Report(
        db,
        portfolio.user,
        Filters(
            interval=interval,
            start_date=date(2023, 12, 31),
            end_date=date(2024, 2, 29),
        ),
    ).overview()
    assert len(report["series"]) == len(report["worth"]) == count
    assert report["series"][0]["start"] == date(2023, 12, 31)
    assert report["series"][-1]["end"] == date(2024, 2, 29)
    assert report["series"][-1]["cumulative_savings"] == 17000
    assert sum(p["expenses"] for p in report["series"]) == 8000
    assert report["current"]["monthly_income"] == Decimal("8333.33")
    assert report["worth"][0]["assets"] is None


def test_credit_card_archive_currency_and_backdates(db, portfolio):
    card = Account(
        user_id=portfolio.user,
        account_type="CREDIT_CARD",
        name="Card",
        created_at=datetime(2024, 2, 9, 18, 30, tzinfo=UTC),
        opening_balance=-100,
        credit_limit=500,
    )
    usd = Account(
        user_id=portfolio.user,
        account_type="CASH",
        name="Dollar",
        created_at=OPENED,
        currency="USD",
        opening_balance=999,
    )
    db.add_all([card, usd])
    db.flush()
    add(db, portfolio, "0.01", "2024-02-08", bank=card.id)
    add(db, portfolio, "1.23", "2024-02-08", bank=usd.id)
    db.get(Account, portfolio.bank).is_active = False
    db.get(Category, portfolio.expense).is_active = False
    report = Report(db, portfolio.user, Filters(**FEB)).overview()
    assert report["currencies"] == ["INR", "USD"]
    assert report["worth"][6]["net_worth"] == 35000
    assert report["worth"][7]["net_worth"] is None
    assert report["worth"][8]["net_worth"] is None
    assert report["worth"][9]["liabilities"] == Decimal("100.01")
    assert report["current"]["net_worth"] == Decimal("26899.99")
    assert report["current"]["assets"] == 27000
    assert report["categories"][0]["amount"] == Decimal("8000.01")
    foreign = Report(db, portfolio.user, Filters(**FEB, currency="USD")).overview()
    assert foreign["current"]["expenses"] == Decimal("1.23")
    assert foreign["current"]["net_worth"] == Decimal("997.77")


def test_category_share_tail_comparison_and_scope(db, portfolio):
    add(db, portfolio, "4000", "2024-01-15")
    for n in range(1, 7):
        cat = Category(user_id=portfolio.user, name=f"Other {n}", category_type="EXPENSE")
        db.add(cat)
        db.flush()
        add(db, portfolio, str(n), "2024-02-02", category=cat.id)
    report = Report(db, portfolio.user, Filters(**FEB)).overview()
    assert len(report["slices"]) == 6
    assert report["slices"][-1]["amount"] == 3
    assert report["categories"][0]["change"]["percent"] == 100
    assert report["categories"][0]["share"] == Decimal("99.74")
    assert len(report["top_expenses"]) == 5
    scoped = Report(db, portfolio.user, Filters(**FEB, category_id=portfolio.expense)).overview()
    assert scoped["current"]["income"] == 0
    assert scoped["current"]["savings_rate"] is None
    assert scoped["series"][-1]["cumulative_savings"] == -8000
    assert scoped["current"]["net_worth"] == report["current"]["net_worth"]
    assert scoped["changes"]["net_savings"]["percent"] is None
    assert scoped["changes"]["net_savings"]["difference"] == -4000


@pytest.mark.parametrize(
    "current,prior,percent", [(4, 0, None), (-5, -10, None), (-10, 20, -150), (0, 8, -100)]
)
def test_change_baselines(current, prior, percent):
    result = compare(current, prior)
    assert result["difference"] == current - prior
    assert result["percent"] == percent
    assert bool(result["reason"]) == (percent is None)


@pytest.mark.parametrize(
    "period,expected",
    [
        ("today", "03-07 03-07 03-06 03-06"),
        ("yesterday", "03-06 03-06 03-05 03-05"),
        ("this_week", "03-04 03-07 02-26 02-29"),
        ("last_week", "02-26 03-03 02-19 02-25"),
        ("last_7_days", "03-01 03-07 02-23 02-29"),
        ("last_30_days", "02-07 03-07 01-08 02-06"),
        ("this_month", "03-01 03-07 02-01 02-07"),
        ("last_month", "02-01 02-29 01-01 01-31"),
        ("last_3_months", "01-01 03-07 10-01 12-06"),
        ("last_6_months", "10-01 03-07 04-01 09-06"),
        ("this_year", "01-01 03-07 01-01 03-08"),
        ("last_year", "01-01 12-31 01-01 12-31"),
    ],
)
def test_calendar_presets(period, expected):
    span = dates(period, date(2024, 3, 7))
    assert " ".join(day.strftime("%m-%d") for day in span) == expected
    assert span[3] < span[0]


def test_midnight_partial_month_and_full_month():
    assert local_date("Asia/Kolkata", datetime(2024, 2, 29, 18, 30, tzinfo=UTC)) == date(2024, 3, 1)
    assert dates("this_month", date(2024, 3, 30))[-1] == date(2024, 2, 29)
    assert dates("this_month", date(2024, 2, 29))[-1] == date(2024, 1, 31)


@pytest.mark.parametrize(
    "instant,prior,first,today",
    [
        (datetime(2026, 12, 31, 18, 30, tzinfo=UTC), "2026-12-31", "2027-01-01", "2027-01-01"),
        (datetime(2024, 3, 1, 18, 30, tzinfo=UTC), "2024-02-29", "2024-03-01", "2024-03-02"),
    ],
)
def test_dashboard_month_to_date_at_local_midnight(
    db, ledger, monkeypatch, instant, prior, first, today
):
    monkeypatch.setattr(
        "app.services.analytics_periods.local_date", lambda zone: local_date(zone, instant)
    )
    add(db, ledger, "100", prior)
    add(db, ledger, "1500", first)
    add(db, ledger, "6000", today)
    add(db, ledger, "500", today)

    report = Report(db, ledger.user, Filters()).overview(dashboard=True)
    assert report["window"].start.isoformat() == first
    assert report["window"].end.isoformat() == today
    assert report["current"]["expenses"] == 8000
    assert report["dashboard"]["all_time_expenses"] == 8100


@pytest.mark.anyio
async def test_analytics_api_security_empty_and_limits(engine):
    owner = account(engine)
    app = build_app(engine)
    async with client(app) as c:
        for path in PATHS:
            assert (await c.get("analytics/" + path)).status_code == 401
        await login(c)
        for path in PATHS:
            response = await c.get("analytics/" + path)
            assert response.status_code == 200, (path, response.text[:140])
            assert "no-store" in response.headers["cache-control"]
            if path == "dashboard":
                data = response.json()
                assert data["current"]["expenses"] == data["current"]["net_worth"] == "0.00"
                assert data["current"]["savings_rate"] is None
                assert data["categories"] == data["accounts"] == data["dashboard"]["recent"] == []
        for params, status in [
            ({"user_id": str(owner)}, 422),
            ({"period": "wrong"}, 422),
            ({"start_date": "2024-02-30"}, 422),
            ({"interval": "hourly"}, 422),
            ({"category_id": "not-a-uuid"}, 422),
            ({"currency": "ZZZ"}, 400),
            ({"timezone": "../invalid"}, 400),
            ({"period": "custom"}, 400),
            ({"start_date": "2024-01-01", "end_date": "2023-12-31"}, 400),
            ({"start_date": "2024-01-01", "end_date": "2099-01-01"}, 400),
            ({"start_date": "2000-01-01", "end_date": "2005-01-01"}, 400),
            ({"start_date": "2021-01-01", "end_date": "2023-01-01", "interval": "daily"}, 400),
        ]:
            r = await c.get("analytics/overview", params=params)
            assert r.status_code == status, params
            assert str(owner) not in r.text and "not-a-uuid" not in r.text
        app.state.limiter.take("analytics", str(owner), 120, 60)
        for _ in range(120):
            r = await c.get("analytics/top-expenses")
            if r.status_code == 429:
                break
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    app.state.database.dispose()


@pytest.mark.anyio
async def test_cross_user_filters_and_no_shared_reports(engine):
    owner = account(engine)
    account(engine, email="other@example.org")
    with Session(engine) as db, db.begin():
        bank = Account(user_id=owner, name="Private bank", account_type="BANK", opening_balance=500)
        cat = Category(user_id=owner, name="Private cat", category_type="EXPENSE")
        db.add_all([bank, cat])
        db.flush()
        filters = {"account_id": bank.id, "category_id": cat.id}
        db.add(
            Transaction(
                user_id=owner,
                **filters,
                transaction_type="EXPENSE",
                title="Private",
                transaction_date=local_date("Asia/Kolkata"),
                amount=Decimal("0.11"),
            )
        )
    app = build_app(engine)
    async with client(app) as c:
        await login(c)
        result = await c.get("analytics/overview", params=filters)
        assert result.json()["current"]["expenses"] == "0.11"
        await login(c, email="other@example.org")
        for path in PATHS:
            response = await c.get("analytics/" + path)
            assert response.status_code == 200 and "Private" not in response.text
            if path == "dashboard":
                assert response.json()["current"]["net_worth"] == "0.00"
                continue
            for key, value in filters.items():
                denial = await c.get("analytics/" + path, params={key: str(value)})
                assert denial.status_code == 404
    app.state.database.dispose()


@pytest.mark.anyio
async def test_large_ledger_plan_and_request_budget(engine):
    owner = account(engine)
    today = local_date("Asia/Kolkata")
    with Session(engine) as db, db.begin():
        bank = Account(user_id=owner, name="Primary", account_type="BANK", opening_balance=50000)
        cat = Category(user_id=owner, name="Daily", category_type="EXPENSE")
        db.add_all([bank, cat])
        db.flush()
        db.execute(
            text("""
            INSERT INTO transactions
            (user_id, account_id, category_id, transaction_type, title, transaction_date, amount)
            SELECT :owner, :bank, :category, 'EXPENSE', 'Measurement', :day - (n % 365), 1.01
            FROM generate_series(1,10000) n
        """),
            dict(owner=owner, bank=bank.id, category=cat.id, day=today),
        )
        db.execute(text("ANALYZE transactions"))
        window = Report(db, owner, Filters(period="last_30_days")).window
        for query in (queries.daily, queries.balances):
            sql = query(owner, window).compile(engine, compile_kwargs={"literal_binds": True})
            plan = db.execute(text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + str(sql))).scalar()[
                0
            ]
            print(query.__name__, "ms", plan["Execution Time"], "rows", plan["Plan"]["Actual Rows"])
            indexes = {name for name in str(plan).split("'") if name.startswith("ix_")}
            print("Indexes:", sorted(indexes))
            # Two 30-day flow windows; positions collapse prior days into one carry.
            assert plan["Plan"]["Actual Rows"] == (60 if query is queries.daily else 31)
    app = build_app(engine)
    async with client(app) as c:
        await login(c)
        calls = []
        event.listen(
            app.state.database.session_factory.kw["bind"],
            "before_cursor_execute",
            lambda *args: calls.append(1),
        )
        for url, budget in [("overview?period=last_30_days", 9), ("dashboard", 13)]:
            times = []
            for _ in range(6):
                calls.clear()
                start = perf_counter()
                r = await c.get("analytics/" + url)
                times.append(round((perf_counter() - start) * 1000, 2))
                assert r.status_code == 200
                assert r.json()["current"]["net_worth"] == "39900.00"
                assert len(calls) <= budget
            print(
                url,
                "SQL",
                len(calls),
                "bytes",
                len(r.content),
                "cold + warm ms",
                times,
                "warm median",
                median(times[1:]),
            )
    app.state.database.dispose()
