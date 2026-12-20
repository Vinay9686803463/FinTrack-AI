"""Business rules for accounts, ledger entries, categories and summaries.

All money is Decimal from validated strings. Balances are always derived from
the authoritative ledger; nothing is persisted as a cached total.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import money
from app.models import Account, AuditLog, Category, Receipt, Transaction, Transfer, User
from app.repositories import finance_repository as repo
from app.repositories.ownership import ResourceNotFound, owned
from app.services import financial_calculations as calc
from app.services.receipt_storage import (
    InvalidReceipt,
    ReceiptStorage,
    safe_filename,
    storage_key,
    validate_receipt,
)

ZERO = Decimal("0.00")


def _audit(
    session: Session,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: UUID,
    *,
    outcome: str = "SUCCESS",
) -> None:
    session.add(
        AuditLog(
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata_json={"outcome": outcome},
        )
    )


# --------------------------------------------------------------------------- accounts


def account_payload(account: Account, balance: Decimal) -> dict:
    available = balance + (account.credit_limit or ZERO)
    return {
        "id": account.id,
        "name": account.name,
        "account_type": account.account_type,
        "opening_balance": account.opening_balance,
        "current_balance": balance,
        "available_balance": available,
        "currency": account.currency,
        "institution_name": account.institution_name,
        "description": account.description,
        "credit_limit": account.credit_limit,
        "color": account.color,
        "icon": account.icon,
        "is_active": account.is_active,
        "created_at": account.created_at,
    }


def available_funds(
    session: Session, user_id: UUID, account: Account, *, exclude: UUID | None = None
) -> Decimal:
    """Spendable amount, including a credit limit and excluding an old value on edits."""
    balance = calc.current_account_balance(session, user_id, account.id)
    if exclude is not None:
        previous = session.get(Transaction, exclude)
        if previous is not None and previous.account_id == account.id and not previous.is_void:
            balance += (
                previous.amount if previous.transaction_type == "INCOME" else -previous.amount
            )
    return balance + (account.credit_limit or ZERO)


def list_accounts(session: Session, user_id: UUID) -> list[dict]:
    accounts = session.scalars(
        owned(Account, user_id).order_by(Account.is_active.desc(), Account.name, Account.id)
    ).all()
    return [
        account_payload(account, calc.current_account_balance(session, user_id, account.id))
        for account in accounts
    ]


def create_account(session: Session, actor: User, data) -> Account:
    account = Account(
        user_id=actor.id,
        name=data.name,
        account_type=data.account_type,
        opening_balance=money(data.opening_balance),
        currency=data.currency,
        institution_name=data.institution_name,
        description=data.description,
        credit_limit=money(data.credit_limit) if data.credit_limit is not None else None,
        color=data.color,
        icon=data.icon,
        is_active=True,
    )
    session.add(account)
    session.flush()
    _audit(session, actor, "CREATE", "ACCOUNT", account.id)
    return account


def update_account(session: Session, actor: User, account_id: UUID, data) -> Account:
    account = repo.record(session, Account, actor.id, account_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    if "currency" in changes and changes["currency"] != account.currency:
        raise repo.FinanceError("Account currency cannot be changed")
    for field in ("name", "account_type", "institution_name", "description", "color", "icon"):
        if field in changes:
            setattr(account, field, changes[field])
    if "opening_balance" in changes:
        account.opening_balance = money(changes["opening_balance"])
    if "credit_limit" in changes:
        account.credit_limit = money(changes["credit_limit"]) if changes["credit_limit"] else None
    session.flush()
    _audit(session, actor, "UPDATE", "ACCOUNT", account.id)
    return account


def set_account_status(session: Session, actor: User, account_id: UUID, *, active: bool) -> Account:
    account = repo.record(session, Account, actor.id, account_id, lock=True)
    account.is_active = active
    session.flush()
    _audit(session, actor, "UPDATE" if active else "ARCHIVE", "ACCOUNT", account.id)
    return account


# --------------------------------------------------------------------------- categories


def category_payload(category: Category, usage: int) -> dict:
    return {
        "id": category.id,
        "name": category.name,
        "category_type": category.category_type,
        "icon": category.icon,
        "color": category.color,
        "is_default": category.is_default,
        "is_active": category.is_active,
        "usage_count": usage,
    }


def list_categories(
    session: Session, user_id: UUID, *, kind: str | None = None, include_archived: bool = False
) -> list[dict]:
    query = select(Category).where(or_(Category.user_id.is_(None), Category.user_id == user_id))
    if kind is not None:
        query = query.where(Category.category_type == kind)
    if not include_archived:
        query = query.where(Category.is_active.is_(True))
    categories = session.scalars(
        query.order_by(Category.category_type, Category.name, Category.id)
    ).all()
    counts = repo.usage_counts(session, user_id, [item.id for item in categories])
    return [category_payload(item, counts.get(item.id, 0)) for item in categories]


def create_category(session: Session, actor: User, data) -> Category:
    category = Category(
        user_id=actor.id,
        name=data.name,
        category_type=data.category_type,
        icon=data.icon,
        color=data.color,
        is_default=False,
        is_active=True,
    )
    session.add(category)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise repo.Conflict("A category with that name already exists in this scope") from exc
    _audit(session, actor, "CREATE", "CATEGORY", category.id)
    return category


def update_category(session: Session, actor: User, category_id: UUID, data) -> Category:
    category = repo.private_category(session, actor.id, category_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "icon", "color"):
        if field in changes:
            setattr(category, field, changes[field])
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise repo.Conflict("A category with that name already exists in this scope") from exc
    _audit(session, actor, "UPDATE", "CATEGORY", category.id)
    return category


def set_category_status(
    session: Session, actor: User, category_id: UUID, *, active: bool
) -> Category:
    category = repo.private_category(session, actor.id, category_id, lock=True)
    category.is_active = active
    session.flush()
    _audit(session, actor, "UPDATE" if active else "ARCHIVE", "CATEGORY", category.id)
    return category


# --------------------------------------------------------------------------- transactions


def transaction_payload(transaction: Transaction, account_name: str, category_name: str) -> dict:
    return {
        "id": transaction.id,
        "account_id": transaction.account_id,
        "account_name": account_name,
        "category_id": transaction.category_id,
        "category_name": category_name,
        "transaction_type": transaction.transaction_type,
        "title": transaction.title,
        "amount": transaction.amount,
        "transaction_date": transaction.transaction_date,
        "payment_method": transaction.payment_method,
        "description": transaction.description,
        "merchant_name": transaction.merchant_name,
        "reference_number": transaction.reference_number,
        "is_void": transaction.is_void,
        "receipt_count": len(getattr(transaction, "receipts", []) or []),
        "created_at": transaction.created_at,
    }


def create_transaction(session: Session, actor: User, data) -> Transaction:
    account = repo.record(session, Account, actor.id, data.account_id, lock=True)
    if not account.is_active:
        raise repo.FinanceError("Cannot record an entry on an archived account")
    category = repo.category(
        session, actor.id, data.category_id, kind=data.transaction_type, lock=True
    )
    if not category.is_active:
        raise repo.FinanceError("Cannot use an archived category")
    amount = money(data.amount)
    if data.transaction_type == "EXPENSE" and available_funds(session, actor.id, account) < amount:
        raise repo.FinanceError("Insufficient available funds")

    values = dict(
        user_id=actor.id,
        account_id=data.account_id,
        category_id=data.category_id,
        transaction_type=data.transaction_type,
        title=data.title,
        amount=amount,
        transaction_date=data.transaction_date,
        payment_method=data.payment_method,
        description=data.description,
        merchant_name=data.merchant_name,
        reference_number=data.reference_number,
        idempotency_key=data.idempotency_key or f"auto-{uuid4().hex}",
        is_void=False,
    )
    result = session.scalar(
        insert(Transaction)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["user_id", "idempotency_key"])
        .returning(Transaction)
    )
    if result is None:
        existing = session.scalar(
            owned(Transaction, actor.id).where(
                Transaction.idempotency_key == values["idempotency_key"]
            )
        )
        if existing is None:
            raise repo.Conflict("Request key is already in use")
        return existing
    _audit(session, actor, "CREATE", "TRANSACTION", result.id)
    return result


def update_transaction(session: Session, actor: User, transaction_id: UUID, data) -> Transaction:
    entry = repo.record(session, Transaction, actor.id, transaction_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    account_id = changes.get("account_id", entry.account_id)
    category_id = changes.get("category_id", entry.category_id)
    kind = changes.get("transaction_type", entry.transaction_type)
    account = repo.record(session, Account, actor.id, account_id, lock=True)
    if not account.is_active and account_id != entry.account_id:
        raise repo.FinanceError("Cannot move an entry to an archived account")
    category = repo.category(session, actor.id, category_id, kind=kind, lock=True)
    if not category.is_active and category_id != entry.category_id:
        raise repo.FinanceError("Cannot use an archived category")
    amount = money(changes["amount"]) if "amount" in changes else entry.amount
    if kind == "EXPENSE":
        if available_funds(session, actor.id, account, exclude=entry.id) < amount:
            raise repo.FinanceError("Insufficient available funds")
    for field, value in changes.items():
        if field == "amount":
            value = money(value)
        setattr(entry, field, value)
    session.flush()
    _audit(session, actor, "UPDATE", "TRANSACTION", entry.id)
    return entry


def set_transaction_void(
    session: Session, actor: User, transaction_id: UUID, *, void: bool
) -> Transaction:
    entry = repo.record(session, Transaction, actor.id, transaction_id, lock=True)
    if void and not entry.is_void:
        if entry.transaction_type == "INCOME":
            account = repo.record(session, Account, actor.id, entry.account_id, lock=True)
            if calc.current_account_balance(session, actor.id, account.id) < entry.amount:
                raise repo.FinanceError("Voiding this income would overdraw the account")
    entry.is_void = void
    entry.voided_at = datetime.now(UTC) if void else None
    session.flush()
    _audit(session, actor, "UPDATE", "TRANSACTION", entry.id)
    return entry


SORT_FIELDS = {
    "date": Transaction.transaction_date,
    "amount": Transaction.amount,
    "title": Transaction.title,
    "created": Transaction.created_at,
}


def list_transactions(
    session: Session,
    user_id: UUID,
    *,
    search: str | None = None,
    kind: str | None = None,
    category_id: UUID | None = None,
    account_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    include_void: bool = False,
    sort: str = "date",
    order: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> dict:
    query = repo.transaction_query(user_id)
    if not include_void:
        query = query.where(Transaction.is_void.is_(False))
    if search:
        query = query.where(
            or_(
                Transaction.title.ilike(f"%{search}%"),
                Transaction.description.ilike(f"%{search}%"),
                Transaction.merchant_name.ilike(f"%{search}%"),
            )
        )
    if kind:
        query = query.where(Transaction.transaction_type == kind)
    if category_id:
        query = query.where(Transaction.category_id == category_id)
    if account_id:
        query = query.where(Transaction.account_id == account_id)
    if date_from:
        query = query.where(Transaction.transaction_date >= date_from)
    if date_to:
        query = query.where(Transaction.transaction_date <= date_to)
    if min_amount is not None:
        query = query.where(Transaction.amount >= min_amount)
    if max_amount is not None:
        query = query.where(Transaction.amount <= max_amount)

    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    column = SORT_FIELDS.get(sort, Transaction.transaction_date)
    direction = column.asc() if order == "asc" else column.desc()
    rows = session.execute(
        query.order_by(direction, Transaction.created_at.desc(), Transaction.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [transaction_payload(row[0], row[1], row[2]) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


# --------------------------------------------------------------------------- transfers


def create_transfer(session: Session, actor: User, data) -> Transfer:
    source = repo.record(session, Account, actor.id, data.source_account_id, lock=True)
    amount = money(data.amount)
    if calc.current_account_balance(session, actor.id, source.id) < amount:
        raise repo.FinanceError("Insufficient funds in the source account")
    try:
        transfer = transfer_service_transfer(
            session,
            user_id=actor.id,
            source_account_id=data.source_account_id,
            destination_account_id=data.destination_account_id,
            amount=amount,
            transfer_date=data.transfer_date,
            idempotency_key=data.idempotency_key,
            description=data.description,
            reference_number=data.reference_number,
        )
    except ResourceNotFound as exc:
        raise repo.NotFound(str(exc)) from exc
    except ValueError as exc:
        raise repo.FinanceError(str(exc)) from exc
    _audit(session, actor, "CREATE", "TRANSFER", transfer.id)
    return transfer


def transfer_service_transfer(session: Session, **kwargs) -> Transfer:
    from app.services.transfer_service import transfer_funds

    return transfer_funds(session, **kwargs)


def reverse_transfer(session: Session, actor: User, transfer_id: UUID) -> Transfer:
    from types import SimpleNamespace

    original = repo.transfer_for(session, actor.id, transfer_id)
    data = SimpleNamespace(
        source_account_id=original.destination_account_id,
        destination_account_id=original.source_account_id,
        amount=original.amount,
        transfer_date=date.today(),
        description=f"Reversal of {original.id}",
        reference_number=original.reference_number,
        idempotency_key=f"reverse:{original.id}",
    )
    return create_transfer(session, actor, data)


def list_transfers(session: Session, user_id: UUID, *, page: int = 1, page_size: int = 20) -> dict:
    query = owned(Transfer, user_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(Transfer.transfer_date.desc(), Transfer.created_at.desc(), Transfer.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    names = {account.id: account.name for account in session.scalars(owned(Account, user_id)).all()}
    return {
        "items": [
            {
                "id": item.id,
                "source_account_id": item.source_account_id,
                "source_account_name": names.get(item.source_account_id, ""),
                "destination_account_id": item.destination_account_id,
                "destination_account_name": names.get(item.destination_account_id, ""),
                "amount": item.amount,
                "transfer_date": item.transfer_date,
                "description": item.description,
                "reference_number": item.reference_number,
                "idempotency_key": item.idempotency_key,
                "created_at": item.created_at,
            }
            for item in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


# --------------------------------------------------------------------------- receipts


def attach_receipt(
    session: Session,
    actor: User,
    transaction_id: UUID,
    *,
    content_type: str | None,
    filename: str,
    data: bytes,
    storage: ReceiptStorage,
) -> Receipt:
    repo.record(session, Transaction, actor.id, transaction_id)
    try:
        extension = validate_receipt(content_type, data)
    except InvalidReceipt as exc:
        raise repo.FinanceError(str(exc)) from exc
    key = storage_key(actor.id, transaction_id, extension)
    receipt = Receipt(
        user_id=actor.id,
        transaction_id=transaction_id,
        storage_key=key,
        original_filename=safe_filename(filename),
        content_type=content_type.split(";", 1)[0].strip().lower(),
        size_bytes=len(data),
        processing_status="COMPLETED",
    )
    session.add(receipt)
    session.flush()
    try:
        storage.save(key, data)
    except Exception as exc:
        session.rollback()
        raise repo.FinanceError("Receipt could not be stored") from exc
    _audit(session, actor, "CREATE", "RECEIPT", receipt.id)
    return receipt


def receipt_payload(receipt: Receipt) -> dict:
    return {
        "id": receipt.id,
        "transaction_id": receipt.transaction_id,
        "original_filename": receipt.original_filename,
        "content_type": receipt.content_type,
        "size_bytes": receipt.size_bytes,
        "processing_status": receipt.processing_status,
        "created_at": receipt.created_at,
    }


def list_receipts(session: Session, user_id: UUID, transaction_id: UUID) -> list[dict]:
    repo.record(session, Transaction, user_id, transaction_id)
    rows = session.scalars(
        owned(Receipt, user_id)
        .where(Receipt.transaction_id == transaction_id)
        .order_by(Receipt.created_at, Receipt.id)
    ).all()
    return [receipt_payload(row) for row in rows]


def read_receipt(
    session: Session, user_id: UUID, transaction_id: UUID, receipt_id: UUID, storage: ReceiptStorage
) -> tuple[Receipt, bytes]:
    receipt = repo.receipt_for(session, user_id, transaction_id, receipt_id)
    try:
        return receipt, storage.read(receipt.storage_key)
    except (OSError, InvalidReceipt) as exc:
        raise repo.FinanceError("Receipt is unavailable") from exc


def remove_receipt(
    session: Session,
    actor: User,
    transaction_id: UUID,
    receipt_id: UUID,
    storage: ReceiptStorage,
) -> None:
    receipt = repo.receipt_for(session, actor.id, transaction_id, receipt_id)
    session.delete(receipt)
    session.flush()
    try:
        storage.delete(receipt.storage_key)
    except (OSError, InvalidReceipt):
        pass
    _audit(session, actor, "DELETE", "RECEIPT", receipt.id)


# --------------------------------------------------------------------------- summaries


def settings_payload(settings) -> dict:
    return {
        "currency": settings.currency,
        "language": settings.language,
        "timezone": settings.timezone,
        "theme": settings.theme,
    }


def summary(session: Session, user_id: UUID, currency: str) -> dict:
    income = calc.total_income(session, user_id, currency=currency)
    expenses = calc.total_expenses(session, user_id, currency=currency)
    assets, liabilities = calc.assets_and_liabilities(session, user_id, currency=currency)
    accounts = session.scalars(owned(Account, user_id)).all()
    return {
        "currency": currency,
        "total_income": income,
        "total_expenses": expenses,
        "net_savings": calc.net_savings(income, expenses),
        "savings_percentage": calc.savings_percentage(income, expenses),
        "total_assets": assets,
        "total_liabilities": liabilities,
        "net_worth": assets - liabilities,
        "account_count": len(accounts),
        "active_account_count": sum(1 for item in accounts if item.is_active),
        "transaction_count": session.scalar(
            select(func.count()).select_from(
                owned(Transaction, user_id).where(Transaction.is_void.is_(False)).subquery()
            )
        )
        or 0,
    }


def monthly_summaries(session: Session, user_id: UUID, currency: str, months: int) -> list[dict]:
    today = date.today()
    result = []
    offset = today.month - 1 - (months - 1)
    year = today.year + offset // 12
    month = offset % 12 + 1
    for _ in range(months):
        income = calc.monthly_income(session, user_id, year, month, currency=currency)
        expenses = calc.monthly_spending(session, user_id, year, month, currency=currency)
        result.append(
            {
                "month": f"{year:04d}-{month:02d}",
                "income": income,
                "expenses": expenses,
                "net_savings": calc.net_savings(income, expenses),
                "savings_percentage": calc.savings_percentage(income, expenses),
            }
        )
        month += 1
        if month == 13:
            month, year = 1, year + 1
    return result


def breakdowns(session: Session, user_id: UUID, currency: str, kind: str) -> list[dict]:
    return [
        {"id": item[0], "name": item[1], "amount": item[2]}
        for item in calc.category_breakdown(session, user_id, currency=currency, kind=kind)
    ]


def _receipt_owned(session: Session, user_id: UUID, receipt_id: UUID) -> Receipt:
    receipt = session.scalar(owned(Receipt, user_id).where(Receipt.id == receipt_id))
    if receipt is None:
        raise repo.NotFound("Receipt not found")
    return receipt


def read_receipt_any(
    session: Session, user_id: UUID, receipt_id: UUID, storage: ReceiptStorage
) -> tuple[Receipt, bytes]:
    receipt = _receipt_owned(session, user_id, receipt_id)
    try:
        return receipt, storage.read(receipt.storage_key)
    except (OSError, InvalidReceipt) as exc:
        raise repo.FinanceError("Receipt is unavailable") from exc


def remove_receipt_any(
    session: Session, actor: User, receipt_id: UUID, storage: ReceiptStorage
) -> None:
    receipt = _receipt_owned(session, actor.id, receipt_id)
    session.delete(receipt)
    session.flush()
    try:
        storage.delete(receipt.storage_key)
    except (OSError, InvalidReceipt):
        pass
    _audit(session, actor, "DELETE", "RECEIPT", receipt.id)
