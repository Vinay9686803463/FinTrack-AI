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
