from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.seed import seed_categories
from app.models import Transaction
from app.services import schedules
from app.services.finance_service import local_date
from tests import auth_helpers as auth

TODAY = local_date("Asia/Kolkata")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def workspace(engine):
    with Session(engine) as db, db.begin():
        seed_categories(db)
    uid = auth.account(engine)
    app = auth.test_app(engine)
    async with auth.client(app) as c:
        await auth.login(c)
        cats = {row["name"]: row["id"] for row in (await c.get("categories")).json()}
        bank = (
            await c.post(
                "accounts", json=dict(name="Bank", account_type="BANK", opening_balance="10000")
            )
        ).json()["id"]
        wallet = (await c.post("accounts", json=dict(name="Wallet", account_type="WALLET"))).json()[
            "id"
        ]
        yield SimpleNamespace(
            c=c, bank=bank, wallet=wallet, cats=cats, uid=uid, app=app, engine=engine
        )


def salary(w, **changes):
    return (
        dict(
            title="Monthly pay",
            transaction_type="INCOME",
            account_id=w.bank,
            category_id=w.cats["Salary"],
            amount="5000",
            start_date=str(TODAY),
            frequency="MONTHLY",
        )
        | changes
    )


def subscription(w, **changes):
    return (
        dict(
            name="Stream",
            account_id=w.bank,
            category_id=w.cats["Subscriptions"],
            amount="500",
            start_date=str(TODAY),
            next_renewal_date=str(TODAY),
            billing_cycle="MONTHLY",
        )
        | changes
    )


@pytest.mark.parametrize(
    ("cycle", "expected"),
    [
        ("DAILY", "2024-02-01"),
        ("WEEKLY", "2024-02-07"),
        ("BIWEEKLY", "2024-02-14"),
        ("MONTHLY", "2024-02-29"),
        ("QUARTERLY", "2024-04-30"),
        ("HALF_YEARLY", "2024-07-31"),
        ("YEARLY", "2025-01-31"),
    ],
)
def test_calendar(cycle, expected):
    start = date(2024, 1, 31)
    assert str(schedules.advance(start, start, cycle)) == expected
    assert schedules.advance(start, date(2024, 2, 29), "MONTHLY") == date(2024, 3, 31)
    assert schedules.advance(date(2024, 2, 29), date(2027, 2, 28), "YEARLY") == date(2028, 2, 29)
    assert schedules.advance(start, start, "WEEKLY", 3) == date(2024, 2, 21)


@pytest.mark.anyio
async def test_schedules(workspace):
    w = workspace
    c = w.c
    for invalid in [
        dict(amount=0.75),
        dict(interval_count=0),
        dict(end_date=str(TODAY - timedelta(days=1))),
    ]:
        assert (await c.post("recurring", json=salary(w, **invalid))).status_code == 422
    assert (await c.post("recurring", json=salary(w, currency="USD"))).status_code == 400
    rec = (await c.post("recurring", json=salary(w))).json()
    url = f"recurring/{rec['id']}"
    assert (await c.post(url + "/pause")).json()["status"] == "PAUSED"
    payload = {"scheduled_date": str(TODAY)}
    assert (await c.post(url + "/occurrences", json=payload)).status_code == 409
    assert (await c.post(url + "/resume")).json()["status"] == "ACTIVE"
    assert (await c.put(url, json=salary(w, title="Edited"))).json()["title"] == "Edited"
    assert len((await c.get(url + "/preview")).json()) == 6
    first = (await c.post(url + "/occurrences", json=payload)).json()
    assert first["status"] == "PROCESSED"
    assert (await c.post(url + "/occurrences", json=payload)).json() == first
    next_day = (await c.get(url + "/preview")).json()[0]
    assert (
        await c.post(url + "/occurrences", json={"scheduled_date": next_day, "skip": True})
    ).json()["status"] == "SKIPPED"
    assert (await c.post(url + "/cancel")).json()["status"] == "CANCELLED"
    assert (await c.get(url + "/occurrences")).json()["total"] == 2
    sub = (await c.post("subscriptions", json=subscription(w))).json()
    assert (await c.get("subscriptions/summary")).json()["INR"]["annual"] == "6000.00"
    assert (await c.get("recurring")).json()["total"] == 1
    assert (await c.get("finance/summary")).json()["total_expenses"] == "0.00"
    link = f"recurring/{sub['linked_recurring_transaction_id']}"
    assert (await c.post(link + "/occurrences", json=payload)).json()["transaction_id"]
    assert (await c.get("finance/summary")).json()["total_expenses"] == "500.00"
    assert (await c.post(link + "/pause")).is_success
    summary = (await c.get("subscriptions/summary")).json()["INR"]
    assert (
        summary["active"] == 0
        and summary["annual"] == "0.00"
        and summary["paid"] == {"Subscriptions": "500.00"}
    )
    assert (await c.post(link + "/cancel")).is_success


