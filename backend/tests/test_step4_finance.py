from decimal import Decimal

import pytest

from tests.auth_helpers import account as make_user
from tests.auth_helpers import client as make_client
from tests.auth_helpers import login
from tests.auth_helpers import test_app as build_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _auth(email="fintrack.reader@example.com"):
    async def _login(c):
        await login(c, email=email)
        return c

    return _login


@pytest.fixture
def app(engine):
    return build_app(engine)


@pytest.fixture
async def c(app):
    async with make_client(app) as client:
        yield client


@pytest.fixture
def user(engine):
    make_user(engine, email="fintrack.reader@example.com")
    return "fintrack.reader@example.com"


@pytest.fixture
def other(engine):
    make_user(engine, email="other.reader@example.com", full_name="Other Reader")
    return "other.reader@example.com"


async def _json(c, method, url, **kw):
    r = await c.request(method, url, **kw)
    return r.status_code, r.json() if r.content else None


async def _setup(c, email="fintrack.reader@example.com"):
    await login(c, email=email)


def _money(v):
    return Decimal(str(v))


class TestAccounts:
    async def test_account_crud_archive_restore_and_balance(self, c, user, db):
        await _setup(c)
        r = await c.post(
            "/accounts",
            json={
                "name": "Main",
                "account_type": "BANK",
                "opening_balance": "10000.00",
                "currency": "INR",
                "description": "Primary",
            },
        )
        assert r.status_code == 201
        acc = r.json()
        assert acc["name"] == "Main"
        assert acc["current_balance"] == "10000.00"
        assert acc["description"] == "Primary"

        r = await c.get("/accounts")
        assert r.status_code == 200
        assert len(r.json()) == 1

        r = await c.patch(f"/accounts/{acc['id']}", json={"name": "Main Bank"})
        assert r.status_code == 200
        assert r.json()["name"] == "Main Bank"

        r = await c.post(f"/accounts/{acc['id']}/archive")
        assert r.status_code == 200
        assert r.json()["is_active"] is False

        r = await c.post(f"/accounts/{acc['id']}/restore")
        assert r.status_code == 200
        assert r.json()["is_active"] is True

    async def test_cross_user_account_access_is_hidden(self, c, user, other):
        await _setup(c, other)
        r = await c.post(
            "/accounts",
            json={
                "name": "Other",
                "account_type": "CASH",
                "opening_balance": "50.00",
                "currency": "INR",
            },
        )
        other_id = r.json()["id"]

        await login(c, email=user)
        r = await c.get(f"/accounts/{other_id}")
        assert r.status_code == 404


class TestCategories:
    async def test_create_update_archive_custom_category(self, c, user):
        await _setup(c)
        r = await c.post(
            "/categories", json={"name": "Freelance", "category_type": "INCOME", "color": "#22c55e"}
        )
        assert r.status_code == 201
        cat = r.json()
        assert cat["is_default"] is False

        r = await c.patch(f"/categories/{cat['id']}", json={"name": "Freelance Work"})
        assert r.status_code == 200
        assert r.json()["name"] == "Freelance Work"

        r = await c.post(f"/categories/{cat['id']}/archive")
        assert r.status_code == 200
        assert r.json()["is_active"] is False

    async def test_default_category_cannot_be_modified(self, c, user, engine):
        # seed defaults into this test DB
        import os
        import subprocess
        import sys

        env = os.environ.copy()
        env["DATABASE_URL"] = str(engine.url)
        subprocess.run([sys.executable, "-m", "app.db.seed"], env=env, check=True, cwd=".")  # noqa: ASYNC221
        await _setup(c)
        cats = (await c.get("/categories", params={"kind": "INCOME"})).json()
        default = next(x for x in cats if x["is_default"])
        r = await c.patch(f"/categories/{default['id']}", json={"name": "Nope"})
        assert r.status_code == 403

    async def test_duplicate_custom_name_rejected(self, c, user):
        await _setup(c)
        payload = {"name": "Side Hustle", "category_type": "INCOME"}
        assert (await c.post("/categories", json=payload)).status_code == 201
        r = await c.post("/categories", json=payload)
        assert r.status_code == 409


