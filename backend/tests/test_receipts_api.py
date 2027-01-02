from io import BytesIO

import pytest
from PIL import Image

from tests import auth_helpers as h

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine)
    yield app
    app.state.database.dispose()


def _png_bytes(color=(255, 255, 255)):
    buf = BytesIO()
    Image.new("RGB", (10, 10), color=color).save(buf, format="PNG")
    return buf.getvalue()


async def test_receipt_upload_extract_review_confirm_flow(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        # need csrf cookie for state-changing endpoints; login sets cookies
        token = c.cookies.get("csrf_token")
        if token:
            c.headers["X-CSRF-Token"] = token
        acc = (
            await c.post(
                "accounts",
                json={
                    "name": "Cash",
                    "account_type": "BANK",
                    "opening_balance": "1000.00",
                    "currency": "INR",
                },
            )
        ).json()
        cat = (await c.post("categories", json={"name": "Food", "category_type": "EXPENSE"})).json()
        png = _png_bytes()
        up = await c.post("receipts/upload", files={"file": ("r.png", png, "image/png")})
        assert up.status_code == 201, up.text
        body = up.json()
        assert body["duplicate"] is False
        rid = body["id"]
        up2 = await c.post("receipts/upload", files={"file": ("r2.png", png, "image/png")})
        assert up2.status_code == 201
        assert up2.json()["duplicate"] is True
        ex = await c.post(f"receipts/{rid}/extract")
        assert ex.status_code == 200
        rev = await c.patch(
            f"receipts/{rid}/review",
            json={
                "extraction": {
                    "account_id": acc["id"],
                    "category_id": cat["id"],
                    "title": "Lunch draft",
                    "merchant_name": "Shop",
                    "receipt_number": "R1",
                    "transaction_date": "2026-01-02",
                    "currency": "INR",
                    "subtotal": "10.00",
                    "tax": "0.00",
                    "discount": "0.00",
                    "total_amount": "10.00",
                    "line_items": [],
                    "suggested_category_name": "Food",
                    "confidence": "high",
                    "notes": "ok",
                    "warnings": [],
                }
            },
        )
        assert rev.status_code == 200
        draft = (await c.get(f"receipts/{rid}")).json()["extracted_data"]
        assert draft["account_id"] == acc["id"]
        assert draft["category_id"] == cat["id"]
        assert draft["title"] == "Lunch draft"
        payload = {
            "extraction": {**draft, "notes": "Edited before confirming", "total_amount": "2.00"},
            "account_id": acc["id"],
            "category_id": cat["id"],
            "title": "Shop receipt",
            "amount": "10.00",
            "transaction_date": "2026-01-02",
            "currency": "INR",
            "merchant_name": "Shop",
            "notes": "ok",
            "idempotency_key": "r1",
        }
        for invalid in [
            {"amount": "10.001"},
            {"amount": 10.25},
            {"title": "   "},
            {"notes": "a" * 501},
        ]:
            rejected = await c.post(f"receipts/{rid}/confirm", json={**payload, **invalid})
            assert rejected.status_code == 422
        assert (await c.get(f"receipts/{rid}")).json()["transaction_id"] is None
        conf = await c.post(f"receipts/{rid}/confirm", json=payload)
        assert conf.status_code == 200, conf.text
        tx_id = conf.json()["transaction_id"]
        conf2 = await c.post(f"receipts/{rid}/confirm", json=payload)
        assert conf2.status_code == 200
        assert conf2.json()["transaction_id"] == tx_id
        saved = (await c.get(f"receipts/{rid}")).json()
        assert saved["extracted_data"]["confirmed_transaction_id"] == tx_id
        assert saved["extracted_data"]["merchant_name"] == "Shop"
        assert saved["extracted_data"]["title"] == "Shop receipt"
        assert saved["extracted_data"]["total_amount"] == "10.00"
        assert saved["extracted_data"]["notes"] == "Edited before confirming"
        linked = (await c.get(f"transactions/{tx_id}/receipts")).json()[0]
        assert linked["merchant_name"] == "Shop"
        assert linked["extracted_amount"] == "10.00"
        assert linked["extracted_date"] == "2026-01-02"
        assert linked["extracted_data"]["receipt_number"] == "R1"
        assert "storage_key" not in linked
        invalid_review = await c.patch(
            f"receipts/{rid}/review", json={"extraction": {"total_amount": "9.991"}}
        )
        assert invalid_review.status_code == 422
        reviewed = await c.patch(f"receipts/{rid}/review", json={"extraction": draft})
        assert reviewed.json()["extracted_data"]["confirmed_transaction_id"] == tx_id


async def test_receipt_extract_requires_consent_for_ai_provider(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        token = c.cookies.get("csrf_token")
        if token:
            c.headers["X-CSRF-Token"] = token
        png = _png_bytes()
        up = await c.post("receipts/upload", files={"file": ("r.png", png, "image/png")})
        rid = up.json()["id"]
        # force non-mock provider path via use_ai; with no key/config consent missing -> 403/503
        ex = await c.post(f"receipts/{rid}/extract?use_ai=true")
        assert ex.status_code in (403, 503)
        body = ex.json()
        assert "error" in body or "detail" in body


async def test_receipt_confirm_rejects_other_user_account(app, engine):
    from sqlalchemy.orm import Session

    from app.core.security import hasher
    from app.models import Account, User

    h.account(engine)
    with Session(engine) as db:
        other = User(
            full_name="O",
            email="o@example.com",
            password_hash=hasher.hash("Str0ng!Pass99"),
            is_verified=True,
        )
        db.add(other)
        db.flush()
        other_acc = Account(
            user_id=other.id,
            name="Other",
            account_type="BANK",
            opening_balance=100,
            currency="INR",
        )
        db.add(other_acc)
        db.commit()
        other_acc_id = str(other_acc.id)
    async with h.client(app) as c:
        await h.login(c)
        token = c.cookies.get("csrf_token")
        if token:
            c.headers["X-CSRF-Token"] = token
        cat = (await c.post("categories", json={"name": "Food", "category_type": "EXPENSE"})).json()
        png = _png_bytes()
        up = await c.post("receipts/upload", files={"file": ("r.png", png, "image/png")})
        rid = up.json()["id"]
        review = await c.patch(
            f"receipts/{rid}/review", json={"extraction": {"account_id": other_acc_id}}
        )
        assert review.status_code == 404
        conf = await c.post(
            f"receipts/{rid}/confirm",
            json={
                "account_id": other_acc_id,
                "category_id": cat["id"],
                "title": "x",
                "amount": "1.00",
                "transaction_date": "2026-01-02",
                "currency": "INR",
            },
        )
        assert conf.status_code == 404


async def test_receipt_extract_retry_after_failure(app, engine):
    from app.services.receipt_extraction import ReceiptExtractionUnavailable

    class FailOnce:
        name = "mock"

        def __init__(self):
            self.calls = 0

        def extract(self, *, content_type, data, filename):
            self.calls += 1
            if self.calls == 1:
                raise ReceiptExtractionUnavailable("temporary")
            from decimal import Decimal

            from app.schemas.receipts import ReceiptExtraction

            return ReceiptExtraction(
                merchant_name="Ok",
                total_amount=Decimal("1.00"),
                currency="INR",
                warnings=[],
            )

    app.state.receipt_extractor = FailOnce()
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        token = c.cookies.get("csrf_token")
        if token:
            c.headers["X-CSRF-Token"] = token
        png = _png_bytes()
        up = await c.post("receipts/upload", files={"file": ("r.png", png, "image/png")})
        rid = up.json()["id"]
        bad = await c.post(f"receipts/{rid}/extract")
        assert bad.status_code == 503
        ok = await c.post(f"receipts/{rid}/extract")
        assert ok.status_code == 200
        assert ok.json()["processing_status"] == "COMPLETED"


async def test_receipt_extract_provider_unavailable_and_invalid_category(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        token = c.cookies.get("csrf_token")
        if token:
            c.headers["X-CSRF-Token"] = token
        png = _png_bytes()
        up = await c.post("receipts/upload", files={"file": ("r.png", png, "image/png")})
        rid = up.json()["id"]

        class FailProvider:
            name = "mock"

            def extract(self, *, content_type, data, filename):
                from app.services.receipt_extraction import ReceiptExtractionUnavailable

                raise ReceiptExtractionUnavailable("provider down")

        app.state.receipt_extractor = FailProvider()
        bad = await c.post(f"receipts/{rid}/extract")
        assert bad.status_code == 503

        # invalid confirm payloads
        acc = (
            await c.post(
                "accounts",
                json={
                    "name": "Cash",
                    "account_type": "BANK",
                    "opening_balance": "100.00",
                    "currency": "INR",
                },
            )
        ).json()
        cat = (await c.post("categories", json={"name": "Food", "category_type": "EXPENSE"})).json()
        payload = {
            "account_id": acc["id"],
            "category_id": cat["id"],
            "title": "x",
            "amount": "1.00",
            "transaction_date": "2026-01-02",
            "currency": "USD",
        }
        bad_currency = await c.post(f"receipts/{rid}/confirm", json=payload)
        assert bad_currency.status_code == 400
        payload["currency"] = "INR"
        payload["amount"] = "0.00"
        bad_amount = await c.post(f"receipts/{rid}/confirm", json=payload)
        assert bad_amount.status_code == 422


async def test_receipt_extract_inconsistent_totals_and_confirm_audit(app, engine):
    from decimal import Decimal

    from app.services.receipt_extraction import ReceiptExtraction

    class Provider:
        name = "mock"

        def extract(self, *, content_type, data, filename):
            return ReceiptExtraction(
                merchant_name="Cafe",
                currency="INR",
                subtotal=Decimal("10.00"),
                tax=Decimal("1.00"),
                discount=Decimal("0.00"),
                total_amount=Decimal("12.00"),
                warnings=["check total"],
            )

    app.state.receipt_extractor = Provider()
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        token = c.cookies.get("csrf_token")
        if token:
            c.headers["X-CSRF-Token"] = token
        acc = (
            await c.post(
                "accounts",
                json={
                    "name": "Cash",
                    "account_type": "BANK",
                    "opening_balance": "100.00",
                    "currency": "INR",
                },
            )
        ).json()
        cat = (await c.post("categories", json={"name": "Food", "category_type": "EXPENSE"})).json()
        png = _png_bytes()
        up = await c.post("receipts/upload", files={"file": ("r.png", png, "image/png")})
        rid = up.json()["id"]
        ex = await c.post(f"receipts/{rid}/extract")
        assert ex.status_code == 200
        body = ex.json()
        assert float(body["extracted_amount"]) == 12.0
        assert body["extracted_data"]["warnings"]

        conf = await c.post(
            f"receipts/{rid}/confirm",
            json={
                "account_id": acc["id"],
                "category_id": cat["id"],
                "title": "Cafe",
                "amount": "12.00",
                "transaction_date": "2026-01-02",
                "currency": "INR",
                "idempotency_key": "audit-check",
            },
        )
        assert conf.status_code == 200
        tx_id = conf.json()["transaction_id"]
        assert tx_id


async def test_no_sample_receipts_outside_test_mode(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        app.state.settings = app.state.settings.model_copy(update={"app_env": "development"})
        up = await c.post("receipts/upload", files={"file": ("r.png", _png_bytes(), "image/png")})
        rid = up.json()["id"]
        assert (await c.post(f"receipts/{rid}/extract")).status_code == 400
        assert (await c.get(f"receipts/{rid}")).json()["extracted_amount"] is None