@pytest.mark.anyio
async def test_failure_and_racing_retries(workspace):
    w = workspace
    draft = salary(w, transaction_type="EXPENSE", category_id=w.cats["Rent"], amount="15000")
    key = (await w.c.post("recurring", json=draft)).json()["id"]
    url = f"recurring/{key}"
    error = (await w.c.post(url + "/occurrences", json={"scheduled_date": str(TODAY)})).json()
    assert error["status"] == "FAILED" and "funds" in error["error_message"]
    assert (await w.c.put(url, json=draft | dict(amount="500"))).is_success
    from uuid import UUID

    from app.models import User

    def run(_):
        with Session(w.engine) as db, db.begin():
            return schedules.process(db, db.get(User, w.uid), UUID(key), TODAY).transaction_id

    with ThreadPoolExecutor(2) as pool:
        assert len(set(pool.map(run, range(2)))) == 1
    with Session(w.engine) as db:
        assert db.scalar(select(func.sum(Transaction.amount))) == Decimal("500.00")


def bill(w, **changes):
    return (
        dict(
            title="Rent",
            account_id=w.bank,
            category_id=w.cats["Rent"],
            amount="1000",
            due_date=str(TODAY),
            bill_type="RENT",
        )
        | changes
    )


@pytest.mark.anyio
async def test_bills_and_notifications(workspace):
    w = workspace
    c = w.c
    b = (await c.post("bills", json=bill(w, frequency="MONTHLY"))).json()
    assert b["status"] == "DUE_TODAY"
    assert (await c.get(f"bills/calendar?month={TODAY}")).json() == {str(TODAY): 1}
    url = f"bills/{b['id']}"
    assert (await c.post("notifications/generate")).json()["updated"] == 1
    assert (await c.post("notifications/generate")).json()["updated"] == 0
    item = (await c.get("notifications?kind=BILL_REMINDER")).json()["items"][0]
    notification = f"notifications/{item['id']}"
    assert (await c.post(notification + "/read")).json()["is_read"]
    assert not (await c.post(notification + "/read?read=false")).json()["is_read"]
    assert (await c.post("notifications/read-all")).json()["updated"] >= 1
    assert (await c.delete(notification)).is_success
    assert (await c.post("notifications/generate")).json()["updated"] == 0
    paid = (await c.post(url + "/pay")).json()
    assert paid["status"] == "PAID" and paid["payment_transaction_id"]
    assert (await c.post(url + "/pay")).json() == paid
    assert (await c.delete(url)).status_code == 409
    assert (await c.get("bills")).json()["total"] == 2
    assert (await c.get("bills?status=UPCOMING")).json()["items"][0]["due_date"] == paid[
        "next_due_date"
    ]
    overdue = (
        await c.post("bills", json=bill(w, due_date=str(TODAY - timedelta(days=1)), amount="99999"))
    ).json()
    assert overdue["status"] == "OVERDUE"
    assert (await c.get("upcoming")).json()["overdue"] == 1
    assert (await c.post(f"bills/{overdue['id']}/pay")).status_code == 400
    assert (await c.get("finance/summary")).json()["net_worth"] == "9000.00"
    assert (await c.delete(f"bills/{overdue['id']}")).json()["status"] == "CANCELLED"


@pytest.mark.anyio
async def test_credit_repayment(workspace):
    w = workspace
    card = (
        await w.c.post(
            "accounts",
            json=dict(
                name="Card",
                account_type="CREDIT_CARD",
                credit_limit="2000",
                opening_balance="-1000",
            ),
        )
    ).json()
    data = bill(w, bill_type="CREDIT_CARD", category_id=None, destination_account_id=card["id"])
    key = (await w.c.post("bills", json=data)).json()["id"]
    paid = (await w.c.post(f"bills/{key}/pay")).json()
    assert paid["payment_transfer_id"] and not paid["payment_transaction_id"]
    summary = (await w.c.get("finance/summary")).json()
    assert summary["total_expenses"] == "0.00" and summary["net_worth"] == "9000.00"


