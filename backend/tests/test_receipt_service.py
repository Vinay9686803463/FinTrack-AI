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


def test_in_progress_extraction_blocks_writes_and_can_recover(tmp_path, db, ledger, monkeypatch):
    from datetime import timedelta

    import pytest

    from app.repositories.finance_repository import Conflict

    actor = _user(db, ledger)
    storage = LocalReceiptStorage(tmp_path)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="test.png",
        data=_png_bytes(),
        storage=storage,
    )
    receipt.processing_status = "PROCESSING"
    db.commit()

    def extract():
        return receipt_service.extract_receipt(
            db,
            actor=actor,
            receipt_id=receipt.id,
            storage=storage,
            provider=MockReceiptExtractionProvider(),
        )

    with pytest.raises(Conflict):
        extract()
    with pytest.raises(Conflict):
        receipt_service.update_review(
            db, actor, receipt.id, ReceiptReviewUpdate(extraction=ReceiptExtraction())
        )
    with pytest.raises(Conflict):
        receipt_service.confirm_receipt_transaction(
            db,
            actor,
            receipt.id,
            ReceiptConfirmRequest(
                account_id=ledger.bank,
                category_id=ledger.expense,
                title="Pending",
                transaction_date="2026-01-02",
                amount="10.00",
            ),
        )
    monkeypatch.setattr(receipt_service.finance, "RECEIPT_PROCESSING_TIMEOUT", timedelta(0))
    assert receipt_service.payload(receipt)["processing_status"] == "FAILED"
    assert extract().processing_status == "COMPLETED"
    assert receipt.transaction_id is None


def test_receipt_confirm_idempotent_keeps_balance(tmp_path, db, ledger):
    from app.models import Account
    from app.services.financial_calculations import available_funds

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
    before = available_funds(db, account)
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
    after = available_funds(db, account)
    r2 = receipt_service.confirm_receipt_transaction(db, actor, receipt.id, payload)
    after2 = available_funds(db, account)
    assert r1.transaction_id == r2.transaction_id
    assert before - after == Decimal("10.00")
    assert after2 == after


def test_upload_rejects_invalid_and_oversized(tmp_path, db, ledger):
    import pytest

    from app.repositories.finance_repository import FinanceError

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)

    with pytest.raises(FinanceError):
        receipt_service.upload_receipt(
            db,
            actor,
            transaction_id=None,
            content_type="application/pdf",
            filename="x.pdf",
            data=b"notpdf",
            storage=storage,
        )
    with pytest.raises(FinanceError):
        receipt_service.upload_receipt(
            db,
            actor,
            transaction_id=None,
            content_type="image/png",
            filename="x.png",
            data=b"\x89PNG\r\n\x1a\n" + b"0" * (6 * 1024 * 1024),
            storage=storage,
        )


def test_read_receipt_cross_user_denied(tmp_path, db, ledger):
    import pytest

    from app.core.security import hasher
    from app.models import User
    from app.repositories.finance_repository import NotFound

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    other = User(
        full_name="Other",
        email="other2@example.com",
        password_hash=hasher.hash("Str0ng!Pass99"),
        is_verified=True,
    )
    db.add(other)
    db.flush()
    with pytest.raises(NotFound):
        receipt_service.read_receipt(db, other.id, receipt.id, storage)


def test_confirm_rejects_wrong_currency_and_inactive_category(tmp_path, db, ledger):
    import pytest

    from app.repositories.finance_repository import FinanceError

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    account = db.get(Account, ledger.bank)
    category = Category(
        user_id=ledger.user, name="OldFood", category_type="EXPENSE", is_active=False
    )
    db.add(category)
    db.flush()
    with pytest.raises(FinanceError):
        receipt_service.confirm_receipt_transaction(
            db,
            actor,
            receipt.id,
            ReceiptConfirmRequest(
                account_id=account.id,
                category_id=category.id,
                title="x",
                amount=Decimal("1.00"),
                transaction_date=__import__("datetime").date(2026, 1, 1),
                currency="INR",
            ),
        )
    category.is_active = True
    db.flush()
    with pytest.raises(FinanceError):
        receipt_service.confirm_receipt_transaction(
            db,
            actor,
            receipt.id,
            ReceiptConfirmRequest(
                account_id=account.id,
                category_id=category.id,
                title="x",
                amount=Decimal("1.00"),
                transaction_date=__import__("datetime").date(2026, 1, 1),
                currency="USD",
            ),
        )