class TestTransactions:
    async def _seed(self, c, engine):
        await _setup(c)
        a = (
            await c.post(
                "/accounts",
                json={
                    "name": "Cash",
                    "account_type": "CASH",
                    "opening_balance": "10000.00",
                    "currency": "INR",
                },
            )
        ).json()
        income_cat = (
            await c.post("/categories", json={"name": "Salary", "category_type": "INCOME"})
        ).json()["id"]
        expense_cat = (
            await c.post("/categories", json={"name": "Food", "category_type": "EXPENSE"})
        ).json()["id"]
        return a, income_cat, expense_cat

    async def test_income_expense_void_and_summary(self, c, user, engine):
        a, income_cat, expense_cat = await self._seed(c, engine)
        r = await c.post(
            "/transactions",
            json={
                "account_id": a["id"],
                "category_id": income_cat,
                "transaction_type": "INCOME",
                "title": "Salary",
                "amount": "25000.00",
                "transaction_date": "2026-12-01",
                "payment_method": "NET_BANKING",
            },
        )
        assert r.status_code == 201
        _income = r.json()

        r = await c.post(
            "/transactions",
            json={
                "account_id": a["id"],
                "category_id": expense_cat,
                "transaction_type": "EXPENSE",
                "title": "Lunch",
                "amount": "8000.00",
                "transaction_date": "2026-12-02",
                "payment_method": "UPI",
            },
        )
        assert r.status_code == 201
        expense = r.json()

        summary = (await c.get("/finance/summary")).json()
        assert summary["total_income"] == "25000.00"
        assert summary["total_expenses"] == "8000.00"
        assert summary["net_savings"] == "17000.00"
        assert summary["savings_percentage"] == "68.00"

        # void expense
        r = await c.delete(f"/transactions/{expense['id']}")
        assert r.status_code == 200
        assert r.json()["is_void"] is True

        summary = (await c.get("/finance/summary")).json()
        assert summary["total_expenses"] == "0.00"

        account = (await c.get(f"/accounts/{a['id']}")).json()
        assert account["current_balance"] == "35000.00"

    async def test_insufficient_funds_rejected(self, c, user, engine):
        a, _, expense_cat = await self._seed(c, engine)
        r = await c.post(
            "/transactions",
            json={
                "account_id": a["id"],
                "category_id": expense_cat,
                "transaction_type": "EXPENSE",
                "title": "Too much",
                "amount": "99999.00",
                "transaction_date": "2026-12-02",
            },
        )
        assert r.status_code == 400
        assert "Insufficient" in r.json()["error"]["message"]

    async def test_cross_user_transaction_access_hidden(self, c, user, other, engine):
        a, income_cat, _ = await self._seed(c, engine)
        tx = (
            await c.post(
                "/transactions",
                json={
                    "account_id": a["id"],
                    "category_id": income_cat,
                    "transaction_type": "INCOME",
                    "title": "Salary",
                    "amount": "100.00",
                    "transaction_date": "2026-12-01",
                },
            )
        ).json()
        await login(c, email=other)
        r = await c.get(f"/transactions/{tx['id']}")
        assert r.status_code == 404

    async def test_search_filter_pagination(self, c, user, engine):
        a, income_cat, expense_cat = await self._seed(c, engine)
        for i in range(3):
            await c.post(
                "/transactions",
                json={
                    "account_id": a["id"],
                    "category_id": expense_cat,
                    "transaction_type": "EXPENSE",
                    "title": f"Coffee {i}",
                    "amount": "100.00",
                    "transaction_date": "2026-12-03",
                },
            )
        await c.post(
            "/transactions",
            json={
                "account_id": a["id"],
                "category_id": income_cat,
                "transaction_type": "INCOME",
                "title": "Bonus",
                "amount": "500.00",
                "transaction_date": "2026-12-04",
            },
        )
        r = await c.get(
            "/transactions", params={"search": "Coffee", "kind": "EXPENSE", "page_size": 2}
        )
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 3
        assert len(body["items"]) == 2
        assert body["pages"] == 2