@pytest.mark.anyio
async def test_scheduler(workspace):
    from app.scheduler import run

    w = workspace
    c = w.c
    await c.post(
        "recurring",
        json=salary(
            w,
            mode="AUTOMATIC",
            frequency="DAILY",
            start_date=str(TODAY - timedelta(days=2)),
            end_date=str(TODAY),
        ),
    )
    await c.post(
        "recurring",
        json=salary(
            w,
            mode="AUTOMATIC",
            transaction_type="EXPENSE",
            category_id=w.cats["Rent"],
            amount="99999",
        ),
    )
    await c.post(
        "subscriptions",
        json=subscription(
            w,
            trial_end_date=str(TODAY + timedelta(days=3)),
            next_renewal_date=str(TODAY + timedelta(days=7)),
        ),
    )
    assert run(w.app.state.database, 2)[:2] == [1, 1]
    assert run(w.app.state.database, 10)[:2] == [2, 1]
    assert run(w.app.state.database, 10) == [0, 1, 0]
    assert (await c.get("notifications?kind=RECURRING_FAILED")).json()["total"] == 1
    assert (await c.get("notifications?kind=SUBSCRIPTION_RENEWAL")).json()["total"] == 1
    assert (await c.get("finance/summary")).json()["total_income"] == "15000.00"
    assert (await c.put("notifications/preferences", json={"in_app_enabled": False})).is_success
    await c.post("bills", json=bill(w))
    assert (await c.post("notifications/generate")).json()["updated"] == 0


HEADER = "date,type,amount,currency,description,account,category,reference,tags\n"


def upload(text):
    return {"file": ("ledger.csv", text.encode("utf-8-sig"), "text/csv")}


@pytest.mark.anyio
async def test_import_preview_and_replay(workspace):
    import json

    c = workspace.c
    data = (
        HEADER.replace("date", "When")
        + f'\n{TODAY},INCOME,35.05,INR,"Work, fee",Old,Salary,ext,\n'
        + f'{TODAY},INCOME,35.05,INR,"work,  fee",Old,Salary,,\n'
        + f"{TODAY},INCOME,3.141,INR,Invalid,Old,Salary,,\n"
    )
    assert (await c.post("imports/preview", files=upload(data))).json()["missing"] == ["date"]

    async def review():
        mapping = json.dumps({"columns": {"date": "When"}, "accounts": {"Old": workspace.bank}})
        return (
            await c.post("imports/preview", files=upload(data), data={"mapping": mapping})
        ).json()

    result = await review()
    assert [r["status"] for r in result["rows"]] == ["READY", "POSSIBLE", "INVALID"]
    assert "draft" not in result["rows"][0]
    url = f"imports/{result['id']}"
    assert "INVALID" in (await c.get(url + "/errors")).text
    assert (await c.post(url + "/confirm", json={})).status_code == 400
    for _ in range(2):
        batch = (await c.post(url + "/confirm", json={"skip": [5], "import_possible": [4]})).json()
        assert batch["imported_rows"] == 2
    next_batch = await review()
    assert next_batch["seen_file"] and next_batch["rows"][0]["status"] == "EXACT"
    assert (await c.get("imports")).json()["total"] == 2
    assert (await c.get("finance/summary")).json()["total_income"] == "70.10"
    assert (await c.get("transactions?source=IMPORT")).json()["total"] == 2


@pytest.mark.anyio
async def test_bad_upload_and_rollback(workspace):
    c = workspace.c
    line = f"{TODAY},EXPENSE,1,INR,Test,Bank,Rent,,\n"
    for bad in [
        "no header",
        HEADER + '"unterminated',
        HEADER + line * 501,
        HEADER + "\x00",
        HEADER + "x" * 501,
        HEADER + "x" * 525000,
    ]:
        assert (await c.post("imports/preview", files=upload(bad))).status_code == 400
    for filename, raw in [("../evil.csv", b"a,b"), ("x.csv", b"\xff"), ("fake.pdf", b"a,b")]:
        assert (
            await c.post("imports/preview", files={"file": (filename, raw, "text/csv")})
        ).status_code == 400
    result = (
        await c.post(
            "imports/preview", files=upload(HEADER + line + line.replace(",1,", ",10001,"))
        )
    ).json()
    assert (await c.post(f"imports/{result['id']}/confirm", json={})).status_code == 400
    assert (await c.get("finance/summary")).json()["total_expenses"] == "0.00"


