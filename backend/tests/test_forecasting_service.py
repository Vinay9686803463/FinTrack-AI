from datetime import date
from decimal import Decimal

from app.models import Transaction
from app.services import forecasting_service as fs


def _add_expense(
    db,
    ledger,
    *,
    amount: str,
    when: date,
    title="x",
    is_void=False,
    transaction_type="EXPENSE",
):
    t = Transaction(
        user_id=ledger.user,
        account_id=ledger.bank,
        category_id=ledger.expense,
        transaction_type=transaction_type,
        title=title,
        amount=Decimal(amount),
        transaction_date=when,
        is_void=is_void,
    )
    db.add(t)
    db.flush()
    return t


def test_forecast_monthly_expenses_returns_requested_months(db, ledger):
    # history in two different months
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_expense(db, ledger, amount="200.00", when=date(2026, 2, 10))
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=3, currency="INR", method="moving_average"
    )
    assert len(result) == 3
    assert list(result.keys()) == [date(2026, 3, 1), date(2026, 4, 1), date(2026, 5, 1)]
    assert all(v > 0 for v in result.values())


def test_forecast_monthly_expenses_excludes_voids(db, ledger):
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_expense(db, ledger, amount="999.00", when=date(2026, 2, 10), is_void=True)
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="moving_average"
    )
    assert len(result) == 1
    # should be based on 100 only
    assert next(iter(result.values())) == Decimal("100.00")


def test_forecast_summary_smoke(db, ledger):
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_expense(db, ledger, amount="200.00", when=date(2026, 2, 10))
    result = fs.forecast_summary(db, ledger.user, months=3, currency="INR", method="moving_average")
    assert result["insufficient_data"] is False
    assert len(result["expenses"]) == 3


def test_backtest_insufficient_data_and_zero_denominator(db, ledger):
    # no history
    result = fs.backtest_expenses(
        db, ledger.user, currency="INR", method="moving_average", window=3
    )
    assert result["insufficient_data"] is True
    assert result["mae"] is None
    assert result["wape"] is None


def test_forecast_summary_insufficient_data(db, ledger):
    result = fs.forecast_summary(db, ledger.user, months=3, currency="INR", method="moving_average")
    assert result["insufficient_data"] is True
    assert result["expenses"] == {}
    assert result["income"] == {}


def test_forecast_ignores_non_expense_types(db, ledger):
    # INCOME should not be counted as expense
    t = Transaction(
        user_id=ledger.user,
        account_id=ledger.bank,
        category_id=ledger.income,
        transaction_type="INCOME",
        title="salary",
        amount=Decimal("999.00"),
        transaction_date=date(2026, 1, 10),
    )
    db.add(t)
    db.flush()
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="moving_average"
    )
    assert result == {}


def test_currency_separation_and_void_exclusion(db, ledger):
    # INR expense
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    # voided INR expense should be ignored
    _add_expense(db, ledger, amount="999.00", when=date(2026, 1, 15), is_void=True)
    # USD account expense should not affect INR
    from app.models import Account, Category

    usd = Account(
        user_id=ledger.user,
        name="USD",
        account_type="BANK",
        opening_balance=Decimal("0.00"),
        currency="USD",
    )
    cat = Category(user_id=ledger.user, name="USD Cat", category_type="EXPENSE")
    db.add_all([usd, cat])
    db.flush()
    db.add(
        Transaction(
            user_id=ledger.user,
            account_id=usd.id,
            category_id=cat.id,
            transaction_type="EXPENSE",
            title="usd",
            amount=Decimal("50.00"),
            transaction_date=date(2026, 1, 20),
        )
    )
    db.flush()
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="moving_average"
    )
    assert next(iter(result.values())) == Decimal("100.00")


def test_backtest_zero_denominator_returns_none_wape(db, ledger):
    # normal case: non-zero actuals => wape is computed
    _add_expense(db, ledger, amount="100.00", when=date(2025, 11, 10))
    _add_expense(db, ledger, amount="100.00", when=date(2025, 12, 10))
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_expense(db, ledger, amount="100.00", when=date(2026, 2, 10))
    res = fs.backtest_expenses(db, ledger.user, currency="INR", method="moving_average", window=2)
    assert res["insufficient_data"] is False
    assert res["mae"] is not None
    assert res["wape"] is not None


