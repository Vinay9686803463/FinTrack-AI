"""Owner-scoped lookups and query builders for the financial workspace."""

from uuid import UUID

from sqlalchemy import Select, Uuid, case, cast, func, literal, null, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import Account, BillReminder, Category, Receipt, Transaction, Transfer, UserSettings
from app.repositories.ownership import owned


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


def activity(user_id: UUID, include_transfers: bool):
    """Use the same owner scope for both sides of the paginated ledger."""
    count = (
        select(func.count(Receipt.id))
        .where(Receipt.user_id == user_id, Receipt.transaction_id == Transaction.id)
        .correlate(Transaction)
        .scalar_subquery()
    )
    entries = transaction_query(user_id).with_only_columns(
        Transaction.id,
        Transaction.account_id,
        Account.name.label("account_name"),
        Account.currency,
        Transaction.category_id,
        Category.name.label("category_name"),
        Transaction.transaction_type,
        Transaction.title,
        Transaction.amount,
        Transaction.transaction_date,
        Transaction.payment_method,
        Transaction.description,
        Transaction.merchant_name,
        Transaction.reference_number,
        Transaction.is_void,
        Transaction.voided_at,
        count.label("receipt_count"),
        Transaction.created_at,
        # Without a UNION, PostgreSQL resolves an untyped NULL column to
        # text, which cannot be compared with the account UUID filter.
        cast(null(), Uuid).label("destination_account_id"),
        null().label("destination_account_name"),
        Transaction.source,
    )
    if not include_transfers:
        return entries.subquery()
    destination = aliased(Account)
    transfers = (
        select(
            Transfer.id,
            Transfer.source_account_id,
            Account.name,
            Account.currency,
            null(),
            null(),
            literal("TRANSFER"),
            Account.name + " → " + destination.name,
            Transfer.amount,
            Transfer.transfer_date,
            null(),
            Transfer.description,
            null(),
            Transfer.reference_number,
            literal(False),
            null(),
            literal(0),
            Transfer.created_at,
            Transfer.destination_account_id,
            destination.name,
            case(
                (
                    select(BillReminder.id)
                    .where(
                        BillReminder.user_id == user_id,
                        BillReminder.payment_transfer_id == Transfer.id,
                    )
                    .exists(),
                    "BILL",
                ),
                else_="MANUAL",
            ),
        )
        .select_from(Transfer)
        .join(Account, Transfer.source_account_id == Account.id)
        .join(destination, Transfer.destination_account_id == destination.id)
        .where(
            Transfer.user_id == user_id, Account.user_id == user_id, destination.user_id == user_id
        )
    )
    return entries.union_all(transfers).subquery()


def transfer_for(session: Session, user_id: UUID, transfer_id: UUID) -> Transfer:
    return record(session, Transfer, user_id, transfer_id)
