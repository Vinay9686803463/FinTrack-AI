from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy.orm import Session

from app.db.seed import seed_categories
from app.services.finance_service import local_date
from app.services.receipt_storage import MAX_RECEIPT_BYTES
from tests.auth_helpers import account as make_user
from tests.auth_helpers import client as make_client
from tests.auth_helpers import login
from tests.auth_helpers import test_app as build_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine, tmp_path):
    with Session(engine) as db, db.begin():
        assert seed_categories(db) == 30
    return build_app(engine, receipt_storage_dir=tmp_path / "receipts")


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


async def _setup(c, email="fintrack.reader@example.com"):
    await login(c, email=email)


class TestAccounts:
    async def test_account_crud_archive_restore_and_balance(self, c, user):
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

    async def test_default_category_cannot_be_modified(self, c, user):
        await _setup(c)
        cats = (await c.get("/categories", params={"kind": "INCOME"})).json()
        assert len(cats) == 10
        assert len((await c.get("/categories", params={"kind": "EXPENSE"})).json()) == 20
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

        stream = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(200, 100)
        writer.write(stream)
        pdf = stream.getvalue()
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
        assert r.content.startswith(b"%PDF-") and r.content == pdf
        assert r.headers["cache-control"] == "no-store"

        r = await c.delete(f"/receipts/{receipt['id']}")
        assert r.status_code == 204

        bad = await c.post(
            f"/transactions/{tx['id']}/receipts",
            files={"file": ("bad.pdf", b"not a pdf", "application/pdf")},
        )
        assert bad.status_code == 400


@pytest.fixture
async def ledger_api(c, user):
    await login(c, email=user)
    bank = (
        await c.post(
            "accounts",
            json={"name": "Bank", "account_type": "SAVINGS", "opening_balance": "100.00"},
        )
    ).json()["id"]
    wallet = (await c.post("accounts", json={"name": "Wallet", "account_type": "WALLET"})).json()[
        "id"
    ]
    category = (
        await c.post("categories", json={"name": "Train", "category_type": "EXPENSE"})
    ).json()["id"]
    today = (await c.get("finance/settings")).json()["today"]
    entry = dict(
        account_id=bank,
        category_id=category,
        transaction_type="EXPENSE",
        title="Trip",
        amount="80.00",
        transaction_date=today,
        idempotency_key="trip",
    )
    transfer = dict(
        source_account_id=bank,
        destination_account_id=wallet,
        amount="100.00",
        transfer_date=today,
        idempotency_key="move",
    )
    return entry, transfer


async def test_exact_money_and_write_validation(c, ledger_api):
    entry, transfer = ledger_api
    for amount in ("0.00", "-15", "0.001", "100000000000000000", "NaN", True, 1.23):
        assert (await c.post("transactions", json=entry | {"amount": amount})).status_code == 422
        assert (await c.post("transfers", json=transfer | {"amount": amount})).status_code == 422
    for change in ({"user_id": str(uuid4())}, {"is_void": True}, {"current_balance": "200"}):
        assert (await c.post("transactions", json=entry | change)).status_code == 422
    assert (
        await c.post("transactions", json=entry | {"transaction_type": "INCOME"})
    ).status_code == 404
    assert (
        await c.post("transactions", json=entry, headers={"X-FinTrack-CSRF": "0"})
    ).status_code == 403
    assert (
        await c.patch(f"accounts/{entry['account_id']}", json={"name": None})
    ).status_code == 422
    assert (
        await c.patch(f"categories/{entry['category_id']}", json={"name": None})
    ).status_code == 422
    assert (await c.get("transactions?min_amount=1.001")).status_code == 422
    assert (await c.get("transactions?page_size=101")).status_code == 422
    assert (await c.get("transactions?sort=other")).status_code == 422
    assert (await c.get("transactions")).json()["total"] == 0


