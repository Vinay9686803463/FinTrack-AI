import threading
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, AuditLog, Category, Receipt, Transaction, User
from app.schemas.receipts import ReceiptConfirmRequest
from app.services import receipt_service
from app.services.financial_calculations import available_funds
from app.services.receipt_storage import LocalReceiptStorage


def _png_bytes(seed=255):
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (10, 10), color=(seed, seed, seed)).save(buf, format="PNG")
    return buf.getvalue()


def _setup(session: Session):
    user = User(email=f"u-{uuid4()}@example.test", full_name="Owner", is_verified=True)
    other = User(email=f"o-{uuid4()}@example.test", full_name="Other", is_verified=True)
    session.add_all([user, other])
    session.flush()
    a1 = Account(
        user_id=user.id,
        name="Bank",
        account_type="BANK",
        opening_balance=Decimal("100.00"),
        currency="INR",
    )
    a2 = Account(
        user_id=other.id,
        name="Bank2",
        account_type="BANK",
        opening_balance=Decimal("100.00"),
        currency="INR",
    )
    c1 = Category(user_id=user.id, name="Food", category_type="EXPENSE")
    c2 = Category(user_id=other.id, name="Food", category_type="EXPENSE")
    session.add_all([a1, a2, c1, c2])
    session.commit()
    return user.id, other.id, a1.id, a2.id, c1.id, c2.id


def test_concurrent_duplicate_uploads_same_owner_pg(tmp_path: Path, engine):
    """Duplicate detection/warning contract (not silent dedupe).

    Same-owner identical uploads are stored (warning model) but detected as duplicates.
    PG advisory lock serializes hash check so at least one concurrent upload is flagged.
    """
    storage = LocalReceiptStorage(tmp_path)
    with Session(engine) as session:
        user_id, other_id, *_ = _setup(session)

    for i in range(3):  # repeat to reduce flake risk
        data = _png_bytes(seed=50 + i)
        results = []
        errors = []
        barrier = threading.Barrier(2)

        def run(name, payload=data, b=barrier, res=results, errs=errors):
            try:
                b.wait(timeout=10)
                with Session(engine) as session:
                    actor = session.get(User, user_id)
                    assert actor is not None
                    receipt, dup = receipt_service.upload_receipt(
                        session,
                        actor,
                        transaction_id=None,
                        content_type="image/png",
                        filename=name,
                        data=payload,
                        storage=storage,
                    )
                    res.append({"id": str(receipt.id), "dup": dup, "hash": receipt.file_hash})
            except Exception as exc:  # noqa: BLE001
                errs.append(exc)

        t1 = threading.Thread(target=run, args=(f"a{i}.png",))
        t2 = threading.Thread(target=run, args=(f"b{i}.png",))
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)

        assert not errors, errors
        assert len(results) == 2
        assert sum(1 for r in results if r["dup"]) >= 1
        with Session(engine) as session:
            count = session.scalar(
                select(func.count())
                .select_from(Receipt)
                .where(Receipt.user_id == user_id, Receipt.file_hash == results[0]["hash"])
            )
            assert count == 2
        files = list((tmp_path / user_id.hex).rglob("*.png"))
        assert len(files) == (i + 1) * 2  # no orphaned files

    # different owners can upload identical content independently
    shared = _png_bytes(seed=200)
    results2 = []
    errors2 = []
    barrier2 = threading.Barrier(2)

    def run_other(uid, name):
        try:
            barrier2.wait(timeout=10)
            with Session(engine) as session:
                actor = session.get(User, uid)
                r, dup = receipt_service.upload_receipt(
                    session,
                    actor,
                    transaction_id=None,
                    content_type="image/png",
                    filename=name,
                    data=shared,
                    storage=storage,
                )
                results2.append({"dup": dup, "user_id": str(uid)})
        except Exception as exc:  # noqa: BLE001
            errors2.append(exc)

    t3 = threading.Thread(target=run_other, args=(user_id, "other-owner-a.png"))
    t4 = threading.Thread(target=run_other, args=(other_id, "other-owner-b.png"))
    t3.start()
    t4.start()
    t3.join(timeout=30)
    t4.join(timeout=30)
    assert not errors2, errors2
    assert len(results2) == 2
    by_user = {r["user_id"]: r["dup"] for r in results2}
    assert by_user[str(other_id)] is False


