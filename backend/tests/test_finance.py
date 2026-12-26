from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import Account, Transaction, Transfer, User
from app.repositories.ownership import ResourceNotFound
from app.schemas.finance import TransactionCreate
from app.services import financial_calculations as calc
from app.services.finance_service import create_transaction
from app.services.goal_service import record_contribution
from app.services.transfer_service import transfer_funds
from tests.conftest import TODAY, make_ledger


def test_savings_and_budget_math():
    assert calc.net_savings(Decimal("100.10"), Decimal("80.09")) == Decimal("20.01")
    assert calc.savings_percentage(0, 10) == Decimal("0.00")
    assert calc.savings_percentage(3, 1) == Decimal("66.67")
    assert calc.savings_percentage(100, 110) == Decimal("-10.00")
    assert calc.remaining_budget(Decimal("12.50"), Decimal("12.51")) == Decimal("-0.01")
    assert calc.budget_utilization(11, 10) == Decimal("110.00")
    with pytest.raises(ValueError):
        calc.budget_utilization(10, 0)
    with pytest.raises(TypeError):
        calc.net_savings(1.1, 1)


def test_decimal_ledger_and_date_boundaries(db, ledger, entry):
    assert calc.total_income(db, ledger.user) == calc.total_expenses(db, ledger.user) == 0
    income = dict(category_id=ledger.income, transaction_type="INCOME", amount=Decimal("100.01"))
    db.add_all(
        [
            Transaction(**(entry | income)),
            Transaction(**(entry | {"transaction_date": date(2026, 2, 1)})),
            Transaction(
                **(entry | {"transaction_date": date(2026, 2, 28), "amount": Decimal("0.01")})
            ),
            Transaction(
                **(entry | {"transaction_date": date(2026, 3, 1), "amount": Decimal("1.50")})
            ),
            Transaction(
                **(
                    entry
                    | dict(
                        user_id=ledger.admin,
                        account_id=ledger.foreign,
                        category_id=ledger.private,
                        amount=100,
                    )
                )
            ),
        ]
    )
    db.flush()
    assert calc.total_income(db, ledger.user) == Decimal("100.01")
    assert calc.total_expenses(db, ledger.user) == Decimal("11.56")
    assert calc.monthly_spending(db, ledger.user, 2026, 2) == Decimal("10.06")
    assert calc.category_spending(db, ledger.user, ledger.expense) == Decimal("11.56")
    assert calc.category_spending(db, ledger.admin, ledger.expense) == 0
    assert calc.current_account_balance(db, ledger.user, ledger.bank) == Decimal("188.70")
    assert calc.total_balance(db, ledger.user) == Decimal("188.70")
    with pytest.raises(ResourceNotFound):
        calc.current_account_balance(db, ledger.admin, ledger.bank)


def test_transfers_are_balanced_and_idempotent(db, ledger, transfer, entry):
    db.add(Transaction(**entry))
    db.flush()
    before = calc.total_balance(db, ledger.user)
    first = transfer_funds(db, **transfer)
    second = transfer_funds(db, **transfer)
    assert first.id == second.id
    assert first.source.id == ledger.bank and first.destination.id == ledger.cash
    assert calc.current_account_balance(db, ledger.user, ledger.bank) == Decimal("45.10")
    assert calc.current_account_balance(db, ledger.user, ledger.cash) == Decimal("45.10")
    assert calc.total_balance(db, ledger.user) == before
    assert calc.total_income(db, ledger.user) == 0
    assert calc.monthly_spending(db, ledger.user, 2026, 2) == Decimal("10.05")
    assert calc.total_expenses(db, ledger.user) == Decimal("10.05")
    with pytest.raises(ValueError, match="already used"):
        transfer_funds(db, **(transfer | {"amount": 50}))