async def test_edit_replay_void_and_history(c, ledger_api):
    entry, _ = ledger_api
    original = (await c.post("transactions", json=entry)).json()
    matches = await c.get(
        "transactions",
        params={
            "account_id": entry["account_id"],
            "category_id": entry["category_id"],
            "kind": "EXPENSE",
            "search": "trip",
            "date_from": entry["transaction_date"],
            "date_to": entry["transaction_date"],
            "min_amount": "79.99",
            "max_amount": "80",
        },
    )
    assert matches.status_code == 200
    assert [item["id"] for item in matches.json()["items"]] == [original["id"]]
    assert (await c.post("transactions", json=entry)).json()["id"] == original["id"]
    assert (await c.post("transactions", json=entry | {"title": "New"})).status_code == 409
    path = "transactions/" + original["id"]
    assert (await c.patch(path, json={"amount": "100"})).status_code == 200
    assert (await c.patch(path, json={"amount": "100.01"})).status_code == 400
    assert (await c.patch(path, json={"amount": None})).status_code == 422
    assert (await c.get("finance/summary")).json()["net_worth"] == "0.00"
    for by, name in [("category", "Train"), ("account", "Bank")]:
        row = (await c.get("finance/breakdown", params={"group_by": by})).json()[0]
        assert (row["name"], row["amount"]) == (name, "100.00")
    assert (await c.get("finance/monthly-summary?months=1")).json()[0]["expenses"] == "100.00"
    voided = (await c.delete(path)).json()
    assert voided["is_void"] and voided["voided_at"]
    assert (await c.delete(path)).json()["voided_at"] == voided["voided_at"]
    assert (await c.patch(path, json={"title": "New"})).status_code == 409
    assert (await c.get("transactions")).json()["total"] == 0
    history = (await c.get("transactions?include_void=true")).json()
    assert history["items"][0]["is_void"] and history["totals"][0]["expenses"] == "0.00"
    assert (await c.get("finance/monthly-summary?months=1")).json()[0]["expenses"] == "0.00"
    assert (await c.get("finance/breakdown")).json() == []


async def test_credit_limit_currency_and_income_moves(c, ledger_api):
    entry, transfer = ledger_api
    card = dict(
        account_type="CREDIT_CARD",
        name="Card",
        currency="USD",
        opening_balance="-20",
        credit_limit="100",
    )
    card_id = (await c.post("accounts", json=card)).json()["id"]
    assert (await c.post("accounts", json=card | {"account_type": "BANK"})).status_code == 400
    charge = (await c.post("transactions", json=entry | {"account_id": card_id})).json()
    assert charge["currency"] == "USD"
    assert (await c.patch(f"accounts/{card_id}", json={"credit_limit": "99"})).status_code == 400
    assert (
        await c.patch(f"transactions/{charge['id']}", json={"account_id": entry["account_id"]})
    ).status_code == 400
    assert (
        await c.post("transfers", json=transfer | {"destination_account_id": card_id})
    ).status_code == 400
    assert (await c.get(f"accounts/{card_id}")).json()["available_balance"] == "0.00"
    usd = (await c.get("finance/summary?currency=USD")).json()
    assert (usd["total_liabilities"], usd["net_worth"], usd["savings_percentage"]) == (
        "100.00",
        "-100.00",
        "0.00",
    )
    assert (await c.get("finance/summary")).json()["transaction_count"] == 0
    salary = (await c.get("categories?kind=INCOME")).json()[0]
    income = (
        await c.post(
            "transactions",
            json=entry
            | {"category_id": salary["id"], "transaction_type": "INCOME", "idempotency_key": "pay"},
        )
    ).json()
    assert (await c.post("transfers", json=transfer | {"amount": "180"})).status_code == 201
    path = f"transactions/{income['id']}"
    for change in ({"amount": "79.99"}, {"account_id": transfer["destination_account_id"]}):
        assert (await c.patch(path, json=change)).status_code == 400
    assert (await c.delete(path)).status_code == 400
    assert (await c.get(path)).json()["amount"] == "80.00"