class TestTransfers:
    async def test_transfer_updates_balances_and_idempotency(self, c, user):
        await _setup(c)
        a = (
            await c.post(
                "/accounts",
                json={
                    "name": "A",
                    "account_type": "BANK",
                    "opening_balance": "1000.00",
                    "currency": "INR",
                },
            )
        ).json()
        b = (
            await c.post(
                "/accounts",
                json={
                    "name": "B",
                    "account_type": "BANK",
                    "opening_balance": "200.00",
                    "currency": "INR",
                },
            )
        ).json()
        payload = {
            "source_account_id": a["id"],
            "destination_account_id": b["id"],
            "amount": "300.00",
            "transfer_date": "2026-12-05",
            "idempotency_key": "t-1",
        }
        r1 = await c.post("/transfers", json=payload)
        assert r1.status_code == 201
        r2 = await c.post("/transfers", json=payload)
        assert r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"]

        a2 = (await c.get(f"/accounts/{a['id']}")).json()
        b2 = (await c.get(f"/accounts/{b['id']}")).json()
        assert a2["current_balance"] == "700.00"
        assert b2["current_balance"] == "500.00"

        # transfer must not affect income/expense totals
        summary = (await c.get("/finance/summary")).json()
        assert summary["total_income"] == "0.00"
        assert summary["total_expenses"] == "0.00"

    async def test_cross_user_transfer_rejected(self, c, user, other):
        await _setup(c, other)
        other_acc = (
            await c.post(
                "/accounts",
                json={
                    "name": "Other",
                    "account_type": "CASH",
                    "opening_balance": "500.00",
                    "currency": "INR",
                },
            )
        ).json()
        await login(c, email=user)
        mine = (
            await c.post(
                "/accounts",
                json={
                    "name": "Mine",
                    "account_type": "CASH",
                    "opening_balance": "500.00",
                    "currency": "INR",
                },
            )
        ).json()
        r = await c.post(
            "/transfers",
            json={
                "source_account_id": mine["id"],
                "destination_account_id": other_acc["id"],
                "amount": "10.00",
                "transfer_date": "2026-12-05",
                "idempotency_key": "x",
            },
        )
        assert r.status_code == 404


class TestReceipts:
    async def test_upload_download_delete_and_validation(self, c, user, engine):
        await _setup(c)
        a = (
            await c.post(
                "/accounts",
                json={
                    "name": "Cash",
                    "account_type": "CASH",
                    "opening_balance": "1000.00",
                    "currency": "INR",
                },
            )
        ).json()
        cat_id = (
            await c.post("/categories", json={"name": "Bills", "category_type": "EXPENSE"})
        ).json()["id"]
        tx = (
            await c.post(
                "/transactions",
                json={
                    "account_id": a["id"],
                    "category_id": cat_id,
                    "transaction_type": "EXPENSE",
                    "title": "Bill",
                    "amount": "10.00",
                    "transaction_date": "2026-12-05",
                },
            )
        ).json()

        pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
        r = await c.post(
            f"/transactions/{tx['id']}/receipts",
            files={"file": ("bill.pdf", pdf, "application/pdf")},
        )
        assert r.status_code == 201
        receipt = r.json()
        assert receipt["content_type"] == "application/pdf"

        r = await c.get(f"/transactions/{tx['id']}/receipts")
        assert r.status_code == 200
        assert len(r.json()) == 1

        r = await c.get(f"/receipts/{receipt['id']}/download")
        assert r.status_code == 200
        assert r.content.startswith(b"%PDF-")

        r = await c.delete(f"/receipts/{receipt['id']}")
        assert r.status_code == 204

        bad = await c.post(
            f"/transactions/{tx['id']}/receipts",
            files={"file": ("bad.pdf", b"not a pdf", "application/pdf")},
        )
        assert bad.status_code == 400
