from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.models import Account, Category, Transaction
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


def _seed(engine):
    with Session(engine) as db, db.begin():
        user = h.get_user(db)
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
                title="=SUM(A1:A2)",
                amount=Decimal("123.45"),
                transaction_date=date(2026, 1, 10),
            )
        )


async def test_csv_xlsx_pdf_exports_and_preview(app, engine):
    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        await h.login(c)

        csv = await c.get("exports/transactions")
        assert csv.status_code == 200
        assert csv.headers["content-type"].startswith("text/csv")
        body = csv.text
        assert "title" in body.splitlines()[0]
        assert "'=SUM(A1:A2)" in body
        assert "123.45" in body

        xlsx = await c.get("exports-xlsx/transactions")
        assert xlsx.status_code == 200
        wb = load_workbook(BytesIO(xlsx.content))
        ws = wb.active
        headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        assert "amount" in headers
        values = [cell.value for row in ws.iter_rows(min_row=2) for cell in row]
        assert "'=SUM(A1:A2)" in values
        assert "123.45" in values

        pdf = await c.get(
            "reports/pdf?report=monthly&start_date=2026-01-01&end_date=2026-01-31&currency=INR"
        )
        assert pdf.status_code == 200
        assert pdf.headers["content-type"].startswith("application/pdf")
        text = "\n".join(
            (page.extract_text() or "") for page in PdfReader(BytesIO(pdf.content)).pages
        )
        assert "FinTrack AI" in text
        assert "123.45" in text

        preview = await c.get(
            "reports/preview?report=monthly&start_date=2026-01-01&end_date=2026-01-31&currency=INR"
        )
        assert preview.status_code == 200
        data = preview.json()
        assert data["currency"] == "INR"
        assert data["totals"]["expenses"] == "123.45"
        assert any(t["title"] == "=SUM(A1:A2)" for t in data["transactions"])