async def test_full_balance_replay_reversal_and_activity(c, ledger_api):
    entry, transfer = ledger_api
    first = (await c.post("transfers", json=transfer)).json()
    assert (await c.post("transfers", json=transfer)).json()["id"] == first["id"]
    assert (await c.post("transfers", json=transfer | {"amount": "30"})).status_code == 409
    assert (
        await c.post("transfers", json=transfer | {"idempotency_key": "other"})
    ).status_code == 400
    path = "transfers/" + first["id"] + "/reverse"
    reverse = (await c.post(path)).json()
    assert reverse["is_reversal"] and (await c.post(path)).json()["id"] == reverse["id"]
    assert (await c.post(f"transfers/{reverse['id']}/reverse")).status_code == 409
    assert (await c.post("transactions", json=entry)).status_code == 201
    history = (
        await c.get(
            "transactions",
            params={
                "include_transfers": True,
                "account_id": entry["account_id"],
                "page_size": 1,
                "min_amount": "80",
                "max_amount": "100",
                "sort": "amount",
                "order": "asc",
            },
        )
    ).json()
    assert history["total"] == history["pages"] == 3
    assert history["totals"] == [{"currency": "INR", "income": "0.00", "expenses": "80.00"}]
    assert history["items"][0]["amount"] == "80.00"
    assert (await c.get("transactions?kind=TRANSFER")).json()["total"] == 2
    assert (await c.get("transactions", params={"search": "%"})).json()["total"] == 0


async def test_receipt_decoder_and_cross_user_isolation(c, ledger_api, other, app):
    entry, transfer = ledger_api
    moved = (await c.post("transfers", json=transfer | {"amount": "5"})).json()
    tx = (await c.post("transactions", json=entry)).json()
    path = f"transactions/{tx['id']}/receipts"
    for fmt, ext in [("JPEG", "jpg"), ("WEBP", "webp"), ("PNG", "png")]:
        stream = BytesIO()
        Image.new("RGB", (12, 10)).save(stream, format=fmt)
        data = stream.getvalue()
        response = await c.post(path, files={"file": (f"मेरा.{ext}", data, f"image/{fmt.lower()}")})
        assert response.status_code == 201
        assert "storage_key" not in response.json()
        receipt = "receipts/" + response.json()["id"]
        assert (await c.get(receipt + "/download")).content == data
    for name, content, mime in [
        ("../bad.png", data, "image/png"),
        ("bad.exe", data, "image/png"),
        ("bad.png", data[:10], "image/png"),
        ("bad.jpg", data, "image/jpeg"),
        ("bad.pdf", b"%PDF-1.7\njunk\n%%EOF", "application/pdf"),
        ("bad.png", b"x" * (MAX_RECEIPT_BYTES + 1), "image/png"),
    ]:
        assert (await c.post(path, files={"file": (name, content, mime)})).status_code == 400
    assert len(list(app.state.receipts.root.rglob("*.*"))) == 3
    await login(c, email=other)
    for foreign in (
        path,
        receipt + "/download",
        f"transfers/{moved['id']}",
        f"categories/{entry['category_id']}",
        f"accounts/{entry['account_id']}",
    ):
        assert (await c.get(foreign)).status_code == 404
    assert (await c.delete(receipt)).status_code == 404
    assert (await c.post(path, files={"file": ("other.png", data, "image/png")})).status_code == 404
    assert (await c.post(f"transfers/{moved['id']}/reverse")).status_code == 404
    assert (await c.get("transactions?include_transfers=true")).json()["items"] == []


def test_kolkata_month_boundary():
    assert (
        local_date("Asia/Kolkata", datetime(2026, 12, 31, 18, 29, tzinfo=UTC)).isoformat()
        == "2026-12-31"
    )
    assert (
        local_date("Asia/Kolkata", datetime(2026, 12, 31, 18, 30, tzinfo=UTC)).isoformat()
        == "2027-01-01"
    )
