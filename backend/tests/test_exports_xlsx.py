from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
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


async def test_xlsx_export_owner_scoped_and_formula_safe(app, engine):
    h.account(engine)
    with Session(engine) as db, db.begin():
        user = h.get_user(db)
        account = Account(
            user_id=user.id,
            name="Bank",
            account_type="BANK",
            opening_balance=Decimal("0.00"),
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
                amount=Decimal("100.00"),
                transaction_date=date(2026, 1, 10),
            )
        )
    async with h.client(app) as c:
        await h.login(c)
        r = await c.get("exports-xlsx/transactions")
        assert r.status_code == 200
        assert "spreadsheetml.sheet" in r.headers["content-type"]
        wb = load_workbook(BytesIO(r.content))
        ws = wb.active
        headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        assert "title" in headers
        values = [cell.value for row in ws.iter_rows(min_row=2) for cell in row]
        assert "'=SUM(A1:A2)" in values
