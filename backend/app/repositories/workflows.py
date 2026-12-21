"""Bounded lists and shared account checks for money that has not posted yet."""

from sqlalchemy import func, select

from app.models import Account
from app.repositories import finance_repository as repo


def active_account(db, uid, key, currency):
    account = repo.record(db, Account, uid, key)
    if not account.is_active or account.currency != currency:
        raise repo.FinanceError("Select an active account in the same currency.")
    return account


def validate_links(db, uid, data, kind="EXPENSE"):
    active_account(db, uid, data.account_id, data.currency)
    category = repo.category(db, uid, data.category_id, kind=kind)
    if not category.is_active:
        raise repo.FinanceError("Select an active category.")


def paginate(db, query, page, size):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items = db.scalars(query.offset((page - 1) * size).limit(size)).all()
    return dict(
        total=total, items=items, page=page, page_size=size, pages=(total + size - 1) // size
    )


def listing(query, model, filters, title, day, status):
    for key in ("id", "account_id", "category_id", "currency"):
        if value := getattr(filters, key):
            query = query.where(getattr(model, key) == value)
    if filters.search:
        query = query.where(title.icontains(filters.search, autoescape=True))
    if filters.status:
        query = query.where(status == filters.status)
    if filters.date_from:
        query = query.where(day >= filters.date_from)
    if filters.date_to:
        query = query.where(day <= filters.date_to)
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise repo.FinanceError("Check the date range.")
    col = {"title": title, "date": day, "amount": model.amount}[filters.sort]
    order = col.desc() if filters.order == "desc" else col.asc()
    return query.order_by(order.nulls_last(), model.id)
