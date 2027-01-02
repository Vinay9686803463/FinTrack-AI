"""Grouped, parameterized verification matrix for deterministic forecasting."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models import (
    Account,
    Budget,
    Category,
    GoalContribution,
    RecurringTransaction,
    SavingsGoal,
    Transaction,
    Transfer,
)
from app.services import anomaly_detection as ad
from app.services import forecasting_service as fs
from app.services import savings_recommendations as sr


def _add_transaction(
    db,
    ledger,
    *,
    amount,
    when,
    transaction_type="EXPENSE",
    account_id=None,
    category_id=None,
    is_void=False,
    user_id=None,
):
    t = Transaction(
        user_id=user_id or ledger.user,
        account_id=account_id or ledger.bank,
        category_id=category_id or ledger.expense,
        transaction_type=transaction_type,
        title="matrix",
        amount=Decimal(amount),
        transaction_date=when,
        is_void=is_void,
    )
    db.add(t)
    db.flush()
    return t


@pytest.mark.parametrize("method", ["moving_average", "weighted_ma", "trend"])
@pytest.mark.parametrize("months", [1, 3, 12, 24])
def test_method_and_horizon_matrix(db, ledger, method, months):
    for i, amount in enumerate(["100.00", "150.00", "200.00"]):
        _add_transaction(
            db, ledger, amount=amount, when=date(2025, 11 + i, 10) if i < 2 else date(2026, 1, 10)
        )
    result = fs.forecast_monthly_expenses(db, ledger.user, months=months, method=method)
    assert len(result) == months
    assert all(isinstance(v, Decimal) and v > 0 for v in result.values())
    assert list(result.keys()) == sorted(result.keys())


@pytest.mark.parametrize("method", ["moving_average", "weighted_ma", "trend"])
def test_backtest_zero_and_positive_denominators(db, ledger, method, monkeypatch):
    # Transactions must be strictly positive, so a zero actuals denominator is
    # exercised by supplying a deterministic flat-zero history to the backtest.
    zero_history = {date(2026, month, 1): Decimal("0.00") for month in range(1, 7)}
    monkeypatch.setattr(fs, "_monthly_spending_history", lambda *a, **kw: zero_history)
    zero = fs.backtest_expenses(db, ledger.user, method=method, window=2)
    assert zero["samples"] == 2
    assert zero["mae"] == "0.00"
    assert zero["wape"] is None
    assert zero["insufficient_data"] is False
    monkeypatch.undo()

    # positive-denominator history with a spike
    monkeypatch.setattr(
        fs,
        "_monthly_spending_history",
        lambda *a, **kw: {
            date(2026, month, 1): Decimal("100.00" if month < 6 else "300.00")
            for month in range(1, 7)
        },
    )
    positive = fs.backtest_expenses(db, ledger.user, method=method, window=2)
    assert positive["samples"] == 2
    assert Decimal(positive["mae"]) >= 0
    assert Decimal(positive["wape"]) >= 0


def test_currency_and_account_separation(db, ledger):
    usd = Account(
        user_id=ledger.user,
        name="USD",
        account_type="BANK",
        currency="USD",
        opening_balance=Decimal("50.00"),
    )
    db.add(usd)
    db.flush()
    _add_transaction(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_transaction(db, ledger, amount="200.00", when=date(2026, 2, 10), account_id=usd.id)
    _add_transaction(db, ledger, amount="50.00", when=date(2026, 1, 15), account_id=ledger.cash)

    inr = fs.forecast_monthly_expenses(db, ledger.user, months=1, currency="INR")
    usd_f = fs.forecast_monthly_expenses(db, ledger.user, months=1, currency="USD")
    assert inr == {date(2026, 2, 1): Decimal("150.00")}
    assert usd_f == {date(2026, 3, 1): Decimal("200.00")}
    assert fs._monthly_spending_history(db, ledger.user, currency="INR") == {
        date(2026, 1, 1): Decimal("150.00")
    }
    assert fs._monthly_spending_history(db, ledger.user, currency="USD") == {
        date(2026, 2, 1): Decimal("200.00")
    }

    cash_only = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", account_id=ledger.cash
    )
    assert next(iter(cash_only.values())) == Decimal("50.00")


def test_void_archived_and_foreign_owner_excluded(db, ledger):
    archived = Account(
        user_id=ledger.user,
        name="Old",
        account_type="BANK",
        is_active=False,
    )
    db.add(archived)
    db.flush()
    _add_transaction(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_transaction(db, ledger, amount="900.00", when=date(2026, 1, 11), is_void=True)
    _add_transaction(db, ledger, amount="700.00", when=date(2026, 1, 12), account_id=archived.id)
    _add_transaction(
        db,
        ledger,
        amount="500.00",
        when=date(2026, 1, 13),
        user_id=ledger.admin,
        account_id=ledger.foreign,
        category_id=ledger.private,
    )

    owner = fs.forecast_monthly_expenses(db, ledger.user, months=1)
    other = fs.forecast_monthly_expenses(db, ledger.admin, months=1)
    assert next(iter(owner.values())) == Decimal("100.00")
    assert other == {date(2026, 2, 1): Decimal("500.00")}


def test_category_filter_and_transfer_exclusion(db, ledger):
    books = db.get(Category, ledger.expense)
    other_cat = Category(user_id=ledger.user, name="Travel", category_type="EXPENSE")
    db.add(other_cat)
    db.flush()
    _add_transaction(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_transaction(db, ledger, amount="40.00", when=date(2026, 1, 11), category_id=other_cat.id)
    # internal transfers are stored in the Transfer table and must not affect forecasts
    db.add(
        Transfer(
            user_id=ledger.user,
            source_account_id=ledger.bank,
            destination_account_id=ledger.cash,
            amount=Decimal("999.00"),
            transfer_date=date(2026, 2, 10),
            idempotency_key="forecast-matrix-transfer",
        )
    )
    db.flush()
    assert fs._monthly_income_history(db, ledger.user, currency="INR") == {}
    assert fs._monthly_spending_history(db, ledger.user, currency="INR") == {
        date(2026, 1, 1): Decimal("140.00")
    }

    books_only = fs.forecast_monthly_expenses(db, ledger.user, months=1, category_id=books.id)
    travel_only = fs.forecast_monthly_expenses(db, ledger.user, months=1, category_id=other_cat.id)
    assert next(iter(books_only.values())) == Decimal("100.00")
    assert next(iter(travel_only.values())) == Decimal("40.00")


@pytest.mark.parametrize(
    ("year_offset", "start_month", "end_month", "expected_first_month", "expected_last_month"),
    [
        (-1, 11, 12, 1, 3),  # Nov/Dec of last year -> Jan..Mar of current year
        (-2, 12, 1, 2, 4),  # Dec of two years ago / Jan of last year -> Feb..Apr
    ],
)
def test_month_and_year_boundaries(
    db, ledger, year_offset, start_month, end_month, expected_first_month, expected_last_month
):
    today = date.today()
    start = date(today.year + year_offset, start_month, 10)
    end = date(today.year + year_offset + (1 if start_month == 12 else 0), end_month, 10)
    expected_first = date(today.year + year_offset + 1, expected_first_month, 1)
    expected_last = date(today.year + year_offset + 1, expected_last_month, 1)
    _add_transaction(db, ledger, amount="100.00", when=start)
    _add_transaction(db, ledger, amount="200.00", when=end)
    result = fs.forecast_monthly_expenses(db, ledger.user, months=3, method="moving_average")
    assert list(result.keys())[0] == expected_first
    assert list(result.keys())[-1] == expected_last


@pytest.mark.parametrize(
    ("method", "net", "first_balance"),
    [("moving_average", "105.00", "415.25"), ("trend", "150.00", "460.25")],
)
def test_forecast_balance_reconciles_with_selected_method(db, ledger, method, net, first_balance):
    for offset, income, expense in [(-2, "100.00", "10.00"), (-1, "150.00", "30.00")]:
        month = fs._add_months(fs.schedules.today(db, ledger.user), offset)
        _add_transaction(db, ledger, amount=expense, when=month)
        _add_transaction(
            db,
            ledger,
            amount=income,
            when=month,
            transaction_type="INCOME",
            category_id=ledger.income,
        )
    data = fs.forecast_summary(db, ledger.user, months=3, method=method, account_id=ledger.bank)
    first = next(iter(data["cashflow"]))
    assert data["cashflow"][first]["net"] == net
    assert data["account_balance"][first] == first_balance
    prior = Decimal("310.25")
    for month, row in data["cashflow"].items():
        prior += Decimal(row["net"])
        assert Decimal(data["account_balance"][month]) == prior


def test_forecast_sparse_history_uses_one_horizon_and_skips_unavailable_income(db, ledger):
    today = fs.schedules.today(db, ledger.user)
    for offset in (-5, -3):
        _add_transaction(db, ledger, amount="10", when=fs._add_months(today, offset))
    _add_transaction(
        db,
        ledger,
        amount="75",
        transaction_type="INCOME",
        category_id=ledger.income,
        when=fs._add_months(today, -1),
    )
    data = fs.forecast_summary(db, ledger.user, months=3, account_id=ledger.bank)
    assert data["income"] == {}
    assert list(data["cashflow"]) == list(data["expenses"]) == list(data["account_balance"])
    assert {row["net"] for row in data["cashflow"].values()} == {"-10.00"}
    assert list(data["account_balance"].values()) == ["145.25", "135.25", "125.25"]
    assert list(data["cashflow"]) == [str(fs._add_months(today, i)) for i in range(1, 4)]


def test_budget_period_and_rollover_reconcile_across_insights(db, ledger, monkeypatch):
    day = date(2027, 1, 2)
    monkeypatch.setattr(fs.schedules, "today", lambda db, uid: day)
    budget = Budget(
        user_id=ledger.user,
        category_id=ledger.expense,
        name="Week",
        amount=Decimal("100"),
        rollover_amount=Decimal("50"),
        rollover_enabled=True,
        currency="INR",
        period_type="WEEKLY",
        start_date=date(2026, 12, 28),
        end_date=date(2027, 1, 3),
    )
    db.add(budget)
    for date_text, amount in [
        ("2026-12-27", "50"),
        ("2026-12-29", "80"),
        ("2027-01-02", "30"),
        ("2027-01-03", "50"),
    ]:
        _add_transaction(db, ledger, amount=amount, when=date.fromisoformat(date_text))
    result = fs.forecast_budget_utilization(db, ledger.user)[0]
    assert Decimal(result["limit"]) == Decimal("150.00")
    assert result["spent_this_month"] == "30.00"
    assert result["spent_to_date"] == "110.00"
    assert result["remaining"] == "40.00"
    assert result["projected_period_end"] == "128.33"
    assert result["projected_exhausted"] is False
    assert ad.detect_budget_deviation(db, ledger.user) == []
    assert sr.recommend_budget_adjustment(db, ledger.user) == []
    _add_transaction(db, ledger, amount="25", when=day)
    assert ad.detect_budget_deviation(db, ledger.user)[0].amount == Decimal("135")
    assert sr.recommend_budget_adjustment(db, ledger.user)[
        0
    ].estimated_potential_savings == Decimal("7.50")


def test_goal_estimates_use_net_savings_and_filter_currency(db, ledger):
    today = date.today()
    for kind, amount in [("DEPOSIT", "90"), ("WITHDRAWAL", "30")]:
        db.add(
            GoalContribution(
                user_id=ledger.user,
                goal_id=ledger.goal,
                account_id=ledger.bank,
                contribution_type=kind,
                amount=Decimal(amount),
                contribution_date=today - timedelta(days=110),
            )
        )
    db.add(SavingsGoal(user_id=ledger.user, title="USD", target_amount=100, currency="USD"))
    db.flush()
    data = fs.forecast_summary(db, ledger.user, months=2)
    assert [g["title"] for g in data["savings_goal_projections"]] == ["Study"]
    assert list(data["savings_goal_projections"][0]["projection"].values()) == ["70.00", "80.00"]
    advice = sr.recommend_savings_goal_related(db, ledger.user, today=today)
    assert "23.33 per month" in advice[0].explanation
    assert "remaining 140.00" in advice[0].explanation


def test_summary_filters_propagate_to_all_projections(db, ledger):
    other_cat = Category(user_id=ledger.user, name="Travel", category_type="EXPENSE")
    db.add(other_cat)
    db.flush()
    _add_transaction(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_transaction(db, ledger, amount="100.00", when=date(2026, 2, 10))
    _add_transaction(db, ledger, amount="25.00", when=date(2026, 1, 11), category_id=other_cat.id)
    _add_transaction(db, ledger, amount="25.00", when=date(2026, 2, 11), category_id=other_cat.id)

    summary = fs.forecast_summary(
        db,
        ledger.user,
        months=2,
        currency="INR",
        category_id=other_cat.id,
    )
    assert summary["filters"]["category_id"] == str(other_cat.id)
    assert all(v == "25.00" for v in summary["expenses"].values())
    assert all(row["category_id"] == str(other_cat.id) for row in summary["category_projections"])
    assert all(
        v == "25.00" for v in summary["cashflow"].values() for k, v in v.items() if k == "expenses"
    )


@pytest.mark.parametrize(
    ("frequency", "amount", "expected_monthly"),
    [
        ("MONTHLY", "100.00", "100.00"),
        ("YEARLY", "1200.00", "100.00"),
        ("QUARTERLY", "300.00", "100.00"),
        ("WEEKLY", "100.00", "433.33"),
    ],
)
def test_recurring_impact_normalizes_frequency(db, ledger, frequency, amount, expected_monthly):
    db.add(
        RecurringTransaction(
            user_id=ledger.user,
            account_id=ledger.bank,
            category_id=ledger.expense,
            title="Sub",
            amount=Decimal(amount),
            transaction_type="EXPENSE",
            payment_method="OTHER",
            frequency=frequency,
            currency="INR",
            start_date=date(2026, 1, 1),
            next_execution_date=date(2026, 2, 1),
        )
    )
    db.flush()
    impact = fs.forecast_recurring_impact(db, ledger.user, currency="INR")
    assert impact["monthly_expense"] == expected_monthly
    assert impact["items"][0]["monthly_amount"] == expected_monthly
    filtered = fs.forecast_summary(db, ledger.user, category_id=ledger.income)
    assert filtered["recurring_impact"]["items"] == []
    assert filtered["recurring_impact"]["monthly_expense"] == "0.00"


def test_goal_date_pacing_reaches_target_without_monthly_rounding_drift(db, ledger, monkeypatch):
    monkeypatch.setattr(fs.schedules, "today", lambda db, uid: date(2026, 12, 3))
    goal = SavingsGoal(
        user_id=ledger.user,
        title="Course",
        currency="INR",
        target_amount=Decimal("100.00"),
        target_date=date(2027, 3, 3),
    )
    db.add(goal)
    db.flush()
    projected = fs.forecast_savings_goal_progress(db, ledger.user, goal_id=goal.id, months=3)
    assert list(projected.values()) == [Decimal("33.33"), Decimal("66.67"), Decimal("100.00")]
    goal.status = "PAUSED"
    paused = fs.forecast_savings_goal_progress(db, ledger.user, goal_id=goal.id, months=3)
    assert set(paused.values()) == {Decimal("0.00")}


def test_budget_and_savings_goal_projections(db, ledger):
    db.add(
        Budget(
            user_id=ledger.user,
            name="Books",
            category_id=ledger.expense,
            amount=Decimal("100.00"),
            currency="INR",
            period_type="MONTHLY",
            start_date=date(2026, 1, 1),
            end_date=date(2027, 1, 1),
        )
    )
    db.add(
        GoalContribution(
            user_id=ledger.user,
            goal_id=ledger.goal,
            account_id=ledger.bank,
            amount=Decimal("50.00"),
            contribution_type="DEPOSIT",
            contribution_date=date.today(),
        )
    )
    db.flush()
    budgets = fs.forecast_budget_utilization(db, ledger.user, currency="INR")
    assert len(budgets) == 1
    assert budgets[0]["currency"] == "INR"
    assert "projected_month_end" in budgets[0]
    assert isinstance(budgets[0]["projected_exhausted"], bool)

    goals = fs.forecast_savings_goals(db, ledger.user, months=3)
    assert len(goals) == 1
    assert len(goals[0]["projection"]) == 3
    assert fs.forecast_savings_goal_progress(db, ledger.admin, goal_id=ledger.goal) == {}


def test_owner_scoping_of_recurring_and_budget(db, ledger):
    db.add(
        RecurringTransaction(
            user_id=ledger.admin,
            account_id=ledger.foreign,
            category_id=ledger.private,
            title="Hidden",
            amount=Decimal("9999.00"),
            transaction_type="EXPENSE",
            payment_method="OTHER",
            frequency="MONTHLY",
            currency="INR",
            start_date=date(2026, 1, 1),
            next_execution_date=date(2026, 2, 1),
        )
    )
    db.add(
        Budget(
            user_id=ledger.admin,
            name="Hidden",
            amount=Decimal("5000.00"),
            currency="INR",
            period_type="MONTHLY",
            start_date=date(2026, 1, 1),
            end_date=date(2027, 1, 1),
        )
    )
    db.flush()
    assert fs.forecast_recurring_impact(db, ledger.user, currency="INR")["items"] == []
    assert fs.forecast_budget_utilization(db, ledger.user, currency="INR") == []