def test_csv_safety():
    from app.services.exports import safe_cell

    for s in ["=1", "  +1", "\t@x", "-function", "@name"]:
        assert safe_cell(s) == "'" + s
    assert safe_cell(Decimal("-1.25")) == "-1.25"


@pytest.mark.anyio
async def test_reconciliation(workspace):
    import csv
    from io import BytesIO, StringIO

    from pypdf import PdfReader

    w = workspace
    c = w.c
    for flow, category, amount in [("INCOME", "Salary", "25000"), ("EXPENSE", "Rent", "8000")]:
        assert (
            await c.post(
                "transactions",
                json=dict(
                    transaction_type=flow,
                    account_id=w.bank,
                    category_id=w.cats[category],
                    transaction_date=str(TODAY),
                    amount=amount,
                    title=category,
                ),
            )
        ).is_success
    assert (
        await c.post(
            "transfers",
            json=dict(
                source_account_id=w.bank,
                destination_account_id=w.wallet,
                amount="5000",
                transfer_date=str(TODAY),
                idempotency_key=str(uuid4()),
            ),
        )
    ).is_success
    r = (await c.post("recurring", json=salary(w))).json()
    sub = (await c.post("subscriptions", json=subscription(w))).json()
    b = (await c.post("bills", json=bill(w))).json()
    assert {a["name"]: a["current_balance"] for a in (await c.get("accounts")).json()} == {
        "Bank": "22000.00",
        "Wallet": "5000.00",
    }
    for phase, values in enumerate(
        [
            ("25000.00", "8000.00", "27000.00", "17000.00", "68.00"),
            ("30000.00", "9500.00", "30500.00", "20500.00", "68.33"),
        ]
    ):
        if phase:
            for _ in range(2):
                for key in (r["id"], sub["linked_recurring_transaction_id"]):
                    assert (
                        await c.post(
                            f"recurring/{key}/occurrences", json={"scheduled_date": str(TODAY)}
                        )
                    ).is_success
                assert (await c.post(f"bills/{b['id']}/pay")).is_success
        with Session(w.engine) as db:
            assert db.scalar(select(func.count()).select_from(Transaction)) == (5 if phase else 2)
        for endpoint in ("analytics/dashboard", "analytics/overview", "finance/summary"):
            data = (await c.get(endpoint)).json()
            keys = (
                ("income", "expenses", "net_worth", "net_savings", "savings_rate")
                if "current" in data
                else (
                    "total_income",
                    "total_expenses",
                    "net_worth",
                    "net_savings",
                    "savings_percentage",
                )
            )
            assert tuple(data.get("current", data)[k] for k in keys) == values
        response = await c.get("exports/transactions?currency=INR")
        assert response.headers["cache-control"] == "no-store"
        rows = list(csv.DictReader(StringIO(response.content.decode("utf-8-sig"))))
        for i, flow in enumerate(("INCOME", "EXPENSE")):
            assert sum(Decimal(row["amount"]) for row in rows if row["type"] == flow) == Decimal(
                values[i]
            )
        pdf = await c.get("reports/pdf")
        assert pdf.headers["content-type"] == "application/pdf"
        text = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
        for value in values[:4]:
            assert f"₹{Decimal(value):,.2f}" in text
        assert values[4] + "%" in text


def manual(w, **fields):
    return (
        dict(
            transaction_type="EXPENSE",
            title="Coffee",
            account_id=w.bank,
            category_id=w.cats["Rent"],
            transaction_date=str(TODAY),
            amount="10.50",
        )
        | fields
    )


