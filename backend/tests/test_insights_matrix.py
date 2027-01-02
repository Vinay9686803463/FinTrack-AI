"""Grouped, parameterized verification for deterministic 8F/8G insights."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Budget,
    Category,
    GoalContribution,
    SavingsGoal,
    Subscription,
    Transaction,
    User,
)
from app.services import anomaly_detection as ad
from app.services import insight_reviews as reviews
from app.services import savings_recommendations as sr
from tests import auth_helpers as h

TODAY = date.today()


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _shift_month(day: date, months: int) -> date:
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def _seed_expense(
    db,
    ledger,
    amount,
    when,
    title="Shop",
    *,
    merchant=None,
    is_void=False,
    account_id=None,
    category_id=None,
):
    row = Transaction(
        user_id=ledger.user,
        account_id=account_id or ledger.bank,
        category_id=category_id or ledger.expense,
        transaction_type="EXPENSE",
        title=title,
        merchant_name=merchant,
        amount=Decimal(amount),
        transaction_date=when,
        is_void=is_void,
    )
    db.add(row)
    db.flush()
    return row


def _findings(grouped):
    return [item for group in grouped.values() for item in group]


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("50.00", False), ("5000.00", True)],
)
def test_large_expense_threshold_matrix(db, ledger, amount, expected):
    for month in range(6, 0, -1):
        day = _shift_month(TODAY, -month).replace(day=10)
        _seed_expense(db, ledger, "100.00", day, title="Regular")
    spike = _seed_expense(db, ledger, amount, TODAY - timedelta(days=2), title="Outlier")
    found = ad.detect_large_expense(db, ledger.user, today=TODAY)
    assert (spike.id in {item.entity_id for item in found}) is expected
    if expected:
        item = next(item for item in found if item.entity_id == spike.id)
        assert item.type == ad.ANOMALY_LARGE_EXPENSE
        assert item.severity in {"medium", "high"}
        assert "historical average" in item.historical_comparison
        assert item.dedupe_key == reviews.dedupe_key(ad.PREFIX, item.id)


@pytest.mark.parametrize("gap_days", [2, 20])
def test_duplicate_window_matrix(db, ledger, gap_days):
    first = _seed_expense(
        db,
        ledger,
        "250.00",
        TODAY - timedelta(days=gap_days + 2),
        title="Cafe A",
        merchant="Cafe A",
    )
    second = _seed_expense(
        db, ledger, "250.00", TODAY - timedelta(days=2), title="Cafe A", merchant="Cafe A"
    )
    found = ad.detect_potential_duplicate(db, ledger.user, today=TODAY)
    ids = {item.entity_id for item in found}
    assert (second.id in ids) is (gap_days <= 7)
    assert first.id not in ids


@pytest.mark.parametrize("currency,expected", [("INR", True), ("USD", False)])
def test_owner_currency_and_void_exclusion_matrix(db, ledger, currency, expected):
    for month in range(6, 0, -1):
        _seed_expense(db, ledger, "100.00", _shift_month(TODAY, -month).replace(day=10))
    spike = _seed_expense(db, ledger, "9000.00", TODAY - timedelta(days=1), title="Big")
    void = _seed_expense(
        db, ledger, "9500.00", TODAY - timedelta(days=1), title="Void", is_void=True
    )
    other_acc = Account(
        user_id=ledger.user,
        name="USD",
        account_type="BANK",
        opening_balance=Decimal("100.00"),
        currency="USD",
    )
    db.add(other_acc)
    db.flush()
    foreign_spike = _seed_expense(
        db, ledger, "9000.00", TODAY - timedelta(days=1), title="USD", account_id=other_acc.id
    )
    found = {
        item.entity_id for item in ad.detect_large_expense(db, ledger.user, currency, today=TODAY)
    }
    assert (spike.id in found) is expected
    assert void.id not in found
    assert foreign_spike.id not in (found if currency == "USD" else set())
    other_user = User(email=f"{uuid4()}@example.test", full_name="Other")
    db.add(other_user)
    db.flush()
    assert ad.detect_large_expense(db, other_user.id, "INR", today=TODAY) == []


def test_default_global_category_is_included_in_detection(db, ledger):
    """Regression: default categories have user_id NULL and must not be excluded."""
    default_cat = Category(
        name="Global Food", category_type="EXPENSE", is_default=True, user_id=None
    )
    db.add(default_cat)
    db.flush()
    for month in range(6, 0, -1):
        _seed_expense(
            db,
            ledger,
            "100.00",
            _shift_month(TODAY, -month).replace(day=10),
            category_id=default_cat.id,
        )
    spike = _seed_expense(
        db,
        ledger,
        "9000.00",
        TODAY - timedelta(days=1),
        title="Global spike",
        category_id=default_cat.id,
    )
    found = ad.detect_large_expense(db, ledger.user, "INR", today=TODAY)
    assert spike.id in {item.entity_id for item in found}


@pytest.mark.parametrize(
    "detector",
    [
        ad.detect_large_expense,
        ad.detect_potential_duplicate,
        ad.detect_unusual_merchant,
        ad.detect_unusual_frequency,
        ad.detect_spending_increase,
        ad.detect_category_spending_spike,
        ad.detect_budget_deviation,
    ],
)
def test_all_detectors_stable_ids_and_serialization(db, ledger, detector):
    for month in range(4, 0, -1):
        for day in (5, 12, 20):
            _seed_expense(
                db, ledger, "100.00", _shift_month(TODAY, -month).replace(day=day), title="Shop"
            )
    budget = Budget(
        user_id=ledger.user,
        name="Monthly",
        category_id=ledger.expense,
        amount=Decimal("100.00"),
        currency="INR",
        period_type="MONTHLY",
        start_date=_month_start(TODAY),
        end_date=_shift_month(_month_start(TODAY), 1) - timedelta(days=1),
        alert_threshold=80,
    )
    db.add(budget)
    db.flush()
    first = detector(db, ledger.user, "INR", today=TODAY)
    second = detector(db, ledger.user, "INR", today=TODAY)
    assert [(item.id, item.dedupe_key) for item in first] == [
        (item.id, item.dedupe_key) for item in second
    ]
    for item in first:
        payload = item.as_dict()
        assert payload["id"] == item.id
        assert payload["acknowledged"] is False
        assert payload["dismissed"] is False
        assert payload["review_id"] is None


def test_monthly_reviews_are_distinct_for_each_currency(db, ledger):
    usd = Account(user_id=ledger.user, name="Dollars", account_type="BANK", currency="USD")
    db.add(usd)
    db.flush()
    for account in [ledger.bank, usd.id]:
        for month, amount in [(-4, "500"), (-3, "500"), (-2, "500"), (-1, "2500")]:
            _seed_expense(db, ledger, amount, _shift_month(TODAY, month), account_id=account)
    rupees = ad.detect_spending_increase(db, ledger.user, "INR", today=TODAY)[0]
    dollars = ad.detect_spending_increase(db, ledger.user, "USD", today=TODAY)[0]
    assert rupees.dedupe_key != dollars.dedupe_key
    assert rupees.id == f"spending-increase:{_shift_month(TODAY, -1)}"
    assert reviews.aggregate_id("category:X", "USD") != reviews.aggregate_id("category:X", "INR")


def test_anomaly_persistence_ack_dismiss_and_history(db, ledger):
    for month in range(6, 0, -1):
        _seed_expense(db, ledger, "100.00", _shift_month(TODAY, -month).replace(day=10))
    spike = _seed_expense(db, ledger, "9000.00", TODAY - timedelta(days=1), title="Outlier")
    first = ad.persist_user_anomalies(db, ledger.user, "INR", today=TODAY)
    assert first["created"] >= 1
    second = ad.persist_user_anomalies(db, ledger.user, "INR", today=TODAY)
    assert second["created"] == 0
    finding = next(
        item
        for item in _findings(ad.detect_all_user_anomalies(db, ledger.user, "INR", today=TODAY))
        if item.entity_id == spike.id
    )
    row = reviews.resolve(db, ledger.user, finding.dedupe_key, lock=False)
    assert row is not None and row.is_read is False
    acked = reviews.acknowledge(db, ledger.user, finding.dedupe_key)
    assert acked.is_read and acked.read_at is not None
    assert ad.get_user_anomalies(db, ledger.user, "INR", today=TODAY)["total_count"] >= 1
    dismissed = reviews.dismiss(db, ledger.user, finding.dedupe_key)
    assert dismissed.dismissed_at is not None
    history = reviews.history(db, ledger.user, ad.PREFIX)
    assert any(entry["id"] == finding.id and entry["dismissed"] for entry in history)
    assert reviews.resolve(db, uuid4(), finding.dedupe_key, lock=False) is None


def test_subscription_estimates_match_active_costs_and_trial_expiry(db, ledger, monkeypatch):
    monkeypatch.setattr(sr.schedules, "today", lambda db, uid: TODAY)
    for name, status, end in [
        ("Weekly", "ACTIVE", None),
        ("Trial", "TRIAL", TODAY + timedelta(days=1)),
        ("Paused", "PAUSED", None),
    ]:
        db.add(
            Subscription(
                user_id=ledger.user,
                name=name,
                status=status,
                trial_end_date=end,
                amount=Decimal("84.00"),
                currency="INR",
                billing_cycle="WEEKLY",
                start_date=_shift_month(TODAY, -1),
                next_renewal_date=TODAY + timedelta(days=2),
            )
        )
    db.flush()
    active = sr.recommend_subscription_savings(db, ledger.user, today=TODAY)
    assert [item.title for item in active] == ["Review subscription: Weekly"]
    costs = sr.schedules.costs(db, ledger.user)["INR"]
    assert active[0].estimated_potential_savings == costs["monthly"] == Decimal("365.00")
    expired = sr.recommend_subscription_savings(db, ledger.user, today=TODAY + timedelta(days=1))
    assert len(expired) == 2


@pytest.mark.parametrize("priority", ["high", "medium", "low"])
def test_recommendation_priority_filter(db, ledger, priority):
    sub = Subscription(
        user_id=ledger.user,
        name="Streaming",
        amount=Decimal("600.00"),
        currency="INR",
        billing_cycle="MONTHLY",
        start_date=_shift_month(TODAY, -3),
        next_renewal_date=TODAY + timedelta(days=5),
    )
    db.add(sub)
    db.flush()
    full = sr.list_recommendations(db, ledger.user, "INR", today=TODAY)
    filtered = sr.list_recommendations(db, ledger.user, "INR", min_priority=priority, today=TODAY)
    order = {"high": 0, "medium": 1, "low": 2}
    assert all(order[i["priority"]] <= order[priority] for i in filtered["items"])
    assert len(filtered["items"]) <= len(full["items"])
    assert any(i["type"] == "SUBSCRIPTION_REVIEW" for i in full["items"])
    assert all("calculation_methodology" in i and "assumptions" in i for i in full["items"])


@pytest.mark.parametrize("deposit", [True, False])
def test_goal_recommendation_and_currency_isolation(db, ledger, deposit):
    goal = SavingsGoal(
        user_id=ledger.user, title="Trip", target_amount=Decimal("6000.00"), currency="INR"
    )
    db.add(goal)
    db.flush()
    if deposit:
        db.add(
            GoalContribution(
                user_id=ledger.user,
                goal_id=goal.id,
                account_id=ledger.bank,
                amount=Decimal("100.00"),
                contribution_date=TODAY - timedelta(days=10),
                contribution_type="DEPOSIT",
            )
        )
    db.flush()
    items = sr.generate_all_recommendations(db, ledger.user, "INR", today=TODAY)
    assert any(i.type == "SAVINGS_GOAL_CONTRIBUTION" and i.entity_id == goal.id for i in items) is (
        not deposit
    )
    assert sr.generate_all_recommendations(db, ledger.user, "USD", today=TODAY) == []


def test_recommendation_persistence_and_review(db, ledger):
    sub = Subscription(
        user_id=ledger.user,
        name="Cloud",
        amount=Decimal("1200.00"),
        currency="INR",
        billing_cycle="YEARLY",
        start_date=_shift_month(TODAY, -2),
        next_renewal_date=TODAY + timedelta(days=10),
    )
    db.add(sub)
    db.flush()
    assert sr.persist_recommendations(db, ledger.user, "INR", today=TODAY)["created"] >= 1
    assert sr.persist_recommendations(db, ledger.user, "INR", today=TODAY)["created"] == 0
    rec = next(
        i
        for i in sr.generate_all_recommendations(db, ledger.user, "INR", today=TODAY)
        if i.entity_id == sub.id
    )
    assert rec.estimated_potential_savings == Decimal("100.00")
    assert reviews.acknowledge(db, ledger.user, rec.dedupe_key).is_read
    assert reviews.dismiss(db, ledger.user, rec.dedupe_key).dismissed_at is not None
    assert any(
        e["id"] == rec.id and e["dismissed"] for e in reviews.history(db, ledger.user, sr.PREFIX)
    )


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine)
    yield app
    app.state.database.dispose()


def _api_seed(engine):
    with Session(engine) as db, db.begin():
        user = h.get_user(db)
        account = db.query(Account).filter(Account.user_id == user.id).first()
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
        expense = (
            db.query(Category)
            .filter(Category.user_id == user.id, Category.category_type == "EXPENSE")
            .first()
        )
        if not expense:
            expense = Category(user_id=user.id, name="Food", category_type="EXPENSE")
            db.add(expense)
            db.flush()
        for month in range(6, 0, -1):
            db.add(
                Transaction(
                    user_id=user.id,
                    account_id=account.id,
                    category_id=expense.id,
                    transaction_type="EXPENSE",
                    title="Regular",
                    amount=Decimal("100.00"),
                    transaction_date=_shift_month(TODAY, -month).replace(day=10),
                )
            )
        spike = Transaction(
            user_id=user.id,
            account_id=account.id,
            category_id=expense.id,
            transaction_type="EXPENSE",
            title="Outlier",
            amount=Decimal("9000.00"),
            transaction_date=TODAY - timedelta(days=1),
        )
        db.add(spike)
        db.flush()
        db.add(
            Subscription(
                user_id=user.id,
                name="Premium",
                amount=Decimal("600.00"),
                currency="INR",
                billing_cycle="MONTHLY",
                start_date=_shift_month(TODAY, -2),
                next_renewal_date=TODAY + timedelta(days=5),
            )
        )
        db.flush()
        return str(spike.id)


@pytest.mark.parametrize(
    ("path", "expected_status"),
    [
        ("anomaly/user", 200),
        ("anomaly/history", 200),
        ("anomaly/generate", 200),
        ("savings-recs", 200),
        ("savings-recs/priority?min_priority=high", 200),
        ("savings-recs/history", 200),
        ("savings-recs/generate", 200),
        ("anomaly/user?currency=usd", 422),
        ("savings-recs?min_priority=urgent", 422),
    ],
)
async def test_insight_api_routes(app, engine, path, expected_status):
    h.account(engine)
    _api_seed(engine)
    async with h.client(app) as c:
        await h.login(c)
        is_get = (
            path.startswith("anomaly/user")
            or path.startswith("anomaly/history")
            or path.startswith("savings-recs/history")
            or path == "savings-recs"
            or path.startswith("savings-recs?")
            or path.startswith("savings-recs/priority")
        )
        response = await c.get(path) if is_get else await c.post(path)
        assert response.status_code == expected_status, response.text


async def test_first_review_from_live_results_is_private_and_needs_no_generate(app, engine):
    h.account(engine)
    spike_id = _api_seed(engine)
    h.account(engine, email="other@example.com")
    async with h.client(app) as owner, h.client(app) as other:
        await h.login(owner)
        await h.login(other, email="other@example.com")
        findings = (await owner.get("anomaly/user")).json()["anomalies"]
        spike = next(
            row for row in findings[ad.ANOMALY_LARGE_EXPENSE] if row["entity_id"] == spike_id
        )
        items = (await owner.get("savings-recs")).json()["items"]
        subscription = next(row for row in items if row["type"] == "SUBSCRIPTION_REVIEW")
        for resource, item, action, flag in [
            ("anomaly", spike, "acknowledge", "acknowledged"),
            ("savings-recs", subscription, "dismiss", "dismissed"),
        ]:
            assert item["review_id"] is None
            path = f"{resource}/{item['id']}/{action}"
            history = f"{resource}/history"
            assert (await other.post(path)).status_code == 404
            assert (await owner.post(path, params={"currency": "USD"})).status_code == 404
            assert (await owner.get(history)).json()["items"] == []
            first = await owner.post(path)
            assert first.status_code == 200
            assert first.json()["review"][flag]
            assert (await owner.post(path)).json() == first.json()
            rows = (await owner.get(history)).json()["items"]
            assert len(rows) == 1 and rows[0]["id"] == item["id"] and rows[0][flag]
            assert (await other.get(history)).json()["items"] == []
        assert spike["action_url"] == f"/transactions/{spike_id}"
        assert (await owner.get("notifications")).json()["unread_count"] == 0


async def test_insight_review_persistence_via_api(app, engine):
    h.account(engine)
    spike_id = _api_seed(engine)
    async with h.client(app) as c:
        await h.login(c)
        generated = await c.post("anomaly/generate")
        assert generated.status_code == 200 and generated.json()["created"] >= 1
        assert (await c.post("savings-recs/generate")).json()["created"] >= 1

        anomalies = (await c.get("anomaly/user")).json()["anomalies"]
        large = next(
            item for item in anomalies[ad.ANOMALY_LARGE_EXPENSE] if item["entity_id"] == spike_id
        )
        inbox = (await c.get("notifications?kind=UNUSUAL_SPENDING")).json()
        assert inbox["unread_count"] >= 1
        assert (await c.post("notifications/read-all")).is_success
        assert (await c.delete(f"notifications/{inbox['items'][0]['id']}")).is_success
        assert (await c.delete(f"notifications/{large['review_id']}")).status_code == 404
        assert (await c.post("anomaly/generate")).json()["created"] == 0
        assert (await c.get("notifications")).json()["unread_count"] == 0
        history = (await c.get("anomaly/history")).json()["items"]
        assert all(not row["acknowledged"] and not row["dismissed"] for row in history)
        assert large["acknowledged"] is False
        ack = await c.post(f"anomaly/{large['id']}/acknowledge")
        assert ack.status_code == 200 and ack.json()["acknowledged"] is True
        dismiss = await c.post(f"anomaly/{large['id']}/dismiss")
        assert dismiss.status_code == 200 and dismiss.json()["dismissed"] is True
        missing = await c.post("anomaly/unknown-id/acknowledge")
        assert missing.status_code == 404
        assert any(
            e["id"] == large["id"] and e["dismissed"]
            for e in (await c.get("anomaly/history")).json()["items"]
        )

        tx = await c.get(f"anomaly/transaction/{spike_id}")
        assert tx.status_code == 200 and tx.json()["total_count"] >= 1
        assert (
            await c.get("anomaly/transaction/00000000-0000-0000-0000-000000000000")
        ).status_code == 404
        assert (await c.get("anomaly/transaction/not-a-uuid")).status_code == 422

        recs = (await c.get("savings-recs")).json()["items"]
        sub = next(r for r in recs if r["type"] == "SUBSCRIPTION_REVIEW")
        assert (await c.post(f"savings-recs/{sub['id']}/acknowledge")).status_code == 200
        assert (await c.post(f"savings-recs/{sub['id']}/dismiss")).status_code == 200
        assert any(
            e["id"] == sub["id"] and e["dismissed"]
            for e in (await c.get("savings-recs/history")).json()["items"]
        )
        assert (await c.post("savings-recs/unknown/dismiss")).status_code == 404


async def test_savings_recommendations_with_projected_budget(app, engine):
    h.account(engine)
    _api_seed(engine)
    today = date.today()
    start = today.replace(day=1)
    end = _shift_month(start, 1) - timedelta(days=1)
    with Session(engine) as db, db.begin():
        user = h.get_user(db)
        account = db.query(Account).filter(Account.user_id == user.id).one()
        category = (
            db.query(Category)
            .filter(Category.user_id == user.id, Category.category_type == "EXPENSE")
            .one()
        )
        db.add(
            Budget(
                user_id=user.id,
                name="Current month dining",
                category_id=category.id,
                amount=Decimal("100.00"),
                currency="INR",
                period_type="MONTHLY",
                start_date=start,
                end_date=end,
                alert_threshold=80,
            )
        )
        other = User(
            full_name="Other owner",
            email="other-insights-owner@example.com",
            password_hash=user.password_hash,
            is_verified=True,
        )
        db.add(other)
        db.flush()
        db.add(
            Subscription(
                user_id=other.id,
                name="Other private subscription",
                amount=Decimal("999.00"),
                currency="INR",
                billing_cycle="MONTHLY",
                start_date=start,
                next_renewal_date=today + timedelta(days=5),
            )
        )
        db.add(
            Transaction(
                user_id=user.id,
                account_id=account.id,
                category_id=category.id,
                transaction_type="EXPENSE",
                title="Current month expense",
                amount=Decimal("500.00"),
                transaction_date=today,
            )
        )
    async with h.client(app) as c:
        await h.login(c)
        response = await c.get("savings-recs?currency=INR")
        usd_response = await c.get("savings-recs?currency=USD")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["currency"] == "INR"
    budget_recommendation = next(
        item for item in payload["items"] if item["type"] == "BUDGET_ADJUSTMENT"
    )
    assert budget_recommendation["estimated_potential_savings"] is not None
    assert all("Other private" not in item["title"] for item in payload["items"])
    assert usd_response.status_code == 200
    assert usd_response.json() == {"items": [], "total_count": 0, "currency": "USD"}


def test_budget_recommendation_reads_forecast_limit_field(db, ledger, monkeypatch):
    budget_id = uuid4()
    calls = []

    def projected(db_session, user_id, *, currency):
        calls.append((db_session, user_id, currency))
        return [
            {
                "budget_id": str(budget_id),
                "name": "Dining",
                "currency": currency,
                "limit": "1000.00",
                "projected_month_end": "1250.00",
                "projected_exhausted": True,
            }
        ]

    monkeypatch.setattr(sr.forecast, "forecast_budget_utilization", projected)
    recommendations = sr.recommend_budget_adjustment(db, ledger.user, "USD", today=TODAY)

    assert calls == [(db, ledger.user, "USD")]
    assert len(recommendations) == 1
    assert recommendations[0].entity_id == budget_id
    assert recommendations[0].currency == "USD"
    assert recommendations[0].estimated_potential_savings == Decimal("250.00")


def test_empty_expense_history_skips_budget_adjustment(db, ledger):
    recommendations = sr.generate_all_recommendations(db, ledger.user, "INR", today=TODAY)
    assert all(item.type != "BUDGET_ADJUSTMENT" for item in recommendations)
