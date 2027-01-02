"""Receipt upload, extraction, review and transaction confirmation."""

from __future__ import annotations

import hashlib
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Account, Receipt, Transaction, User
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.schemas.finance import TransactionCreate
from app.schemas.receipts import ReceiptConfirmRequest, ReceiptReviewUpdate
from app.services import finance_service as finance
from app.services.ai_service import AIService, AIUnavailable
from app.services.receipt_extraction import (
    ReceiptExtractionProvider,
    ReceiptExtractionUnavailable,
)
from app.services.receipt_storage import (
    InvalidReceipt,
    ReceiptStorage,
    safe_filename,
    storage_key,
    validate_receipt,
)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _audit(session: Session, actor: User, action: str, entity_id: UUID) -> None:
    finance._audit(session, actor, action, "RECEIPT", entity_id)


def payload(receipt: Receipt) -> dict:
    return {
        **finance.receipt_payload(receipt),
        "file_hash": receipt.file_hash,
    }


def _cleanup(storage: ReceiptStorage, key: str) -> None:
    finance._cleanup(storage, key)


def _lock_hash(session: Session, user_id: UUID, digest: str) -> None:
    bind = session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    # transactional advisory lock prevents concurrent duplicate races for same owner+hash
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"{user_id}:{digest}", 0)))
    )


def upload_receipt(
    session: Session,
    actor: User,
    *,
    transaction_id: UUID | None,
    content_type: str | None,
    filename: str,
    data: bytes,
    storage: ReceiptStorage,
) -> tuple[Receipt, bool]:
    """Upload receipt. Returns (receipt, duplicate)."""
    if transaction_id is not None:
        entry = repo.record(session, Transaction, actor.id, transaction_id, lock=True)
        if entry.is_void:
            raise repo.Conflict("Cannot attach a receipt to a voided transaction")
    try:
        extension = validate_receipt(content_type, data)
        filename = safe_filename(filename, extension)
    except InvalidReceipt as exc:
        raise repo.FinanceError(str(exc)) from exc
    digest = _hash(data)
    _lock_hash(session, actor.id, digest)
    duplicate = session.scalar(
        select(Receipt.id).where(Receipt.user_id == actor.id, Receipt.file_hash == digest)
    )
    key = storage_key(actor.id, transaction_id or actor.id, extension)
    receipt = Receipt(
        user_id=actor.id,
        transaction_id=transaction_id,
        storage_key=key,
        original_filename=filename,
        content_type=(content_type or "").split(";", 1)[0].strip().lower(),
        size_bytes=len(data),
        file_hash=digest,
        processing_status="PENDING",
        extracted_data={"duplicate_of": str(duplicate)} if duplicate else None,
    )
    session.add(receipt)
    session.flush()
    _audit(session, actor, "CREATE", receipt.id)
    try:
        storage.save(key, data)
        session.commit()
    except Exception as exc:
        session.rollback()
        _cleanup(storage, key)
        raise repo.FinanceError("Receipt could not be stored") from exc
    session.refresh(receipt)
    return receipt, duplicate is not None


def get_receipt(session: Session, user_id: UUID, receipt_id: UUID) -> Receipt:
    return repo.record(session, Receipt, user_id, receipt_id)


def list_receipts(session: Session, user_id: UUID) -> list[dict]:
    rows = session.scalars(
        owned(Receipt, user_id).order_by(Receipt.created_at.desc(), Receipt.id)
    ).all()
    return [payload(row) for row in rows]


def read_receipt(
    session: Session, user_id: UUID, receipt_id: UUID, storage: ReceiptStorage
) -> tuple[Receipt, bytes]:
    receipt = get_receipt(session, user_id, receipt_id)
    try:
        return receipt, storage.read(receipt.storage_key)
    except (OSError, InvalidReceipt) as exc:
        raise repo.NotFound("Receipt is unavailable") from exc


def delete_receipt(
    session: Session, actor: User, receipt_id: UUID, storage: ReceiptStorage
) -> None:
    receipt = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
    key = receipt.storage_key
    session.delete(receipt)
    _audit(session, actor, "DELETE", receipt.id)
    session.commit()
    _cleanup(storage, key)