@pytest.mark.anyio
async def test_duplicate_decisions(workspace):
    w = workspace
    data = manual(w, reference_number="invoice-1", idempotency_key=str(uuid4()))
    first = (await w.c.post("transactions", json=data)).json()
    assert (await w.c.post("transactions", json=data)).json()["id"] == first["id"]
    assert (
        await w.c.post(
            "transactions?confirm_duplicate=true", json=manual(w, reference_number="invoice-1")
        )
    ).status_code == 409
    possible = manual(w, title=" coffee ")
    assert (await w.c.post("transactions", json=possible)).json()["error"][
        "code"
    ] == "possible_duplicate"
    assert (await w.c.post("transactions?confirm_duplicate=true", json=possible)).status_code == 201


@pytest.mark.anyio
async def test_tag_bulk_and_filters(workspace):
    w = workspace
    c = w.c
    tag = (await c.post("tags", json=dict(name="Travel", color="#244291"))).json()["id"]
    assert (await c.post("tags", json={"name": "travel"})).status_code == 409
    assert (await c.patch("tags/" + tag, json={"name": "Train"})).json()["name"] == "Train"
    tx = (await c.post("transactions", json=manual(w))).json()["id"]
    tx2 = (await c.post("transactions", json=manual(w, title="Lunch"))).json()["id"]
    payload = dict(
        transaction_ids=[tx, tx2],
        tag_ids=[tag],
        action="add",
        request_key=str(uuid4()),
        confirm=True,
    )
    assert (await c.post("transactions/bulk", json=payload)).json() == dict(count=2, replay=False)
    assert (await c.post("transactions/bulk", json=payload)).json()["replay"]
    assert (
        await c.post("transactions/bulk", json=payload | dict(action="remove"))
    ).status_code == 409
    assert (await c.get("tags")).json()[0]["usage_count"] == 2
    assert (await c.get(f"transactions?tag_id={tag}&source=MANUAL&search=coffee")).json()["items"][
        0
    ]["tag_ids"] == [tag]
    assert "Train" in (await c.get(f"exports/transactions?selected={tx}&selected={tx2}")).text
    assert (await c.delete("tags/" + tag)).status_code == 409
    assert (await c.patch("tags/" + tag, json=dict(is_archived=True))).is_success
    assert (await c.put("tags/transaction/" + tx, json={"tag_ids": []})).json() == []
    assert (await c.put("tags/transaction/" + tx, json={"tag_ids": [tag]})).status_code == 400
    assert (
        await c.post(
            "transactions/bulk", json=payload | dict(action="remove", request_key=str(uuid4()))
        )
    ).is_success
    assert (await c.delete("tags/" + tag)).status_code == 204
    change = payload | dict(
        action="category", category_id=w.cats["Subscriptions"], tag_ids=[], request_key=str(uuid4())
    )
    assert (await c.post("transactions/bulk", json=change)).is_success
    assert (await c.get("transactions/" + tx)).json()["category_id"] == w.cats["Subscriptions"]
    void = payload | dict(action="void", tag_ids=[], request_key=str(uuid4()))
    assert (await c.post("transactions/bulk", json=void | dict(confirm=False))).status_code == 422
    assert (
        await c.post("transactions/bulk", json=void | dict(transaction_ids=[tx] * 101))
    ).status_code == 422
    assert (await c.post("transactions/bulk", json=void)).is_success
    assert (await c.get("transactions?void_only=true")).json()["total"] == 2
    assert (await c.get("finance/summary")).json()["total_expenses"] == "0.00"


@pytest.mark.anyio
async def test_bulk_rollback_and_transfer_exclusion(workspace):
    w = workspace
    c = w.c
    expense = (await c.post("transactions", json=manual(w))).json()["id"]
    income = (
        await c.post(
            "transactions", json=manual(w, transaction_type="INCOME", category_id=w.cats["Salary"])
        )
    ).json()["id"]
    transfer = (
        await c.post(
            "transfers",
            json=dict(
                source_account_id=w.bank,
                destination_account_id=w.wallet,
                amount="100",
                transfer_date=str(TODAY),
                idempotency_key=str(uuid4()),
            ),
        )
    ).json()["id"]
    payload = dict(
        transaction_ids=[expense, income],
        action="category",
        category_id=w.cats["Subscriptions"],
        request_key=str(uuid4()),
        confirm=True,
    )
    for invalid in [payload, payload | dict(transaction_ids=[expense, transfer])]:
        assert (await c.post("transactions/bulk", json=invalid)).status_code == 404
        assert (await c.get("transactions/" + expense)).json()["category_id"] == w.cats["Rent"]


