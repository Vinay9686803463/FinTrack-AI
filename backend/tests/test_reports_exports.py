from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.models import Account, Budget, Category, Transaction, User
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


def _seed(
    engine,
    *,
    email=h.EMAIL,
    title="=SUM(A1:A2)",
    amount=Decimal("123.45"),
    transaction_date=date(2026, 1, 10),
):
    with Session(engine) as db, db.begin():
        user = db.query(User).filter(User.email == email).first() or h.get_user(db)
        account = Account(
            user_id=user.id,
            name="Bank",
            account_type="BANK",
            opening_balance=Decimal("1000.00"),
            currency="INR",
        )
        db.add(account)
        db.flush()
        cat = (
            db.query(Category)
            .filter(Category.user_id.is_(None), Category.category_type == "EXPENSE")
            .first()
        )
        if not cat:
            cat = Category(user_id=user.id, name="Food", category_type="EXPENSE")
            db.add(cat)
            db.flush()
        db.add(
            Transaction(
                user_id=user.id,
                account_id=account.id,
                category_id=cat.id,
                transaction_type="EXPENSE",
                title=title,
                amount=amount,
                transaction_date=transaction_date,
            )
        )
        return user.id


REPORTS = [
    "monthly",
    "annual",
    "custom",
    "statement",
    "income",
    "expenses",
    "categories",
    "accounts",
    "transactions",
    "cashflow",
    "budgets",
    "goals",
    "forecast",
    "anomalies",
    "savings",
    "commitments",
]


@pytest.mark.parametrize("report", REPORTS)
async def test_pdf_report_types_return_valid_pdf(app, engine, report):
    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        await h.login(c)
        params = f"report={report}&currency=INR"
        if report in {
            "monthly",
            "annual",
            "custom",
            "statement",
            "income",
            "expenses",
            "categories",
            "accounts",
            "transactions",
            "cashflow",
            "budgets",
            "goals",
            "forecast",
            "anomalies",
            "savings",
            "commitments",
        }:
            params += "&start_date=2026-01-01&end_date=2026-01-31"
        r = await c.get(f"reports/pdf?{params}")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        text = "\n".join(
            (page.extract_text() or "") for page in PdfReader(BytesIO(r.content)).pages
        )
        assert "FinTrack AI" in text
        assert "123.45" in text or report in {
            "budgets",
            "goals",
            "forecast",
            "anomalies",
            "savings",
            "commitments",
        }


async def test_csv_xlsx_pdf_exports_and_preview_consistency(app, engine):
    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        await h.login(c)

        csv = await c.get("exports/transactions")
        assert csv.status_code == 200
        assert "text/csv" in csv.headers["content-type"]
        assert "attachment;" in csv.headers.get("content-disposition", "")
        body = csv.text
        assert "title" in body.splitlines()[0]
        assert "'=SUM(A1:A2)" in body
        assert "123.45" in body

        xlsx = await c.get("exports-xlsx/transactions")
        assert xlsx.status_code == 200
        assert "spreadsheetml.sheet" in xlsx.headers["content-type"]
        assert "fintrack-transactions.xlsx" in xlsx.headers.get("content-disposition", "")
        wb = load_workbook(BytesIO(xlsx.content))
        ws = wb.active
        headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        assert "amount" in headers
        values = [cell.value for row in ws.iter_rows(min_row=2) for cell in row]
        assert "'=SUM(A1:A2)" in values
        assert "123.45" in values

        preview = await c.get(
            "reports/preview?report=monthly&start_date=2026-01-01&end_date=2026-01-31&currency=INR"
        )
        assert preview.status_code == 200
        data = preview.json()
        assert data["currency"] == "INR"
        assert data["totals"]["expenses"] == "123.45"
        assert any(t["title"] == "=SUM(A1:A2)" for t in data["transactions"])


