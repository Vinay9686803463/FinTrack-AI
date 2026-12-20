"""Set-based reads. No per-point round trips or ORM history materialization."""

from sqlalchemy import Date, case, cast, func, or_, select, union_all

from app.models import Account, Category, Transaction, Transfer
from app.repositories.finance_repository import activity
from app.services.financial_calculations import ZERO


def flow_filters(owner, window):
    checks = [
        Transaction.user_id == owner,
        Account.user_id == owner,
        Account.currency == window.currency,
        Transaction.is_void.is_(False),
    ]
    if window.account_id:
        checks.append(Transaction.account_id == window.account_id)
    if window.category_id:
        checks.append(Transaction.category_id == window.category_id)
    return checks


def flows(owner, window, *columns):
    return (
        select(*columns)
        .select_from(Transaction)
        .join(Account, Account.id == Transaction.account_id)
        .where(*flow_filters(owner, window))
    )


def ranges(window):
    day = Transaction.transaction_date
    return (
        day.between(window.start, window.end),
        day.between(window.previous_start, window.previous_end),
    )


def flow_sum(kind):
    return func.coalesce(
        func.sum(Transaction.amount).filter(Transaction.transaction_type == kind), ZERO
    )


def daily(owner, window):
    current, previous = ranges(window)
    day = Transaction.transaction_date
    return (
        flows(
            owner,
            window,
            day.label("day"),
            flow_sum("INCOME").label("income"),
            flow_sum("EXPENSE").label("expenses"),
            func.count().label("transactions"),
            func.count().filter(Transaction.transaction_type == "EXPENSE").label("count"),
        )
        .where(or_(current, previous))
        .group_by(day)
        .order_by(day)
    )


def category_totals(owner, window):
    current, previous = ranges(window)
    return (
        flows(
            owner,
            window,
            Category.id,
            Category.name,
            Category.color,
            func.coalesce(func.sum(Transaction.amount).filter(current), ZERO).label("amount"),
            func.coalesce(func.sum(Transaction.amount).filter(previous), ZERO).label("previous"),
        )
        .join(Category, Category.id == Transaction.category_id)
        .where(
            or_(current, previous),
            Transaction.transaction_type == "EXPENSE",
            or_(Category.user_id == owner, Category.user_id.is_(None)),
        )
        .group_by(Category.id)
        .order_by(
            func.sum(Transaction.amount).filter(current).desc().nulls_last(),
            Category.name,
            Category.id,
        )
    )


def account_totals(owner, window):
    return (
        flows(
            owner,
            window,
            Transaction.account_id,
            func.count().label("transactions"),
            flow_sum("INCOME").label("income"),
            flow_sum("EXPENSE").label("expenses"),
        )
        .where(ranges(window)[0])
        .group_by(Transaction.account_id)
    )


def balances(owner, window):
    """Collapse pre-window history before computing each account's running ledger."""
    ids = select(Account.id).where(Account.user_id == owner, Account.currency == window.currency)
    if window.account_id:
        ids = ids.where(Account.id == window.account_id)
    scope = ids.cte("scope")
    signed = case(
        (Transaction.transaction_type == "INCOME", Transaction.amount), else_=-Transaction.amount
    )
    entries = select(
        Transaction.account_id.label("account"),
        Transaction.transaction_date.label("day"),
        signed.label("delta"),
    ).where(
        Transaction.user_id == owner,
        Transaction.is_void.is_(False),
        Transaction.transaction_date <= window.end,
    )

    def leg(column, amount):
        return select(column, Transfer.transfer_date, amount).where(
            Transfer.user_id == owner, Transfer.transfer_date <= window.end
        )

    movements = union_all(
        entries,
        leg(Transfer.source_account_id, -Transfer.amount),
        leg(Transfer.destination_account_id, Transfer.amount),
    ).subquery()
    c = movements.c
    # One carry-in at the previous cutoff, one for any gap before this window.
    cutoff = case(
        (c.day <= window.previous_end, window.previous_end),
        (c.day < window.start, window.start),
        else_=c.day,
    )
    grouped = (
        select(
            c.account,
            cutoff.label("day"),
            func.min(c.day).label("first_day"),
            func.sum(c.delta).label("delta"),
        )
        .join(scope, scope.c.id == c.account)
        .group_by(c.account, cutoff)
        .subquery()
    )
    g = grouped.c
    return select(
        g.account,
        g.day,
        g.first_day,
        func.sum(g.delta).over(partition_by=g.account, order_by=g.day).label("movement"),
    ).order_by(g.day, g.account)


def top_expenses(owner, window):
    return (
        flows(
            owner,
            window,
            Transaction.id,
            Transaction.title,
            Transaction.transaction_date,
            Transaction.transaction_type,
            Transaction.amount,
            Transaction.description,
            Account.name.label("account_name"),
            Category.name.label("category_name"),
        )
        .join(Category, Category.id == Transaction.category_id)
        .where(
            ranges(window)[0],
            Transaction.transaction_type == "EXPENSE",
            or_(Category.user_id == owner, Category.user_id.is_(None)),
        )
        .order_by(Transaction.amount.desc(), Transaction.transaction_date.desc(), Transaction.id)
        .limit(5)
    )


def recent(owner, currency):
    c = activity(owner, True).c
    return (
        select(
            c.id,
            c.title,
            c.transaction_date,
            c.transaction_type,
            c.amount,
            c.account_name,
            c.category_name,
            c.description,
        )
        .where(c.currency == currency, c.is_void.is_(False))
        .order_by(c.transaction_date.desc(), c.created_at.desc(), c.id)
        .limit(5)
    )


def monthly(owner, window, boundary):
    """One row per occupied calendar month, including the all-time carry-in."""
    day = Transaction.transaction_date
    month = case(
        (day.between(boundary, window.today), cast(func.date_trunc("month", day), Date)),
    )
    return flows(
        owner,
        window,
        month.label("month"),
        flow_sum("INCOME").label("income"),
        flow_sum("EXPENSE").label("expenses"),
    ).group_by(month)