def test_concurrent_receipt_confirmation_pg(tmp_path: Path, engine):
    storage = LocalReceiptStorage(tmp_path)
    with Session(engine) as session:
        user_id, _, account_id, _, category_id, _ = _setup(session)
        actor = session.get(User, user_id)
        receipt, _ = receipt_service.upload_receipt(
            session,
            actor,
            transaction_id=None,
            content_type="image/png",
            filename="r.png",
            data=_png_bytes(),
            storage=storage,
        )
        receipt_id = receipt.id
        session.commit()

    payload = ReceiptConfirmRequest(
        account_id=account_id,
        category_id=category_id,
        title="Receipt",
        amount=Decimal("10.00"),
        transaction_date=date(2026, 1, 1),
        currency="INR",
        merchant_name="Shop",
        idempotency_key="same-key",
    )
    results = []
    errors = []
    barrier = threading.Barrier(2)

    def run():
        try:
            barrier.wait(timeout=10)
            with Session(engine) as session:
                actor = session.get(User, user_id)
                out = receipt_service.confirm_receipt_transaction(
                    session, actor, receipt_id, payload
                )
                results.append(str(out.transaction_id) if out.transaction_id else None)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=run)
    t2 = threading.Thread(target=run)
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert not errors, errors
    assert len(results) == 2
    assert results[0] == results[1]
    assert results[0] is not None

    with Session(engine) as session:
        tx_count = session.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.user_id == user_id)
        )
        assert tx_count == 1
        receipt = session.get(Receipt, receipt_id)
        assert str(receipt.transaction_id) == results[0]
        account = session.get(Account, account_id)
        assert available_funds(session, account) == Decimal("90.00")
        audits = list(
            session.scalars(
                select(AuditLog).where(
                    AuditLog.entity_type == "TRANSACTION",
                    AuditLog.entity_id == receipt.transaction_id,
                    AuditLog.action == "CREATE",
                )
            )
        )
        assert len(audits) == 1


def test_concurrent_receipt_confirmation_different_idempotency_keys_pg(tmp_path: Path, engine):
    """Same receipt must not create multiple transactions even with different keys."""
    storage = LocalReceiptStorage(tmp_path)
    with Session(engine) as session:
        user_id, _, account_id, _, category_id, _ = _setup(session)
        actor = session.get(User, user_id)
        receipt, _ = receipt_service.upload_receipt(
            session,
            actor,
            transaction_id=None,
            content_type="image/png",
            filename="r.png",
            data=_png_bytes(seed=77),
            storage=storage,
        )
        receipt_id = receipt.id
        session.commit()

    results = []
    errors = []
    barrier = threading.Barrier(2)

    def run(key):
        try:
            barrier.wait(timeout=10)
            with Session(engine) as session:
                actor = session.get(User, user_id)
                payload = ReceiptConfirmRequest(
                    account_id=account_id,
                    category_id=category_id,
                    title="Receipt",
                    amount=Decimal("10.00"),
                    transaction_date=date(2026, 1, 1),
                    currency="INR",
                    merchant_name="Shop",
                    idempotency_key=key,
                )
                out = receipt_service.confirm_receipt_transaction(
                    session, actor, receipt_id, payload
                )
                results.append(str(out.transaction_id) if out.transaction_id else None)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=run, args=("key-a",))
    t2 = threading.Thread(target=run, args=("key-b",))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert not errors, errors
    assert len(results) == 2
    assert results[0] == results[1]
    with Session(engine) as session:
        tx_count = session.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.user_id == user_id)
        )
        assert tx_count == 1
        account = session.get(Account, account_id)
        assert available_funds(session, account) == Decimal("90.00")