def test_confirm_rejects_other_user_account_and_rollback_on_insufficient_funds(
    tmp_path, db, ledger
):
    import pytest

    from app.core.security import hasher
    from app.models import Account, User
    from app.repositories.finance_repository import FinanceError, NotFound
    from app.services.financial_calculations import available_funds

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    category = Category(user_id=ledger.user, name="FoodX", category_type="EXPENSE")
    db.add(category)
    other = User(
        full_name="Other",
        email="other3@example.com",
        password_hash=hasher.hash("Str0ng!Pass99"),
        is_verified=True,
    )
    db.add(other)
    db.flush()
    other_account = Account(
        user_id=other.id,
        name="OtherAcc",
        account_type="BANK",
        opening_balance=Decimal("100.00"),
        currency="INR",
    )
    db.add(other_account)
    db.flush()

    with pytest.raises(NotFound):
        receipt_service.confirm_receipt_transaction(
            db,
            actor,
            receipt.id,
            ReceiptConfirmRequest(
                account_id=other_account.id,
                category_id=category.id,
                title="x",
                amount=Decimal("1.00"),
                transaction_date=__import__("datetime").date(2026, 1, 1),
                currency="INR",
            ),
        )

    own = db.get(Account, ledger.bank)
    before = available_funds(db, own)
    with pytest.raises(FinanceError):
        receipt_service.confirm_receipt_transaction(
            db,
            actor,
            receipt.id,
            ReceiptConfirmRequest(
                account_id=own.id,
                category_id=category.id,
                title="Too much",
                amount=Decimal("999999.00"),
                transaction_date=__import__("datetime").date(2026, 1, 1),
                currency="INR",
            ),
        )
    db.refresh(receipt)
    after = available_funds(db, own)
    assert receipt.transaction_id is None
    assert after == before


def test_extract_non_mock_requires_consent(tmp_path, db, ledger):
    import pytest

    from app.services.ai_service import AIService, AIUnavailable

    class FakeProvider:
        name = "gemini"
        model = "fake"

        def extract(self, *, content_type, data, filename):
            raise AssertionError("should not be called without consent")

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    from app.core.config import Settings

    ai = AIService(settings=Settings(_env_file=None, gemini_api_key="x"))
    with pytest.raises(AIUnavailable):
        receipt_service.extract_receipt(
            db,
            actor=actor,
            receipt_id=receipt.id,
            storage=storage,
            provider=FakeProvider(),
            ai=ai,
        )


def test_upload_accepts_jpeg_webp_pdf_and_rejects_signature_mismatch(tmp_path, db, ledger):
    from io import BytesIO

    import pytest
    from PIL import Image
    from pypdf import PdfWriter

    from app.repositories.finance_repository import FinanceError

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)

    def jpeg():
        b = BytesIO()
        Image.new("RGB", (10, 10), color=(1, 2, 3)).save(b, format="JPEG")
        return b.getvalue()

    def webp():
        b = BytesIO()
        Image.new("RGB", (10, 10), color=(1, 2, 3)).save(b, format="WEBP")
        return b.getvalue()

    def pdf():
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        b = BytesIO()
        writer.write(b)
        return b.getvalue()

    for ct, name, data in [
        ("image/jpeg", "r.jpg", jpeg()),
        ("image/webp", "r.webp", webp()),
        ("application/pdf", "r.pdf", pdf()),
    ]:
        r, _ = receipt_service.upload_receipt(
            db,
            actor,
            transaction_id=None,
            content_type=ct,
            filename=name,
            data=data,
            storage=storage,
        )
        assert r.id

    with pytest.raises(FinanceError):
        receipt_service.upload_receipt(
            db,
            actor,
            transaction_id=None,
            content_type="image/png",
            filename="r.png",
            data=jpeg(),
            storage=storage,
        )


