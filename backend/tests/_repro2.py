import pytest
from datetime import date, timedelta
from sqlalchemy.orm import Session
from app.models import Category, User
from tests import auth_helpers as h

pytestmark = pytest.mark.anyio
@pytest.fixture
def anyio_backend(): return 'asyncio'
@pytest.fixture
def app(engine):
    app = h.test_app(engine); yield app; app.state.database.dispose()

def daysAgo(days):
    return (date.today() - timedelta(days=days)).isoformat()

async def test_repro_api(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        # create account
        r = await c.post('accounts', json={'name':'Main','account_type':'BANK','opening_balance':'50000.00','currency':'INR'})
        assert r.status_code == 201, r.text
        account = r.json()
        cats = (await c.get('categories')).json()
        expense = next(x for x in cats if x['category_type']=='EXPENSE')
        for days in [180,150,120,90,60,30]:
            rr = await c.post('transactions', json={'account_id':account['id'],'category_id':expense['id'],'transaction_type':'EXPENSE','title':'Regular','amount':'100.00','transaction_date':daysAgo(days)})
            assert rr.status_code == 201, rr.text
        rr = await c.post('transactions', json={'account_id':account['id'],'category_id':expense['id'],'transaction_type':'EXPENSE','title':'Laptop spike','amount':'9000.00','transaction_date':daysAgo(2)})
        assert rr.status_code == 201, rr.text
        r = await c.get('anomaly/user?currency=INR')
        print(r.json())
        assert r.json()['total_count'] >= 1