def test_account_balances_preserve_currency_and_transfer_totals(db, ledger, entry):
    usd = Account(
        name="USD account",
        currency="USD",
        account_type="BANK",
        user_id=ledger.user,
        opening_balance=Decimal("50.00"),
    )
    db.add(usd)
    db.flush()
    db.add_all(
        [
            Transaction(
                **(
                    entry
                    | {
                        "transaction_type": "INCOME",
                        "category_id": ledger.income,
                        "amount": Decimal("200.00"),
                    }
                )
            ),
            Transaction(**(entry | {"is_void": True, "amount": Decimal("900.00")})),
            Transaction(
                **(
                    entry
                    | {
                        "user_id": ledger.user,
                        "account_id": usd.id,
                        "category_id": ledger.expense,
                        "amount": Decimal("7.25"),
                    }
                )
            ),
        ]
    )
    db.flush()
    transfer_funds(
        db,
        user_id=ledger.user,
        source_account_id=ledger.bank,
        destination_account_id=ledger.cash,
        amount=Decimal("25.00"),
        transfer_date=TODAY,
        idempotency_key="balance-aggregation",
    )

    balances = {row.Account.id: row.balance for row in calc.accounts_with_balances(db, ledger.user)}
    assert balances[ledger.bank] == Decimal("275.25")
    assert balances[ledger.cash] == Decimal("25.00")
    assert balances[usd.id] == Decimal("42.75")
    assert calc.total_balance(db, ledger.user) == Decimal("300.25")
    assert calc.total_balance(db, ledger.user, currency="USD") == Decimal("42.75")
    assert calc.current_account_balance(db, ledger.user, ledger.bank) == Decimal("275.25")


def test_transfer_rolls_back_with_parent_transaction(db, ledger, transfer):
    with pytest.raises(RuntimeError), db.begin_nested():
        transfer_funds(db, **transfer)
        assert calc.current_account_balance(db, ledger.user, ledger.cash) == Decimal("45.10")
        raise RuntimeError("simulated caller failure")
    assert calc.current_account_balance(db, ledger.user, ledger.cash) == 0
    assert calc.current_account_balance(db, ledger.user, ledger.bank) == Decimal("100.25")
    assert not db.scalar(select(Transfer).where(Transfer.user_id == ledger.user))


def test_transfer_validation(db, ledger, transfer):
    usd = Account(
        name="US", currency="USD", account_type="BANK", user_id=ledger.user, opening_balance=50
    )
    db.add(usd)
    db.flush()
    assert calc.total_balance(db, ledger.user) == Decimal("100.25")
    assert calc.total_balance(db, ledger.user, currency="USD") == 50
    for changes in (
        dict(destination_account_id=ledger.bank),
        dict(amount=0),
        dict(idempotency_key=" "),
        dict(destination_account_id=usd.id),
    ):
        with pytest.raises(ValueError):
            transfer_funds(db, **(transfer | changes))
    with pytest.raises(ResourceNotFound):
        transfer_funds(db, **(transfer | {"destination_account_id": ledger.foreign}))
    db.get(Account, ledger.cash).is_active = False
    with pytest.raises(ValueError, match="archived"):
        transfer_funds(db, **transfer)
    assert calc.current_account_balance(db, ledger.user, ledger.bank) == Decimal("100.25")


def test_goal_is_an_allocation_not_an_expense(db, ledger, contribution):
    record_contribution(db, **contribution)
    assert calc.goal_progress(db, ledger.user, ledger.goal) == Decimal("10.00")
    withdrawal = contribution | dict(contribution_type="WITHDRAWAL", amount=Decimal("4.50"))
    record_contribution(db, **withdrawal)
    assert calc.saved_amount(db, ledger.user, ledger.goal) == Decimal("15.50")
    assert calc.goal_progress(db, ledger.user, ledger.goal) == Decimal("7.75")
    assert calc.total_balance(db, ledger.user) == Decimal("100.25")
    assert calc.total_income(db, ledger.user) == calc.total_expenses(db, ledger.user) == 0
    with pytest.raises(ValueError, match="exceeds"):
        record_contribution(db, **(withdrawal | {"amount": Decimal("15.51")}))
    with pytest.raises(ValueError, match="exceeds"):
        record_contribution(db, **(withdrawal | {"account_id": ledger.cash}))
    with pytest.raises(ResourceNotFound):
        record_contribution(db, **(contribution | {"goal_id": ledger.other_goal}))
    with pytest.raises(ResourceNotFound):
        record_contribution(db, **(contribution | {"account_id": ledger.foreign}))
    assert calc.saved_amount(db, ledger.user, ledger.goal) == Decimal("15.50")


def concurrent_requests(engine, operation):
    """Start two independent transactions at a barrier and bound lock waits."""
    barrier = Barrier(2, timeout=10)

    def worker(index):
        with Session(engine, expire_on_commit=False) as session, session.begin():
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
            barrier.wait()
            return operation(session, index)

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(worker, (0, 1)))


