"""Owner-scoped lookups and query builders for the financial workspace."""

from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.models import Account, Category, Receipt, Transaction, Transfer, UserSettings
from app.repositories.ownership import ResourceNotFound, owned


class FinanceError(ValueError):
    """A rejected financial operation with a client-safe message."""

    status = 400
    code = "finance_error"


class NotFound(FinanceError):
    status = 404
    code = "not_found"


class Conflict(FinanceError):
    status = 409
    code = "conflict"


class Forbidden(FinanceError):
    status = 403
    code = "forbidden"


def record(session: Session, model, user_id: UUID, resource_id: UUID, *, lock: bool = False):
    query = owned(model, user_id).where(model.id == resource_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    result = session.scalar(query)
    if result is None:
        raise NotFound("Resource not found")
    return result


def category(
    session: Session,
    user_id: UUID,
    category_id: UUID,
    *,
    kind: str | None = None,
    lock: bool = False,
) -> Category:
    """A user may use their private categories and the 30 global defaults."""
    query = select(Category).where(
        Category.id == category_id,
        or_(Category.user_id.is_(None), Category.user_id == user_id),
    )
    if kind is not None:
        query = query.where(Category.category_type == kind)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    result = session.scalar(query)
    if result is None:
        raise NotFound("Category not found")
    return result


def private_category(session: Session, user_id: UUID, category_id: UUID, *, lock: bool = False):
    """Only the owner may modify a custom category; defaults are protected."""
    found = category(session, user_id, category_id, lock=lock)
    if found.user_id != user_id:
        raise Forbidden("Default categories cannot be changed")
    return found


def settings(session: Session, user_id: UUID) -> UserSettings:
    found = session.scalar(select(UserSettings).where(UserSettings.user_id == user_id))
    if found is None:
        found = UserSettings(user_id=user_id)
        session.add(found)
        session.flush()
    return found


def usage_counts(session: Session, user_id: UUID, ids: list[UUID]) -> dict[UUID, int]:
    if not ids:
        return {}
    rows = session.execute(
        select(Transaction.category_id, func.count())
        .where(
            Transaction.user_id == user_id,
            Transaction.category_id.in_(ids),
            Transaction.is_void.is_(False),
        )
        .group_by(Transaction.category_id)
    )
    return {row[0]: row[1] for row in rows}


def transaction_query(user_id: UUID) -> Select:
    return (
        select(Transaction, Account.name, Category.name)
        .join(Account, Transaction.account_id == Account.id)
        .join(Category, Transaction.category_id == Category.id)
        .where(Transaction.user_id == user_id, Account.user_id == user_id)
    )


def receipt_for(
    session: Session, user_id: UUID, transaction_id: UUID, receipt_id: UUID
) -> Receipt:
    result = session.scalar(
        owned(Receipt, user_id).where(
            Receipt.id == receipt_id, Receipt.transaction_id == transaction_id
        )
    )
    if result is None:
        raise NotFound("Receipt not found")
    return result


def transfer_for(session: Session, user_id: UUID, transfer_id: UUID) -> Transfer:
    return record(session, Transfer, user_id, transfer_id)