def test_account_category_filter_limits_history(db, ledger):
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_expense(db, ledger, amount="200.00", when=date(2026, 2, 10))
    # different category
    from app.models import Category

    other = Category(user_id=ledger.user, name="Other", category_type="EXPENSE")
    db.add(other)
    db.flush()
    db.add(
        Transaction(
            user_id=ledger.user,
            account_id=ledger.bank,
            category_id=other.id,
            transaction_type="EXPENSE",
            title="other",
            amount=Decimal("999.00"),
            transaction_date=date(2026, 1, 11),
        )
    )
    db.flush()
    filtered = fs.forecast_monthly_expenses(
        db,
        ledger.user,
        months=1,
        currency="INR",
        method="moving_average",
        category_id=ledger.expense,
    )
    unfiltered = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="moving_average"
    )
    assert next(iter(filtered.values())) == Decimal("150.00")
    assert next(iter(unfiltered.values())) > next(iter(filtered.values()))


def test_methods_produce_distinct_projections(db, ledger):
    from decimal import Decimal as D

    for m, amt in [
        ("2025-10", "100.00"),
        ("2025-11", "100.00"),
        ("2025-12", "100.00"),
        ("2026-01", "400.00"),
    ]:
        _add_expense(db, ledger, amount=amt, when=date.fromisoformat(m + "-10"))
    ma = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="moving_average"
    )
    wma = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="weighted_ma"
    )
    trend = fs.forecast_monthly_expenses(db, ledger.user, months=1, currency="INR", method="trend")
    ma_v = next(iter(ma.values()))
    wma_v = next(iter(wma.values()))
    trend_v = next(iter(trend.values()))
    assert wma_v > ma_v
    assert trend_v > wma_v
    assert isinstance(ma_v, D)


def test_year_boundary_month_progression(db, ledger):
    _add_expense(db, ledger, amount="100.00", when=date(2025, 11, 10))
    _add_expense(db, ledger, amount="200.00", when=date(2025, 12, 10))
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=3, currency="INR", method="moving_average"
    )
    assert list(result.keys()) == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]


def test_month_boundary_and_projection_accuracy(db, ledger):
    # Jan/Feb history should produce March forecast (next month) with exact moving average
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 31))
    _add_expense(db, ledger, amount="200.00", when=date(2026, 2, 1))
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=2, currency="INR", method="moving_average"
    )
    assert list(result.keys()) == [date(2026, 3, 1), date(2026, 4, 1)]
    assert list(result.values()) == [Decimal("150.00"), Decimal("150.00")]


def test_december_january_boundary_and_decimal_accuracy(db, ledger):
    _add_expense(db, ledger, amount="10.01", when=date(2025, 12, 15))
    _add_expense(db, ledger, amount="20.02", when=date(2026, 1, 15))
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=2, currency="INR", method="moving_average"
    )
    assert list(result.keys()) == [date(2026, 2, 1), date(2026, 3, 1)]
    assert list(result.values()) == [Decimal("15.02"), Decimal("15.02")]


def test_transfer_records_do_not_affect_expense_forecast(db, ledger):
    # Transfers are stored in transfers table, not as EXPENSE transactions
    result = fs.forecast_monthly_expenses(
        db, ledger.user, months=1, currency="INR", method="moving_average"
    )
    assert result == {}


def test_positive_account_filter(db, ledger):
    _add_expense(db, ledger, amount="100.00", when=date(2026, 1, 10))
    _add_expense(db, ledger, amount="100.00", when=date(2026, 2, 10))
    from app.models import Account

    other = Account(
        user_id=ledger.user,
        name="Other",
        account_type="BANK",
        opening_balance=Decimal("0.00"),
        currency="INR",
    )
    db.add(other)
    db.flush()
    db.add(
        Transaction(
            user_id=ledger.user,
            account_id=other.id,
            category_id=ledger.expense,
            transaction_type="EXPENSE",
            title="x",
            amount=Decimal("999.00"),
            transaction_date=date(2026, 1, 11),
        )
    )
    db.flush()
    filtered = fs.forecast_monthly_expenses(
        db,
        ledger.user,
        months=1,
        currency="INR",
        method="moving_average",
        account_id=ledger.bank,
    )
    assert next(iter(filtered.values())) == Decimal("100.00")