def test_concurrent_withdrawals(engine):
    with Session(engine) as setup, setup.begin():
        ledger = make_ledger(setup)
        values = dict(
            user_id=ledger.user,
            account_id=ledger.bank,
            goal_id=ledger.goal,
            contribution_date=TODAY,
        )
        record_contribution(setup, **values, contribution_type="DEPOSIT", amount=100)

    def withdraw(session, index):
        try:
            record_contribution(session, **values, contribution_type="WITHDRAWAL", amount=75)
            return "accepted"
        except ValueError as exc:
            assert "exceeds" in str(exc)
            return "rejected"

    assert sorted(concurrent_requests(engine, withdraw)) == ["accepted", "rejected"]
    with Session(engine) as session:
        assert calc.saved_amount(session, ledger.user, ledger.goal) == 25


def test_standalone_writes_commit_without_caller_transaction(engine):
    with Session(engine) as setup, setup.begin():
        ledger = make_ledger(setup)
    with Session(engine, expire_on_commit=False) as session:
        transfer_funds(
            session,
            user_id=ledger.user,
            source_account_id=ledger.bank,
            destination_account_id=ledger.cash,
            amount=10,
            transfer_date=TODAY,
            idempotency_key="standalone",
        )
        record_contribution(
            session,
            user_id=ledger.user,
            account_id=ledger.cash,
            goal_id=ledger.goal,
            contribution_date=TODAY,
            contribution_type="DEPOSIT",
            amount=10,
        )
    with Session(engine) as session:
        assert calc.current_account_balance(session, ledger.user, ledger.cash) == 10
        assert calc.saved_amount(session, ledger.user, ledger.goal) == 10


@pytest.mark.parametrize("replay", [True, False])
def test_concurrent_transfer_requests(engine, replay):
    with Session(engine) as setup, setup.begin():
        ledger = make_ledger(setup)
        if not replay:
            # Either direction must be funded even if the cash debit locks first.
            setup.get(Account, ledger.bank).opening_balance = Decimal("90.25")
            setup.get(Account, ledger.cash).opening_balance = Decimal("10.00")

    def submit(session, index):
        reverse = index == 1 and not replay
        return transfer_funds(
            session,
            user_id=ledger.user,
            source_account_id=ledger.cash if reverse else ledger.bank,
            destination_account_id=ledger.bank if reverse else ledger.cash,
            amount=10,
            transfer_date=TODAY,
            idempotency_key="second" if reverse else "first",
        ).id

    results = concurrent_requests(engine, submit)
    assert (results[0] == results[1]) == replay
    with Session(engine) as session:
        count = session.scalar(select(func.count()).where(Transfer.user_id == ledger.user))
        assert count == (1 if replay else 2)
        assert calc.current_account_balance(session, ledger.user, ledger.cash) == 10
        assert calc.current_account_balance(session, ledger.user, ledger.bank) == Decimal("90.25")
        assert calc.total_balance(session, ledger.user) == Decimal("100.25")


@pytest.mark.parametrize("second", ["transfer", "expense"])
def test_concurrent_ledger_debits_cannot_overdraw(engine, second):
    with Session(engine) as setup, setup.begin():
        ledger = make_ledger(setup)

    def debit(session, index):
        try:
            if index == 1 and second == "expense":
                create_transaction(
                    session,
                    session.get(User, ledger.user),
                    TransactionCreate(
                        account_id=ledger.bank,
                        category_id=ledger.expense,
                        transaction_type="EXPENSE",
                        title="Fare",
                        amount="75.00",
                        transaction_date=TODAY,
                    ),
                )
            else:
                transfer_funds(
                    session,
                    user_id=ledger.user,
                    source_account_id=ledger.bank,
                    destination_account_id=ledger.cash,
                    amount=75,
                    transfer_date=TODAY,
                    idempotency_key=str(index),
                )
        except ValueError as exc:
            assert "Insufficient" in str(exc)
            return False
        return True

    assert sorted(concurrent_requests(engine, debit)) == [False, True]
    with Session(engine) as session:
        assert calc.current_account_balance(session, ledger.user, ledger.bank) == Decimal("25.25")
