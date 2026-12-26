import pytest
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy.orm import Session
from app.models import Account, Category, Transaction, User
from app.services import anomaly_detection as ad
from tests import auth_helpers as h

pytestmark = pytest.mark.anyio
@pytest.fixture
def anyio_backend(): return 'asyncio'
@pytest.fixture
def app(engine):
    app = h.test_app(engine); yield app; app.state.database.dispose()

def daysAgo(days):
    return date.today() - timedelta(days=days)

def _seed(engine):
    with Session(engine) as db, db.begin():
        user = h.get_user(db)
        account = Account(user_id=user.id, name='Bank', account_type='BANK', opening_balance=Decimal('50000.00'), currency='INR')
        db.add(account); db.flush()
        expense = db.query(Category).filter(Category.user_id==user.id, Category.category_type=='EXPENSE').first()
        if not expense:
            expense = Category(user_id=user.id, name='Food', category_type='EXPENSE')
            db.add(expense); db.flush()
        for days in [180,150,120,90,60,30]:
            db.add(Transaction(user_id=user.id, account_id=account.id, category_id=expense.id, transaction_type='EXPENSE', title='Regular', amount=Decimal('100.00'), transaction_date=daysAgo(days)))
        db.add(Transaction(user_id=user.id, account_id=account.id, category_id=expense.id, transaction_type='EXPENSE', title='Laptop spike', amount=Decimal('9000.00'), transaction_date=daysAgo(2)))
        db.flush()

async def test_repro(app, engine):
    h.account(engine)
    _seed(engine)
    async with h.client(app) as c:
        await h.login(c)
        r = await c.get('anomaly/user?currency=INR')
        print(r.status_code, r.json())
        assert r.json()['total_count'] >= 1
