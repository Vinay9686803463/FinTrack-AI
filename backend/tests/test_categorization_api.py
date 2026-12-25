import pytest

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


async def _make_tx(client, *, category_name="Shopping", merchant="Uber", description="ride"):
    cat = await client.post("categories", json={"name": category_name, "category_type": "EXPENSE"})
    assert cat.status_code == 201
    acc = await client.post(
        "accounts",
        json={"name": "Wallet", "account_type": "CASH", "opening_balance": "1000.00"},
    )
    assert acc.status_code == 201
    tx = await client.post(
        "transactions",
        json={
            "account_id": acc.json()["id"],
            "category_id": cat.json()["id"],
            "transaction_type": "EXPENSE",
            "title": "Test",
            "amount": "120.00",
            "transaction_date": "2026-01-01",
            "merchant_name": merchant,
            "description": description,
        },
    )
    assert tx.status_code == 201
    return tx.json(), cat.json()


async def test_preview_and_preference_crud(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        cat = await c.post("categories", json={"name": "Transport", "category_type": "EXPENSE"})
        assert cat.status_code == 201

        preview = await c.post(
            "ai/categorize/preview", json={"merchant_name": "Uber", "description": "ride"}
        )
        assert preview.status_code == 200
        body = preview.json()
        assert body["category_name"] == "Transport"
        assert body["source"] == "rule"
        assert body["confidence"] == "medium"

        pref = await c.post(
            "ai/merchant-preferences",
            json={"merchant": "Uber", "category_id": cat.json()["id"]},
        )
        assert pref.status_code == 200
        assert pref.json()["merchant_key"] == "uber"

        listed = await c.get("ai/merchant-preferences")
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert listed.json()[0]["category_name"] == "Transport"

        deleted = await c.delete("ai/merchant-preferences", params={"merchant": "Uber"})
        assert deleted.status_code == 200
        assert (await c.get("ai/merchant-preferences")).json() == []


async def test_bulk_limit_and_cross_user_isolation(app, engine):
    h.account(engine, email="a@example.com")
    h.account(engine, email="b@example.com")
    async with h.client(app) as a, h.client(app) as b:
        await h.login(a, email="a@example.com")
        await h.login(b, email="b@example.com")
        tx, _ = await _make_tx(a)

        res = await b.get("ai/categorize", params={"transaction_id": tx["id"]})
        assert res.status_code == 404

        too_many = await a.post("ai/categorize/bulk", json={"transaction_ids": [tx["id"]] * 101})
        assert too_many.status_code == 422


async def test_accept_reject_and_manual_preservation(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        transport = await c.post(
            "categories", json={"name": "Transport", "category_type": "EXPENSE"}
        )
        tx, _ = await _make_tx(c, category_name="Shopping", merchant="Uber", description="ride")
        suggested = await c.get("ai/categorize", params={"transaction_id": tx["id"]})
        assert suggested.status_code == 200
        assert suggested.json()["category_name"] == "Transport"

        accepted = await c.post("ai/categorize/accept", json={"transaction_id": tx["id"]})
        assert accepted.status_code == 200
        assert accepted.json()["category_id"] == transport.json()["id"]

        rejected = await c.post("ai/categorize/reject", json={"transaction_id": tx["id"]})
        assert rejected.status_code == 200
        assert rejected.json()["source"] == "manual"
        assert rejected.json()["category_id"] == transport.json()["id"]