async def test_report_preview_unauthorized_and_empty_state(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        denied = await c.get("reports/preview?report=monthly&currency=INR")
        assert denied.status_code in {401, 403}

        await h.login(c)
        ok = await c.get(
            "reports/preview?report=monthly&start_date=2026-01-01&end_date=2026-01-31&currency=INR"
        )
        assert ok.status_code == 200
        data = ok.json()
        assert (
            data["totals"]["transactions"] in {"0", "0.00", 0, None} or data["transactions"] == []
        )


async def test_partial_month_report_preview_with_projected_budget(app, engine):
    h.account(engine)
    today = date.today()
    user_id = _seed(
        engine,
        title="Current month spending",
        amount=Decimal("500.00"),
        transaction_date=today,
    )
    start = today.replace(day=1)
    if start.month == 12:
        end = date(start.year + 1, 1, 1) - date.resolution
    else:
        end = date(start.year, start.month + 1, 1) - date.resolution
    with Session(engine) as db, db.begin():
        transaction = (
            db.query(Transaction)
            .filter(Transaction.user_id == user_id, Transaction.title == "Current month spending")
            .one()
        )
        category = db.get(Category, transaction.category_id)
        db.add(
            Budget(
                user_id=user_id,
                name="Current month budget",
                category_id=category.id,
                amount=Decimal("100.00"),
                currency="INR",
                period_type="MONTHLY",
                start_date=start,
                end_date=end,
                alert_threshold=80,
            )
        )
    async with h.client(app) as c:
        await h.login(c)
        preview = await c.get(
            "reports/preview",
            params={
                "report": "monthly",
                "start_date": start,
                "end_date": today,
                "currency": "INR",
            },
        )
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["totals"]["expenses"] == "500.00"
    assert any(section["title"] == "Savings ideas" for section in payload["sections"])


async def test_export_owner_isolation(app, engine):
    h.account(engine)
    _seed(engine)
    # second user
    with Session(engine) as db, db.begin():
        other = User(
            email="other@example.com", full_name="Other", password_hash=h.get_user(db).password_hash
        )
        db.add(other)
        db.flush()
        acc = Account(
            user_id=other.id,
            name="Other Bank",
            account_type="BANK",
            opening_balance=Decimal("1.00"),
            currency="INR",
        )
        db.add(acc)
        db.flush()
        cat = Category(user_id=other.id, name="OtherCat", category_type="EXPENSE")
        db.add(cat)
        db.flush()
        db.add(
            Transaction(
                user_id=other.id,
                account_id=acc.id,
                category_id=cat.id,
                transaction_type="EXPENSE",
                title="SECRET-OTHER",
                amount=Decimal("999.99"),
                transaction_date=date(2026, 1, 10),
            )
        )
    async with h.client(app) as c:
        await h.login(c)
        csv = await c.get("exports/transactions")
        assert csv.status_code == 200
        assert "SECRET-OTHER" not in csv.text
        assert "=SUM(A1:A2)" in csv.text
        xlsx = await c.get("exports-xlsx/transactions")
        wb = load_workbook(BytesIO(xlsx.content))
        values = [str(cell.value) for row in wb.active.iter_rows(min_row=2) for cell in row]
        assert not any("SECRET-OTHER" in v for v in values)
        for kind in REPORTS:
            params = {
                "report": kind,
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
                "currency": "INR",
            }
            preview = await c.get("reports/preview", params=params)
            assert preview.status_code == 200
            assert "SECRET-OTHER" not in preview.text
            assert preview.json()["totals"]["expenses"] == "123.45"
            assert preview.json()["sections"]
            pdf = await c.get("reports/pdf", params=params)
            assert pdf.status_code == 200
            assert (
                pdf.headers["content-disposition"] == f'attachment; filename="fintrack-{kind}.pdf"'
            )
            text = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
            assert "SECRET-OTHER" not in text and "123.45" in text


@pytest.mark.parametrize("extension,route", [("csv", "exports"), ("xlsx", "exports-xlsx")])
async def test_tabular_download_contract(app, engine, extension, route):
    import csv
    from io import StringIO

    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        assert (await c.get(f"{route}/transactions")).status_code in (401, 403)
        assert (await c.get("reports/pdf")).status_code in (401, 403)
        await h.login(c)
        for kind in ("transactions", "income", "expenses", "subscriptions", "bills", "occurrences"):
            for start in ("2026-01-10", "2026-01-11"):
                r = await c.get(f"{route}/{kind}?currency=INR&date_from={start}&date_to=2026-01-31")
                assert r.status_code == 200
                assert (
                    r.headers["content-disposition"]
                    == f'attachment; filename="fintrack-{kind}.{extension}"'
                )
                if extension == "csv":
                    assert r.headers["content-type"].startswith("text/csv")
                    table = list(csv.reader(StringIO(r.content.decode("utf-8-sig"))))
                else:
                    assert (
                        r.headers["content-type"]
                        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                    table = list(load_workbook(BytesIO(r.content)).active.values)
                header, *rows = table
                assert "currency" in header and "amount" in header
                if kind in {"transactions", "expenses"} and start == "2026-01-10":
                    assert len(rows) == 1
                    record = dict(zip(header, rows[0], strict=True))
                    assert record["currency"] == "INR"
                    assert Decimal(record["amount"]) == Decimal("123.45")
                    assert record["title"] == "'=SUM(A1:A2)"
                else:
                    assert not rows
