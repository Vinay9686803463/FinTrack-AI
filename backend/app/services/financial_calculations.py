"""Owner-scoped read models; no persisted balance or savings totals."""

from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Account, Category, GoalContribution, SavingsGoal, Transaction, Transfer
from app.repositories.ownership import ResourceNotFound, require_owned

ZERO = Decimal("0.00")


def _decimal(value: Decimal | int) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal | int):
        raise TypeError("Use Decimal or whole rupees")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Expected a finite amount")
    return result


def _percentage(amount: Decimal, base: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 48
        return (amount * 100 / base).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def net_savings(income: Decimal, expenses: Decimal) -> Decimal:
    return _decimal(income) - _decimal(expenses)


def savings_percentage(income: Decimal, expenses: Decimal) -> Decimal:
    savings = net_savings(income, expenses)
    return _percentage(savings, income) if income else ZERO


def budget_utilization(spent: Decimal, budget: Decimal) -> Decimal:
    if _decimal(budget) <= 0:
        raise ValueError("Budget must be positive")
    return _percentage(_decimal(spent), budget)


def remaining_budget(budget: Decimal, spent: Decimal) -> Decimal:
    return _decimal(budget) - _decimal(spent)


def _flow(session: Session, user_id: UUID, kind: str, currency: str, *filters) -> Decimal:
    query = (
        select(func.coalesce(func.sum(Transaction.amount), ZERO))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type == kind,
            Transaction.is_void.is_(False),
            *filters,
        )
    )
    return session.scalar(query)


def total_income(session: Session, user_id: UUID, *, currency: str = "INR") -> Decimal:
    return _flow(session, user_id, "INCOME", currency)


def total_expenses(session: Session, user_id: UUID, *, currency: str = "INR") -> Decimal:
    return _flow(session, user_id, "EXPENSE", currency)


def monthly_spending(
    session: Session, user_id: UUID, year: int, month: int, *, currency: str = "INR"
) -> Decimal:
    first = date(year, month, 1)
    last = first.replace(day=monthrange(year, month)[1])
    return _flow(
        session, user_id, "EXPENSE", currency, Transaction.transaction_date.between(first, last)
    )


def monthly_income(
    session: Session, user_id: UUID, year: int, month: int, *, currency: str = "INR"
) -> Decimal:
    first = date(year, month, 1)
    last = first.replace(day=monthrange(year, month)[1])
    return _flow(
        session, user_id, "INCOME", currency, Transaction.transaction_date.between(first, last)
    )


def category_spending(
    session: Session, user_id: UUID, category_id: UUID, *, currency: str = "INR"
) -> Decimal:
    return _flow(session, user_id, "EXPENSE", currency, Transaction.category_id == category_id)


def account_spending(
    session: Session, user_id: UUID, account_id: UUID, *, currency: str = "INR"
) -> Decimal:
    return _flow(session, user_id, "EXPENSE", currency, Transaction.account_id == account_id)


def category_breakdown(
    session: Session,
    user_id: UUID,
    *,
    currency: str = "INR",
    kind: str = "EXPENSE",
    by_account: bool = False,
) -> list[tuple[UUID, str, Decimal]]:
    dimension = Account if by_account else Category
    query = (
        select(
            dimension.id,
            dimension.name,
            func.coalesce(func.sum(Transaction.amount), ZERO),
        )
        .select_from(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .join(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type == kind,
            Transaction.is_void.is_(False),
        )
        .group_by(dimension.id, dimension.name)
        .order_by(func.sum(Transaction.amount).desc(), dimension.name, dimension.id)
    )
    return [(row[0], row[1], row[2]) for row in session.execute(query)]


def _account_balances(user_id: UUID):
    # One SQL statement and snapshot. Separate aggregates avoid join multiplication.
    signed = case(
        (Transaction.transaction_type == "INCOME", Transaction.amount), else_=-Transaction.amount
    )
    flow = (
        select(func.coalesce(func.sum(signed), ZERO))
        .where(
            Transaction.user_id == user_id,
            Transaction.account_id == Account.id,
            Transaction.is_void.is_(False),
        )
        .correlate(Account)
        .scalar_subquery()
    )

    def transfers(column):
        return (
            select(func.coalesce(func.sum(Transfer.amount), ZERO))
            .where(Transfer.user_id == user_id, column == Account.id)
            .correlate(Account)
            .scalar_subquery()
        )

    balance = (
        Account.opening_balance
        + flow
        + transfers(Transfer.destination_account_id)
        - transfers(Transfer.source_account_id)
    )
    return select(balance.label("balance")).where(Account.user_id == user_id)


def current_account_balance(session: Session, user_id: UUID, account_id: UUID) -> Decimal:
    balance = session.scalar(_account_balances(user_id).where(Account.id == account_id))
    if balance is None:
        raise ResourceNotFound("Account not found")
    return balance


def accounts_with_balances(session: Session, user_id: UUID):
    return session.execute(
        _account_balances(user_id)
        .add_columns(Account)
        .order_by(Account.is_active.desc(), Account.name, Account.id)
    )


def available_balance(balance: Decimal, account: Account) -> Decimal:
    limit = account.credit_limit if account.account_type == "CREDIT_CARD" else None
    return balance + (limit or ZERO)


def available_funds(session: Session, account: Account) -> Decimal:
    return available_balance(current_account_balance(session, account.user_id, account.id), account)


def total_balance(session: Session, user_id: UUID, *, currency: str = "INR") -> Decimal:
    balances = _account_balances(user_id).where(Account.currency == currency).subquery()
    return session.scalar(select(func.coalesce(func.sum(balances.c.balance), ZERO)))


def assets_and_liabilities(
    session: Session, user_id: UUID, *, currency: str = "INR"
) -> tuple[Decimal, Decimal]:
    balances = _account_balances(user_id).where(Account.currency == currency).subquery()
    assets = func.coalesce(
        func.sum(case((balances.c.balance > 0, balances.c.balance), else_=ZERO)), ZERO
    )
    liabilities = func.coalesce(
        func.sum(case((balances.c.balance < 0, -balances.c.balance), else_=ZERO)), ZERO
    )
    result = session.execute(select(assets, liabilities)).one()
    return result[0], result[1]


def saved_amount(
    session: Session,
    user_id: UUID,
    goal_id: UUID,
    *,
    account_id: UUID | None = None,
    since: date | None = None,
) -> Decimal:
    signed = case(
        (GoalContribution.contribution_type == "DEPOSIT", GoalContribution.amount),
        else_=-GoalContribution.amount,
    )
    query = select(func.coalesce(func.sum(signed), ZERO)).where(
        GoalContribution.user_id == user_id, GoalContribution.goal_id == goal_id
    )
    if account_id is not None:
        query = query.where(GoalContribution.account_id == account_id)
    if since is not None:
        query = query.where(GoalContribution.contribution_date >= since)
    return session.scalar(query)


def goal_progress(session: Session, user_id: UUID, goal_id: UUID) -> Decimal:
    goal = require_owned(session, SavingsGoal, user_id, goal_id)
    return _percentage(saved_amount(session, user_id, goal_id), goal.target_amount)
