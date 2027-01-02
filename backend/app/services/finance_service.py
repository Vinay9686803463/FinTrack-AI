"""Business rules for accounts, ledger entries, categories and summaries.

All money is Decimal from validated strings. Balances are always derived from
the authoritative ledger; nothing is persisted as a cached total.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.db.base import money
from app.models import (
    Account,
    AuditLog,
    BillReminder,
    Category,
    Receipt,
    Transaction,
    TransactionTag,
    TransactionTagLink,
    Transfer,
    User,
)
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.schemas.finance import TransferCreate
from app.services import financial_calculations as calc
from app.services.receipt_storage import (
    InvalidReceipt,
    ReceiptStorage,
    safe_filename,
    storage_key,
    validate_receipt,
)
from app.services.transfer_service import transfer_funds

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
    available = calc.available_balance(balance, account)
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


def _check_account(kind, opening, limit, balance):
    if kind != "CREDIT_CARD" and (limit is not None or opening < 0):
        raise repo.FinanceError("Only credit cards support debt or a credit limit")
    if min(opening, balance) < -(limit or ZERO):
        raise repo.FinanceError("The resulting balance exceeds available funds")


def list_accounts(session: Session, user_id: UUID) -> list[dict]:
    return [
        account_payload(account, balance)
        for balance, account in calc.accounts_with_balances(session, user_id)
    ]


def create_account(session: Session, actor: User, data) -> Account:
    _check_account(data.account_type, data.opening_balance, data.credit_limit, data.opening_balance)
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
    opening = changes.get("opening_balance", account.opening_balance)
    current = calc.current_account_balance(session, actor.id, account.id)
    _check_account(
        changes.get("account_type", account.account_type),
        opening,
        changes.get("credit_limit", account.credit_limit),
        current - account.opening_balance + opening,
    )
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
        "currency": transaction.account.currency,
        "category_id": transaction.category_id,
        "category_name": category_name,
        "transaction_type": transaction.transaction_type,
        "title": transaction.title,
        "source": transaction.source,
        "amount": transaction.amount,
        "transaction_date": transaction.transaction_date,
        "payment_method": transaction.payment_method,
        "description": transaction.description,
        "merchant_name": transaction.merchant_name,
        "reference_number": transaction.reference_number,
        "is_void": transaction.is_void,
        "voided_at": transaction.voided_at,
        "receipt_count": len(transaction.receipts),
        "created_at": transaction.created_at,
    }


def _validate_entry(account, category, data, available):
    if not account or not account.is_active:
        raise repo.FinanceError("Cannot record an entry on an archived account")
    if not category or category.category_type != data.transaction_type:
        raise repo.NotFound("Category not found")
    if not category.is_active:
        raise repo.FinanceError("Cannot use an archived category")
    amount = money(data.amount)
    if data.transaction_type == "EXPENSE":
        if available < amount:
            raise repo.FinanceError("Insufficient available funds")
        return -amount
    return amount


def import_transactions(session, actor, rows):
    """Use a locked starting balance per account, then apply deltas in file order."""
    if not rows:
        return {}
    account_ids = {d.account_id for _, d in rows}
    category_ids = {d.category_id for _, d in rows}
    accounts = {
        a.id: a
        for a in session.scalars(
            owned(Account, actor.id)
            .where(Account.id.in_(account_ids))
            .order_by(Account.id)
            .with_for_update()
        )
    }
    categories = {
        c.id: c
        for c in session.scalars(
            select(Category)
            .where(
                Category.id.in_(category_ids),
                or_(Category.user_id == actor.id, Category.user_id.is_(None)),
            )
            .order_by(Category.id)
            .with_for_update(read=True)
        )
    }
    funds = {
        a.id: calc.available_balance(value, a)
        for value, a in calc.accounts_with_balances(session, actor.id)
        if a.id in accounts
    }
    posted = {}
    entries = []
    audit = []
    for row, draft in rows:
        n = row["number"]
        account = accounts.get(draft.account_id)
        if not account or account.currency != row["currency"]:
            raise repo.FinanceError(f"Row {n}: account changed. Preview again.")
        try:
            delta = _validate_entry(
                account, categories.get(draft.category_id), draft, funds[account.id]
            )
        except repo.FinanceError as exc:
            raise repo.FinanceError(f"Row {n}: {exc}. No rows imported.") from exc
        funds[account.id] += delta
        posted[n] = uuid4()
        entries.append(
            dict(
                id=posted[n],
                user_id=actor.id,
                source="IMPORT",
                **(draft.model_dump() | {"idempotency_key": f"auto-{uuid4().hex}"}),
            )
        )
        audit.append(
            dict(
                actor_user_id=actor.id,
                action="CREATE",
                entity_type="TRANSACTION",
                entity_id=posted[n],
                metadata_json={"outcome": "SUCCESS"},
            )
        )
    # IDs are known. Avoid a RETURNING round trip for each object's server defaults.
    session.execute(Transaction.__table__.insert(), entries)
    session.execute(AuditLog.__table__.insert(), audit)
    return posted


def create_transaction(session: Session, actor: User, data) -> Transaction:
    account = repo.record(session, Account, actor.id, data.account_id, lock=True)
    values = data.model_dump()
    if data.idempotency_key:
        prior = session.scalar(
            owned(Transaction, actor.id).where(Transaction.idempotency_key == data.idempotency_key)
        )
        if prior is not None:
            if any(getattr(prior, k) != v for k, v in values.items()):
                raise repo.Conflict("Request key was already used for a different transaction")
            return prior
    else:
        values["idempotency_key"] = f"auto-{uuid4().hex}"
    category = repo.category(
        session, actor.id, data.category_id, kind=data.transaction_type, lock=True
    )
    available = (
        calc.available_funds(session, account) if data.transaction_type == "EXPENSE" else ZERO
    )
    _validate_entry(account, category, data, available)
    # Authenticated writes already hold the user lock, including across different accounts.
    result = Transaction(user_id=actor.id, **values)
    session.add(result)
    session.flush()
    _audit(session, actor, "CREATE", "TRANSACTION", result.id)
    return result


def audit_transaction_update(session, actor, key):
    _audit(session, actor, "UPDATE", "TRANSACTION", key)


def update_transaction(session: Session, actor: User, transaction_id: UUID, data) -> Transaction:
    entry = repo.record(session, Transaction, actor.id, transaction_id, lock=True)
    if entry.is_void:
        raise repo.Conflict("Voided transactions cannot be edited")
    changes = data.model_dump(exclude_unset=True)
    if entry.source == "BILL" and any(
        k in changes and changes[k] != getattr(entry, k)
        for k in ("amount", "transaction_type", "account_id", "transaction_date")
    ):
        raise repo.Conflict("A paid bill's payment details are fixed.")
    account_id = changes.get("account_id", entry.account_id)
    category_id = changes.get("category_id", entry.category_id)
    kind = changes.get("transaction_type", entry.transaction_type)
    accounts = {
        key: repo.record(session, Account, actor.id, key, lock=True)
        for key in sorted({entry.account_id, account_id})
    }
    if not all(a.is_active for a in accounts.values()):
        raise repo.FinanceError("Restore the archived account before editing")
    if accounts[account_id].currency != accounts[entry.account_id].currency:
        raise repo.FinanceError("Cannot move a transaction across currencies")
    category = repo.category(session, actor.id, category_id, kind=kind, lock=True)
    if not category.is_active and category_id != entry.category_id:
        raise repo.FinanceError("Cannot use an archived category")
    amount = money(changes["amount"]) if "amount" in changes else entry.amount
    # Undo the old signed entry before applying the replacement. An income
    # reduction or a move can overdraw the original account, too.
    deltas = dict.fromkeys(accounts, ZERO)
    deltas[entry.account_id] -= (
        entry.amount if entry.transaction_type == "INCOME" else -entry.amount
    )
    deltas[account_id] += amount if kind == "INCOME" else -amount
    for key, delta in deltas.items():
        if delta < 0 and calc.available_funds(session, accounts[key]) + delta < 0:
            raise repo.FinanceError("Insufficient available funds")
    for field, value in changes.items():
        if field == "amount":
            value = money(value)
        setattr(entry, field, value)
    session.flush()
    audit_transaction_update(session, actor, entry.id)
    return entry


def void_transaction(session: Session, actor: User, transaction_id: UUID) -> Transaction:
    entry = repo.record(session, Transaction, actor.id, transaction_id, lock=True)
    if entry.is_void:
        return entry
    if entry.source == "BILL":
        raise repo.Conflict("A paid bill cannot be voided as an ordinary transaction.")
    account = repo.record(session, Account, actor.id, entry.account_id, lock=True)
    if entry.transaction_type == "INCOME" and calc.available_funds(session, account) < entry.amount:
        raise repo.FinanceError("Voiding this income would overdraw the account")
    entry.is_void = True
    entry.voided_at = datetime.now(UTC)
    session.flush()
    _audit(session, actor, "UPDATE", "TRANSACTION", entry.id)
    return entry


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
    include_transfers: bool = False,
    tag_id: UUID | None = None,
    source: str | None = None,
    void_only: bool = False,
    selected: list[UUID] | None = None,
    currency: str | None = None,
    sort: str = "date",
    order: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> dict:
    if date_from and date_to and date_from > date_to:
        raise repo.FinanceError("From date must not exceed to date")
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise repo.FinanceError("Minimum amount must not exceed maximum amount")
    rows = repo.activity(user_id, kind == "TRANSFER" or (include_transfers and not kind))
    c = rows.c
    query = select(rows)
    if tag_id:
        repo.record(session, TransactionTag, user_id, tag_id)
        query = query.where(
            c.transaction_type != "TRANSFER",
            c.id.in_(
                select(TransactionTagLink.transaction_id).where(
                    TransactionTagLink.user_id == user_id, TransactionTagLink.tag_id == tag_id
                )
            ),
        )
    if source:
        query = query.where(c.source == source)
    if selected:
        query = query.where(c.transaction_type != "TRANSFER", c.id.in_(selected))
    if void_only:
        query = query.where(c.is_void)
    elif not include_void:
        query = query.where(c.is_void.is_(False))
    if currency:
        query = query.where(c.currency == currency)
    if search:
        query = query.where(
            or_(
                *(
                    field.icontains(search, autoescape=True)
                    for field in (
                        c.title,
                        c.description,
                        c.merchant_name,
                        c.reference_number,
                        c.category_name,
                        c.account_name,
                        c.destination_account_name,
                    )
                ),
            )
        )
    if kind:
        query = query.where(c.transaction_type == kind)
    if category_id:
        query = query.where(c.category_id == category_id)
    if account_id:
        query = query.where(or_(c.account_id == account_id, c.destination_account_id == account_id))
    if date_from:
        query = query.where(c.transaction_date >= date_from)
    if date_to:
        query = query.where(c.transaction_date <= date_to)
    if min_amount is not None:
        query = query.where(c.amount >= min_amount)
    if max_amount is not None:
        query = query.where(c.amount <= max_amount)

    filtered = query.subquery().c

    def flow_total(flow):
        return func.coalesce(
            func.sum(filtered.amount).filter(
                filtered.transaction_type == flow, filtered.is_void.is_(False)
            ),
            ZERO,
        )

    totals = (
        session.execute(
            select(
                filtered.currency,
                func.count().label("count"),
                flow_total("INCOME").label("income"),
                flow_total("EXPENSE").label("expenses"),
            )
            .group_by(filtered.currency)
            .order_by(filtered.currency)
        )
        .mappings()
        .all()
    )
    total = sum(item["count"] for item in totals)
    if selected and total != len(set(selected)):
        raise repo.NotFound("Selection unavailable.")
    column = {
        "date": c.transaction_date,
        "created": c.created_at,
        "amount": c.amount,
        "title": c.title,
    }[sort]
    direction = column.asc() if order == "asc" else column.desc()
    items = (
        session.execute(
            query.add_columns(func.to_char(c.transaction_date, "YYYY-MM").label("month"))
            .order_by(direction, c.created_at.desc(), c.id, c.transaction_type)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .mappings()
        .all()
    )
    return {
        "items": items,
        "totals": totals,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


# --------------------------------------------------------------------------- transfers


def create_transfer(
    session: Session, actor: User, data: TransferCreate, *, reversal=False, bill_payment=False
) -> Transfer:
    if (not reversal and data.idempotency_key.startswith("reverse:")) or (
        not bill_payment and data.idempotency_key.startswith("bill:")
    ):
        raise repo.FinanceError("Reserved request key")
    prior = session.scalar(
        owned(Transfer, actor.id).where(Transfer.idempotency_key == data.idempotency_key)
    )
    if prior:
        if not reversal and any(getattr(prior, k) != v for k, v in data.model_dump().items()):
            raise repo.Conflict("Request key was already used for a different transfer")
        return prior
    try:
        transfer = transfer_funds(session, user_id=actor.id, **data.model_dump())
    except ValueError as exc:
        raise repo.FinanceError(str(exc)) from exc
    _audit(session, actor, "CREATE", "TRANSFER", transfer.id)
    return transfer


def reverse_transfer(session: Session, actor: User, transfer_id: UUID) -> Transfer:
    original = repo.transfer_for(session, actor.id, transfer_id)
    if session.scalar(
        owned(BillReminder, actor.id).where(BillReminder.payment_transfer_id == transfer_id)
    ):
        raise repo.Conflict("Paid bill transfers cannot be reversed independently.")
    if original.idempotency_key.startswith("reverse:"):
        raise repo.Conflict("A reversal cannot be reversed")
    data = TransferCreate(
        source_account_id=original.destination_account_id,
        destination_account_id=original.source_account_id,
        amount=original.amount,
        transfer_date=local_date(repo.settings(session, actor.id).timezone),
        description=f"Reversal of {original.id}",
        reference_number=original.reference_number,
        idempotency_key=f"reverse:{original.id}",
    )
    return create_transfer(session, actor, data, reversal=True)


def transfer_payloads(session, user_id, transfers):
    if not transfers:
        return []
    account_ids = {
        account_id
        for item in transfers
        for account_id in (item.source_account_id, item.destination_account_id)
    }
    accounts = {
        a.id: a for a in session.scalars(owned(Account, user_id).where(Account.id.in_(account_ids)))
    }
    reversals = set(
        session.scalars(
            select(Transfer.idempotency_key).where(
                Transfer.user_id == user_id,
                Transfer.idempotency_key.in_([f"reverse:{item.id}" for item in transfers]),
            )
        )
    )
    return [
        {
            "id": item.id,
            "source_account_id": item.source_account_id,
            "source_account_name": accounts[item.source_account_id].name,
            "destination_account_id": item.destination_account_id,
            "destination_account_name": accounts[item.destination_account_id].name,
            "currency": accounts[item.source_account_id].currency,
            "amount": item.amount,
            "transfer_date": item.transfer_date,
            "description": item.description,
            "reference_number": item.reference_number,
            "idempotency_key": item.idempotency_key,
            "is_reversal": item.idempotency_key.startswith("reverse:"),
            "reversed": f"reverse:{item.id}" in reversals,
            "created_at": item.created_at,
        }
        for item in transfers
    ]


def list_transfers(session: Session, user_id: UUID, *, page: int = 1, page_size: int = 20) -> dict:
    query = owned(Transfer, user_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(Transfer.transfer_date.desc(), Transfer.created_at.desc(), Transfer.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": transfer_payloads(session, user_id, rows),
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
    entry = repo.record(session, Transaction, actor.id, transaction_id, lock=True)
    if entry.is_void:
        raise repo.Conflict("Cannot attach a receipt to a voided transaction")
    try:
        extension = validate_receipt(content_type, data)
        filename = safe_filename(filename, extension)
    except InvalidReceipt as exc:
        raise repo.FinanceError(str(exc)) from exc
    key = storage_key(actor.id, transaction_id, extension)
    receipt = Receipt(
        user_id=actor.id,
        transaction_id=transaction_id,
        storage_key=key,
        original_filename=filename,
        content_type=content_type.split(";", 1)[0].strip().lower(),
        size_bytes=len(data),
        processing_status="COMPLETED",
    )
    session.add(receipt)
    session.flush()
    _audit(session, actor, "CREATE", "RECEIPT", receipt.id)
    try:
        storage.save(key, data)
        session.commit()
    except Exception as exc:
        session.rollback()
        _cleanup(storage, key)
        raise repo.FinanceError("Receipt could not be stored") from exc
    return receipt


RECEIPT_PROCESSING_TIMEOUT = timedelta(minutes=5)


def receipt_status(receipt: Receipt) -> str:
    # A stopped extraction worker cannot clear PROCESSING. Allow a retry after
    # the provider's maximum two-minute timeout and an additional grace period.
    if receipt.processing_status != "PROCESSING":
        return receipt.processing_status
    cutoff = datetime.now(UTC) - RECEIPT_PROCESSING_TIMEOUT
    return "FAILED" if receipt.updated_at < cutoff else "PROCESSING"


def receipt_payload(receipt: Receipt) -> dict:
    return {
        "id": receipt.id,
        "transaction_id": receipt.transaction_id,
        "original_filename": receipt.original_filename,
        "content_type": receipt.content_type,
        "size_bytes": receipt.size_bytes,
        "processing_status": receipt_status(receipt),
        "merchant_name": receipt.merchant_name,
        "extracted_date": receipt.extracted_date,
        "extracted_amount": receipt.extracted_amount,
        "extracted_data": receipt.extracted_data,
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


def _cleanup(storage: ReceiptStorage, key: str) -> None:
    try:
        storage.delete(key)
    except (OSError, InvalidReceipt):
        logger.error("receipt.cleanup_failed")


def read_receipt(
    session: Session, user_id: UUID, receipt_id: UUID, storage: ReceiptStorage
) -> tuple[Receipt, bytes]:
    receipt = repo.record(session, Receipt, user_id, receipt_id)
    try:
        return receipt, storage.read(receipt.storage_key)
    except (OSError, InvalidReceipt) as exc:
        raise repo.NotFound("Receipt is unavailable") from exc


def remove_receipt(
    session: Session, actor: User, receipt_id: UUID, storage: ReceiptStorage
) -> None:
    receipt = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
    key = receipt.storage_key
    session.delete(receipt)
    _audit(session, actor, "DELETE", "RECEIPT", receipt.id)
    # A failed commit must leave the original object readable.
    session.commit()
    _cleanup(storage, key)


# --------------------------------------------------------------------------- summaries


def local_date(timezone: str, now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(timezone)).date()


def settings_payload(settings) -> dict:
    return {
        "currency": settings.currency,
        "language": settings.language,
        "timezone": settings.timezone,
        "theme": settings.theme,
        "today": local_date(settings.timezone),
    }


def summary(session: Session, user_id: UUID, currency: str) -> dict:
    flows = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (Transaction.transaction_type == "INCOME", Transaction.amount),
                        else_=calc.ZERO,
                    )
                ),
                calc.ZERO,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (Transaction.transaction_type == "EXPENSE", Transaction.amount),
                        else_=calc.ZERO,
                    )
                ),
                calc.ZERO,
            ),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type.in_(("INCOME", "EXPENSE")),
            Transaction.is_void.is_(False),
        )
    ).one()
    income, expenses = flows
    assets, liabilities = calc.assets_and_liabilities(session, user_id, currency=currency)
    accounts = session.scalars(owned(Account, user_id).where(Account.currency == currency)).all()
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
                owned(Transaction, user_id)
                .join(Account, Transaction.account_id == Account.id)
                .where(
                    Transaction.is_void.is_(False),
                    Account.currency == currency,
                    Account.user_id == user_id,
                )
                .subquery()
            )
        )
        or 0,
    }


def monthly_summaries(session: Session, user_id: UUID, currency: str, months: int) -> list[dict]:
    today = local_date(repo.settings(session, user_id).timezone)
    result = []
    offset = today.month - 1 - (months - 1)
    year = today.year + offset // 12
    month = offset % 12 + 1
    period = func.to_char(Transaction.transaction_date, "YYYY-MM")
    rows = session.execute(
        select(period, Transaction.transaction_type, func.sum(Transaction.amount))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= date(year, month, 1),
            Transaction.transaction_date
            < date(today.year + today.month // 12, today.month % 12 + 1, 1),
        )
        .group_by(period, Transaction.transaction_type)
    )
    sums = {(key, kind): amount for key, kind, amount in rows}
    for _ in range(months):
        key = f"{year:04d}-{month:02d}"
        income = sums.get((key, "INCOME"), ZERO)
        expenses = sums.get((key, "EXPENSE"), ZERO)
        result.append(
            {
                "month": key,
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


def breakdowns(
    session: Session, user_id: UUID, currency: str, kind: str, group_by: str
) -> list[dict]:
    return [
        {"id": item[0], "name": item[1], "amount": item[2]}
        for item in calc.category_breakdown(
            session, user_id, currency=currency, kind=kind, by_account=group_by == "account"
        )
    ]
