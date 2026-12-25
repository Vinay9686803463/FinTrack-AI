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
        payload = {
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
        conf = await c.post(f"receipts/{rid}/confirm", json=payload)
        assert conf.status_code == 200, conf.text
        tx_id = conf.json()["transaction_id"]
        conf2 = await c.post(f"receipts/{rid}/confirm", json=payload)
        assert conf2.status_code == 200
        assert conf2.json()["transaction_id"] == tx_id