def extract_receipt(
    session: Session,
    *,
    actor: User,
    receipt_id: UUID,
    storage: ReceiptStorage,
    provider: ReceiptExtractionProvider,
    ai: AIService | None = None,
) -> Receipt:
    receipt = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
    if finance.receipt_status(receipt) == "PROCESSING":
        raise repo.Conflict("This receipt is already being processed.")
    if provider.name != "mock":
        if ai is None:
            raise ReceiptExtractionUnavailable("AI receipt extraction is unavailable.")
        status = ai.status(session, actor.id)
        if not status.consent_granted:
            raise AIUnavailable("AI data consent is required before using the assistant.")
        ai.reserve_quota(session, actor.id)
    # Keep the row locked until the quota reservation and processing state are visible together.
    # PostgreSQL stamps updated_at on every UPDATE, including a retry after a crash.
    started = session.scalar(
        update(Receipt)
        .where(Receipt.user_id == actor.id, Receipt.id == receipt_id)
        .values(processing_status="PROCESSING")
        .returning(Receipt.updated_at)
    )
    session.commit()

    def current_attempt():
        row = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
        if row.processing_status != "PROCESSING" or row.updated_at != started:
            raise repo.Conflict("This extraction was superseded by a newer review or retry.")
        return row

    try:
        data = storage.read(receipt.storage_key)
        extracted = provider.extract(
            content_type=receipt.content_type, data=data, filename=receipt.original_filename
        )
    except Exception:
        session.rollback()
        receipt = current_attempt()
        receipt.processing_status = "FAILED"
        # Never persist storage or provider exception text in the owner's payload.
        message = "Receipt extraction failed. Please retry or review manually."
        receipt.extracted_data = {**(receipt.extracted_data or {}), "error": message}
        session.commit()
        raise ReceiptExtractionUnavailable(message) from None
    receipt = current_attempt()
    receipt.processing_status = "COMPLETED"
    _save_extraction(receipt, extracted)
    session.commit()
    session.refresh(receipt)
    return receipt


def _save_extraction(receipt, extracted):
    receipt.merchant_name = extracted.merchant_name
    receipt.extracted_amount = extracted.total_amount
    receipt.extracted_date = extracted.transaction_date
    metadata = {
        key: value
        for key, value in (receipt.extracted_data or {}).items()
        if key in {"duplicate_of", "confirmed_transaction_id"}
    }
    receipt.extracted_data = {**extracted.model_dump(mode="json"), **metadata}


def update_review(
    session: Session, actor: User, receipt_id: UUID, data: ReceiptReviewUpdate
) -> Receipt:
    receipt = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
    if finance.receipt_status(receipt) == "PROCESSING":
        raise repo.Conflict("Wait for extraction to finish before saving a review.")
    if data.extraction.account_id:
        repo.record(session, Account, actor.id, data.extraction.account_id)
    if data.extraction.category_id:
        repo.category(session, actor.id, data.extraction.category_id)
    receipt.processing_status = finance.receipt_status(receipt)
    _save_extraction(receipt, data.extraction)
    session.commit()
    session.refresh(receipt)
    return receipt


def confirm_receipt_transaction(
    session: Session, actor: User, receipt_id: UUID, data: ReceiptConfirmRequest
) -> Receipt:
    receipt = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
    if receipt.transaction_id is not None:
        return receipt
    if finance.receipt_status(receipt) == "PROCESSING":
        raise repo.Conflict("Wait for extraction to finish before confirming this receipt.")
    account = repo.record(session, Account, actor.id, data.account_id, lock=True)
    category = repo.category(session, actor.id, data.category_id, lock=True)
    if not account.is_active:
        raise repo.FinanceError("Selected account is archived.")
    if not category.is_active:
        raise repo.FinanceError("Selected category is archived.")
    if category.category_type not in {"EXPENSE", "INCOME"}:
        raise repo.FinanceError("Selected category type is invalid.")
    if data.currency and data.currency != account.currency:
        raise repo.FinanceError("Currency must match the selected account.")
    if data.amount <= 0:
        raise repo.FinanceError("Amount must be greater than zero.")
    tx_data = TransactionCreate(
        account_id=account.id,
        category_id=category.id,
        transaction_type="EXPENSE" if category.category_type == "EXPENSE" else "INCOME",
        amount=data.amount,
        transaction_date=data.transaction_date,
        title=data.title,
        description=data.description or data.notes,
        merchant_name=data.merchant_name,
        reference_number=data.reference_number,
        idempotency_key=data.idempotency_key or f"receipt:{receipt.id}",
    )
    try:
        tx = finance.create_transaction(session, actor, tx_data)
        # idempotent: if same idempotency key returned existing tx, ensure same receipt link
        if receipt.transaction_id and receipt.transaction_id != tx.id:
            raise repo.Conflict("Receipt is already linked to a different transaction.")
        if data.extraction is not None:
            # Save the final edits with the posting. The validated ledger fields
            # take precedence over a stale or conflicting draft.
            final = data.extraction.model_copy(
                update={
                    "account_id": account.id,
                    "category_id": category.id,
                    "title": tx.title,
                    "transaction_date": tx.transaction_date,
                    "currency": account.currency,
                    "total_amount": tx.amount,
                }
            )
            _save_extraction(receipt, final)
        receipt.processing_status = finance.receipt_status(receipt)
        receipt.transaction_id = tx.id
        # also persist confirmed extraction summary
        receipt.extracted_data = {
            **(receipt.extracted_data or {}),
            "confirmed_transaction_id": str(tx.id),
        }
        session.commit()
    except IntegrityError:
        session.rollback()
        receipt = repo.record(session, Receipt, actor.id, receipt_id, lock=True)
        if receipt.transaction_id is not None:
            return receipt
        raise
    except Exception:
        session.rollback()
        raise
    session.refresh(receipt)
    return receipt