@pytest.mark.anyio
async def test_workflow_isolation_and_csrf(workspace):
    w = workspace
    c = w.c
    victim = (await c.post("transactions", json=manual(w, title="Private-transaction"))).json()[
        "id"
    ]
    rec = (await c.post("recurring", json=salary(w))).json()["id"]
    sub = (await c.post("subscriptions", json=subscription(w))).json()["id"]
    key = (await c.post("bills", json=bill(w))).json()["id"]
    tag = (await c.post("tags", json=dict(name="Private"))).json()["id"]
    await c.post("notifications/generate")
    note = (await c.get("notifications")).json()["items"][0]["id"]
    csv = HEADER + f"{TODAY},EXPENSE,3.14,INR,Coffee,Bank,Rent,,\n"
    batch = (await c.post("imports/preview", files=upload(csv))).json()["id"]
    assert (
        await c.post("bills", headers={"Origin": "https://example.org"}, json=bill(w))
    ).status_code == 403
    assert (await c.post("recurring", json=salary(w, user_id=str(w.uid)))).status_code == 422
    email = "other@example.org"
    auth.account(w.engine, email=email)
    async with auth.client(w.app) as other:
        assert (await other.get("exports/transactions")).status_code == 401
        await auth.login(other, email=email)
        for url in (
            f"imports/{batch}/errors",
            f"recurring/{rec}/preview",
            f"tags/transaction/{victim}",
            f"transactions?tag_id={tag}",
            f"exports/transactions?selected={victim}",
            f"reports/pdf?account_id={w.bank}",
        ):
            assert (await other.get(url)).status_code == 404, url
        for url in (
            f"bills/{key}/pay",
            f"notifications/{note}/read",
            f"recurring/{rec}/pause",
            f"imports/{batch}/confirm",
        ):
            assert (await other.post(url, json={})).status_code == 404, url
        assert (await other.put("subscriptions/" + sub, json=subscription(w))).status_code == 404
        assert (await other.delete("tags/" + tag)).status_code == 404
        assert "Private-transaction" not in (await other.get("exports/transactions")).text
        assert (await other.get("notifications")).json()["total"] == 0
        assert (await other.get("imports")).json()["total"] == 0
        assert (await other.post("bills", json=bill(w))).status_code == 404
        assert (
            await other.post(
                "transactions/bulk",
                json=dict(
                    transaction_ids=[victim], action="void", request_key=str(uuid4()), confirm=True
                ),
            )
        ).status_code == 404


@pytest.mark.anyio
async def test_empty_and_multipage_pdf(workspace):
    from io import BytesIO

    from pypdf import PdfReader

    c = workspace.c
    previous = str(TODAY - timedelta(days=90))
    response = await c.get(f"reports/pdf?report=custom&start_date={previous}&end_date={previous}")
    text = PdfReader(BytesIO(response.content)).pages[0].extract_text()
    assert "Unavailable" in text and "No income" in text
    assert (await c.get("reports/pdf?report=custom")).status_code == 400
    rows = "".join(f"{TODAY},EXPENSE,1,INR,{'x' * 450}{i},Bank,Rent,,\n" for i in range(20))
    batch = (await c.post("imports/preview", files=upload(HEADER + rows))).json()
    assert (await c.post(f"imports/{batch['id']}/confirm", json={})).json()["imported_rows"] == 20
    response = await c.get("reports/pdf?report=transactions")
    pages = PdfReader(BytesIO(response.content)).pages
    assert len(pages) > 1 and "Page 2" in pages[1].extract_text()