def test_storage_path_traversal_rejected(tmp_path):
    import pytest

    from app.services.receipt_storage import InvalidReceipt, LocalReceiptStorage

    storage = LocalReceiptStorage(tmp_path)
    with pytest.raises(InvalidReceipt):
        storage.save("../evil.png", b"x")
    with pytest.raises(InvalidReceipt):
        storage.read("/etc/passwd")


def test_extract_provider_unavailable_sets_failed_and_can_retry(tmp_path, db, ledger):
    import pytest

    from app.services.receipt_extraction import (
        MockReceiptExtractionProvider,
        ReceiptExtractionUnavailable,
    )

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )

    class FailProvider:
        name = "mock"

        def extract(self, *, content_type, data, filename):
            raise ReceiptExtractionUnavailable("sensitive-receipt-marker")

    with pytest.raises(ReceiptExtractionUnavailable):
        receipt_service.extract_receipt(
            db,
            actor=actor,
            receipt_id=receipt.id,
            storage=storage,
            provider=FailProvider(),
        )
    db.refresh(receipt)
    assert receipt.processing_status == "FAILED"
    assert (
        receipt.extracted_data["error"]
        == "Receipt extraction failed. Please retry or review manually."
    )
    assert "sensitive-receipt-marker" not in str(receipt.extracted_data)

    receipt_service.extract_receipt(
        db,
        actor=actor,
        receipt_id=receipt.id,
        storage=storage,
        provider=MockReceiptExtractionProvider(),
    )
    db.refresh(receipt)
    assert receipt.processing_status == "COMPLETED"


def test_confirm_rejects_invalid_amount_and_category_type(tmp_path, db, ledger):
    import pytest
    from pydantic import ValidationError

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    account = db.get(Account, ledger.bank)
    income_cat = Category(user_id=ledger.user, name="SalaryX", category_type="INCOME")
    db.add(income_cat)
    db.flush()

    with pytest.raises(ValidationError):
        ReceiptConfirmRequest(
            account_id=account.id,
            category_id=income_cat.id,
            title="x",
            amount=Decimal("0.00"),
            transaction_date=__import__("datetime").date(2026, 1, 1),
            currency="INR",
        )

    ok = receipt_service.confirm_receipt_transaction(
        db,
        actor,
        receipt.id,
        ReceiptConfirmRequest(
            account_id=account.id,
            category_id=income_cat.id,
            title="Income receipt",
            amount=Decimal("5.00"),
            transaction_date=__import__("datetime").date(2026, 1, 1),
            currency="INR",
            idempotency_key="income-r1",
        ),
    )
    assert ok.transaction_id is not None


def test_extract_quota_enforced_for_non_mock_provider(tmp_path, db, ledger):
    import pytest

    from app.core.config import Settings
    from app.services.ai_service import AIService, AIUnavailable

    class FakeProvider:
        name = "gemini"
        model = "fake"

        def extract(self, *, content_type, data, filename):
            from app.schemas.receipts import ReceiptExtraction

            return ReceiptExtraction(merchant_name="X", total_amount=Decimal("1.00"))

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    ai = AIService(settings=Settings(_env_file=None, gemini_api_key="x", ai_daily_request_limit=1))
    ai.set_consent(db, actor.id, granted=True)
    ai.reserve_quota(db, actor.id)  # exhaust
    db.commit()
    with pytest.raises(AIUnavailable):
        receipt_service.extract_receipt(
            db,
            actor=actor,
            receipt_id=receipt.id,
            storage=storage,
            provider=FakeProvider(),
            ai=ai,
        )


