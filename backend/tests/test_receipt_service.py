from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Account, Category, User
from app.schemas.receipts import ReceiptConfirmRequest, ReceiptExtraction, ReceiptReviewUpdate
from app.services import receipt_service
from app.services.receipt_extraction import MockReceiptExtractionProvider
from app.services.receipt_storage import LocalReceiptStorage


def _user(db: Session, ledger):
    return db.get(User, ledger.user)


def _png_bytes():
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_upload_duplicate_and_extract_and_confirm(tmp_path, db, ledger):
    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    data = _png_bytes()
    receipt, dup = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=data,
        storage=storage,
    )
    assert dup is False
    assert receipt.file_hash

    receipt2, dup2 = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r2.png",
        data=data,
        storage=storage,
    )
    assert dup2 is True

    provider = MockReceiptExtractionProvider()
    extracted = receipt_service.extract_receipt(
        db,
        actor=actor,
        receipt_id=receipt.id,
        storage=storage,
        provider=provider,
    )
    assert extracted.processing_status == "COMPLETED"
    assert extracted.extracted_amount == Decimal("120.00")

    updated = receipt_service.update_review(
        db,
        actor,
        receipt.id,
        ReceiptReviewUpdate(
            extraction=ReceiptExtraction(
                total_amount=Decimal("99.50"), merchant_name="Shop", currency="INR"
            )
        ),
    )
    assert updated.extracted_amount == Decimal("99.50")

    # create category/account owned by user
    account = db.get(Account, ledger.bank)
    category = Category(user_id=ledger.user, name="Food", category_type="EXPENSE")
    db.add(category)
    db.flush()

    confirmed = receipt_service.confirm_receipt_transaction(
        db,
        actor,
        receipt.id,
        ReceiptConfirmRequest(
            account_id=account.id,
            category_id=category.id,
            title="Receipt purchase",
            amount=Decimal("99.50"),
            transaction_date=updated.extracted_date or __import__("datetime").date(2026, 1, 1),
            currency="INR",
            merchant_name="Shop",
            description="from receipt",
            idempotency_key="receipt-confirm-1",
        ),
    )
    assert confirmed.transaction_id is not None

    # idempotent
    again = receipt_service.confirm_receipt_transaction(
        db,
        actor,
        receipt.id,
        ReceiptConfirmRequest(
            account_id=account.id,
            category_id=category.id,
            title="Receipt purchase",
            amount=Decimal("99.50"),
            transaction_date=__import__("datetime").date(2026, 1, 1),
            currency="INR",
            merchant_name="Shop",
            description="from receipt",
            idempotency_key="receipt-confirm-1",
        ),
    )
    assert again.transaction_id == confirmed.transaction_id


def test_receipt_confirm_idempotent_keeps_balance(tmp_path, db, ledger):
    from app.models import Account
    from app.services.finance_service import available_balance

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    data = _png_bytes()
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=data,
        storage=storage,
    )
    account = db.get(Account, ledger.bank)
    category = Category(user_id=ledger.user, name="Food2", category_type="EXPENSE")
    db.add(category)
    db.flush()
    before = available_balance(db, account)
    payload = ReceiptConfirmRequest(
        account_id=account.id,
        category_id=category.id,
        title="Receipt purchase",
        amount=Decimal("10.00"),
        transaction_date=__import__("datetime").date(2026, 1, 1),
        currency="INR",
        merchant_name="Shop",
        idempotency_key="receipt-confirm-balance",
    )
    r1 = receipt_service.confirm_receipt_transaction(db, actor, receipt.id, payload)
    after = available_balance(db, account)
    r2 = receipt_service.confirm_receipt_transaction(db, actor, receipt.id, payload)
    after2 = available_balance(db, account)
    assert r1.transaction_id == r2.transaction_id
    assert before - after == Decimal("10.00")
    assert after2 == after