@pytest.mark.anyio
async def test_large_workflow_budget(workspace):
    """Real HTTP serialization, SQL counts, bounded downloads and atomic batch cost."""
    from time import perf_counter

    from sqlalchemy import event, text

    w = workspace
    with Session(w.engine) as db, db.begin():
        db.execute(
            text("""
            INSERT INTO transactions
            (user_id,account_id,category_id,transaction_type,title,transaction_date,amount)
            SELECT :uid,:bank,:cat,'EXPENSE','Sample '||n,:day-(n%365),0.25
            FROM generate_series(1,10000) n
        """),
            dict(uid=w.uid, bank=w.bank, cat=w.cats["Rent"], day=TODAY),
        )
        db.execute(text("ANALYZE transactions"))
    statements = []
    event.listen(
        w.app.state.database.session_factory.kw["bind"],
        "before_cursor_execute",
        lambda *_: statements.append(1),
    )

    async def measure(label, request, budget):
        statements.clear()
        start = perf_counter()
        response = await request
        elapsed = (perf_counter() - start) * 1000
        print(
            label, len(statements), "SQL", len(response.content), "bytes", round(elapsed, 2), "ms"
        )
        assert response.is_success and len(statements) <= budget
        return response

    history = await measure(
        "history", w.c.get("transactions?search=Sample&include_transfers=true"), 6
    )
    assert history.json()["total"] == 10000 and len(history.json()["items"]) == 20
    export = await measure("CSV", w.c.get("exports/transactions"), 6)
    assert len(export.content.splitlines()) == 10001
    start = TODAY - timedelta(days=29)
    report = await measure(
        "PDF", w.c.get(f"reports/pdf?report=custom&start_date={start}&end_date={TODAY}"), 20
    )
    assert report.content.startswith(b"%PDF")
    assert (
        await w.c.get(f"reports/pdf?start_date={TODAY - timedelta(days=365)}&end_date={TODAY}")
    ).status_code == 400
    data = HEADER + "".join(
        f"{TODAY},EXPENSE,1.01,INR,Bus {i},Bank,Rent,n{i},\n" for i in range(500)
    )
    result = await measure("preview", w.c.post("imports/preview", files=upload(data)), 12)
    batch = result.json()["id"]
    outcome = await measure("confirm", w.c.post(f"imports/{batch}/confirm", json={}), 20)
    assert outcome.json()["imported_rows"] == 500
    assert (await w.c.get("exports/transactions")).status_code == 400
    assert (await w.c.get("finance/summary")).json()["net_worth"] == "6995.00"


@pytest.mark.anyio
async def test_local_dates_trial_and_automatic_subscription(workspace, monkeypatch):
    from datetime import UTC, datetime

    from app.models import UserSettings
    from app.scheduler import run
    from app.services import finance_service

    w = workspace
    with Session(w.engine) as db, db.begin():
        db.scalar(
            select(UserSettings).where(UserSettings.user_id == w.uid)
        ).timezone = "America/New_York"
    # UTC has rolled over; New York is still on the previous civil day.
    now = datetime(2024, 3, 10, 2, tzinfo=UTC)
    monkeypatch.setattr(finance_service, "local_date", lambda zone: local_date(zone, now))
    draft = subscription(
        w,
        start_date="2024-03-01",
        next_renewal_date="2024-03-10",
        trial_end_date="2024-03-10",
        mode="AUTOMATIC",
    )
    sub = (await w.c.post("subscriptions", json=draft)).json()
    assert sub["status"] == "TRIAL" and sub["mode"] == "AUTOMATIC"
    assert (await w.c.get("subscriptions/summary")).json() == {}
    assert run(w.app.state.database, 5)[0] == 0
    assert (
        await w.c.post(
            f"recurring/{sub['linked_recurring_transaction_id']}/occurrences",
            json={"scheduled_date": "2024-03-10"},
        )
    ).status_code == 400
    now = datetime(2024, 3, 10, 8, tzinfo=UTC)
    assert (await w.c.get("subscriptions?status=ACTIVE")).json()["total"] == 1
    assert run(w.app.state.database, 5)[0] == 1
    assert run(w.app.state.database, 5)[0] == 0
    updated = (
        await w.c.put(
            f"subscriptions/{sub['id']}",
            json=draft | dict(next_renewal_date="2024-04-10", mode="MANUAL", provider="New"),
        )
    ).json()
    assert updated["mode"] == "MANUAL" and updated["provider"] == "New"
    assert "2024-03-10" in (await w.c.get("exports/occurrences")).text
    assert (await w.c.get("finance/summary")).json()["total_expenses"] == "500.00"