def test_extract_incomplete_and_inconsistent_totals_normalized():
    from app.services.receipt_extraction import ExtractionPayload, _normalize_extraction

    result = _normalize_extraction(
        ExtractionPayload(
            merchant_name=None,
            transaction_date=None,
            subtotal=Decimal("10.00"),
            tax=Decimal("1.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("12.00"),
            line_items=[],
            currency="usd",
        )
    )
    assert result.currency == "USD"
    assert result.total_amount == Decimal("12.00")
    assert any("does not match total" in w for w in result.warnings)
    assert any("Merchant name" in w for w in result.warnings)
    assert any("date" in w.lower() for w in result.warnings)


def test_confirm_rejects_other_user_category(tmp_path, db, ledger):
    import pytest

    from app.core.security import hasher
    from app.models import User
    from app.repositories.finance_repository import NotFound

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    account = db.get(Account, ledger.bank)
    other = User(
        full_name="Other",
        email="other4@example.com",
        password_hash=hasher.hash("Str0ng!Pass99"),
        is_verified=True,
    )
    db.add(other)
    db.flush()
    other_cat = Category(user_id=other.id, name="OtherCat", category_type="EXPENSE")
    db.add(other_cat)
    db.flush()
    with pytest.raises(NotFound):
        receipt_service.confirm_receipt_transaction(
            db,
            actor,
            receipt.id,
            ReceiptConfirmRequest(
                account_id=account.id,
                category_id=other_cat.id,
                title="x",
                amount=Decimal("1.00"),
                transaction_date=__import__("datetime").date(2026, 1, 1),
                currency="INR",
            ),
        )


def test_confirm_creates_audit_and_links_transaction(tmp_path, db, ledger):
    from app.models import AuditLog

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)
    receipt, _ = receipt_service.upload_receipt(
        db,
        actor,
        transaction_id=None,
        content_type="image/png",
        filename="r.png",
        data=_png_bytes(),
        storage=storage,
    )
    account = db.get(Account, ledger.bank)
    category = Category(user_id=ledger.user, name="FoodAudit", category_type="EXPENSE")
    db.add(category)
    db.flush()
    confirmed = receipt_service.confirm_receipt_transaction(
        db,
        actor,
        receipt.id,
        ReceiptConfirmRequest(
            account_id=account.id,
            category_id=category.id,
            title="Audit receipt",
            amount=Decimal("5.00"),
            transaction_date=__import__("datetime").date(2026, 1, 1),
            currency="INR",
            idempotency_key="audit-r1",
        ),
    )
    assert confirmed.transaction_id is not None
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == "RECEIPT", AuditLog.entity_id == receipt.id)
        .all()
    )
    actions = {log.action for log in logs}
    assert "CREATE" in actions


def test_upload_cleans_up_storage_when_db_commit_fails(tmp_path, db, ledger, monkeypatch):
    import pytest

    from app.repositories.finance_repository import FinanceError

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)

    def boom():
        raise RuntimeError("commit failed")

    monkeypatch.setattr(db, "commit", boom)
    with pytest.raises(FinanceError):
        receipt_service.upload_receipt(
            db,
            actor,
            transaction_id=None,
            content_type="image/png",
            filename="r.png",
            data=_png_bytes(),
            storage=storage,
        )
    assert list(tmp_path.rglob("*.png")) == []


def test_upload_rolls_back_db_when_storage_save_fails(tmp_path, db, ledger, monkeypatch):
    import pytest

    from app.models import Receipt
    from app.repositories.finance_repository import FinanceError

    storage = LocalReceiptStorage(tmp_path)
    actor = _user(db, ledger)

    def boom(key, data):
        raise OSError("disk full")

    monkeypatch.setattr(storage, "save", boom)
    with pytest.raises(FinanceError):
        receipt_service.upload_receipt(
            db,
            actor,
            transaction_id=None,
            content_type="image/png",
            filename="r.png",
            data=_png_bytes(),
            storage=storage,
        )
    count = db.query(Receipt).filter(Receipt.user_id == actor.id).count()
    assert count == 0


def test_upload_rejects_unsafe_image_dimensions(monkeypatch):

    import pytest

    from app.services.receipt_storage import InvalidReceipt, validate_receipt

    class FakeImage:
        format = "PNG"
        width = 6000
        height = 5000
        is_animated = False

        def load(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_open(*args, **kwargs):
        return FakeImage()

    monkeypatch.setattr("app.services.receipt_storage.Image.open", fake_open)
    with pytest.raises(InvalidReceipt):
        validate_receipt("image/png", b"\x89PNG\r\n\x1a\nfake")


def test_upload_rejects_pdf_with_javascript():
    import pytest

    from app.services.receipt_storage import InvalidReceipt, validate_receipt

    bad_pdf = b"%PDF-1.4\n%evil\n1 0 obj<< /OpenAction 2 0 R >>endobj\n%%EOF"
    with pytest.raises(InvalidReceipt):
        validate_receipt("application/pdf", bad_pdf)