@pytest.mark.anyio
async def test_concurrent_payments_and_confirmations(workspace):
    import asyncio

    w = workspace
    c = w.c
    key = (await c.post("bills", json=bill(w, frequency="MONTHLY", due_date="2024-01-31"))).json()[
        "id"
    ]
    first, second = await asyncio.gather(*(c.post(f"bills/{key}/pay") for _ in range(2)))
    assert first.json() == second.json() and first.json()["payment_transaction_id"]
    next_bill = (await c.get("bills?status=OVERDUE")).json()["items"][0]
    assert next_bill["due_date"] == "2024-02-29" and next_bill["next_due_date"] == "2024-03-31"
    assert (
        await c.delete("transactions/" + first.json()["payment_transaction_id"])
    ).status_code == 409
    await c.post("tags", json={"name": "Work"})
    data = HEADER + f"{TODAY},INCOME,2.50,INR,Extra,Bank,Salary,X-1,Work\n"
    pending = (await c.post("imports/preview", files=upload(data))).json()["id"]
    stale = (await c.post("imports/preview", files=upload(data))).json()["id"]
    results = await asyncio.gather(
        *(c.post(f"imports/{pending}/confirm", json={}) for _ in range(2))
    )
    assert [r.json()["imported_rows"] for r in results] == [1, 1]
    assert (await c.post(f"imports/{stale}/confirm", json={})).status_code == 409
    assert (await c.get("tags")).json()[0]["usage_count"] == 1
    assert "Work" in (await c.get("exports/income")).text
    assert (await c.get("finance/summary")).json()["net_worth"] == "9002.50"


@pytest.mark.anyio
async def test_multi_currency_and_archive_revalidation(workspace):
    w = workspace
    c = w.c
    usd = (
        await c.post("accounts", json=dict(name="Foreign", account_type="BANK", currency="USD"))
    ).json()["id"]
    await c.post("subscriptions", json=subscription(w))
    draft = subscription(w, account_id=usd, currency="USD", billing_cycle="YEARLY", amount="59.99")
    assert (await c.post("subscriptions", json=draft)).is_success
    costs = (await c.get("subscriptions/summary")).json()
    assert costs["USD"]["monthly"] == "5.00" and costs["INR"]["monthly"] == "500.00"
    assert (
        await c.post(
            "bills",
            json=bill(w, bill_type="TRANSFER", category_id=None, destination_account_id=usd),
        )
    ).status_code == 400
    assert (
        await c.post("subscriptions", json=draft | dict(amount="1000000000000.00"))
    ).status_code == 422
    rec = (await c.post("recurring", json=salary(w))).json()
    data = HEADER + f"{TODAY},INCOME,1.00,INR,Extra,Bank,Salary,,\n"
    pending = (await c.post("imports/preview", files=upload(data))).json()["id"]
    assert (await c.post(f"accounts/{w.bank}/archive")).is_success
    assert (await c.post(f"imports/{pending}/confirm", json={})).status_code == 400
    failed = await c.post(f"recurring/{rec['id']}/occurrences", json={"scheduled_date": str(TODAY)})
    assert failed.json()["status"] == "FAILED"
    assert (await c.get("finance/summary")).json()["total_income"] == "0.00"
    assert (await c.post("recurring", json=salary(w))).status_code == 400


@pytest.mark.anyio
async def test_expired_previews_and_private_download_limits(workspace):
    from datetime import UTC, datetime

    from app.models import ImportBatch
    from app.scheduler import run

    c = workspace.c
    data = HEADER + f"{TODAY},INCOME,0.25,INR,Extra,Bank,Salary,,\n"
    result = (await c.post("imports/preview", files=upload(data))).json()
    url = f"imports/{result['id']}/confirm"
    assert (await c.post(url, json={"amount": "1"})).status_code == 422
    with Session(workspace.engine) as db, db.begin():
        db.scalar(select(ImportBatch)).created_at = datetime.now(UTC) - timedelta(hours=25)
    assert (await c.post(url, json={})).status_code == 409
    run(workspace.app.state.database, 1)
    with Session(workspace.engine) as db:
        batch = db.scalar(select(ImportBatch))
        assert batch.preview is None and batch.status == "FAILED"
    assert (await c.post("imports/preview", files=upload("x" * 620000))).status_code == 413
    for _ in range(37):
        response = await c.get("imports/template")
        assert response.headers["cache-control"] == "no-store" and response.status_code == 200
    assert (await c.get("exports/transactions")).status_code == 429
