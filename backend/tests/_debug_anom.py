from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy.orm import Session
from app.models import Account, Category, Transaction, User
from app.services import anomaly_detection as ad

def test_debug(db, ledger):
    # replicate seed
    for month in range(6, 0, -1):
        day = date(2026, 12, 26).replace(day=1) - timedelta(days=month*30)
        # simpler: use fixed dates
    # use same dates as e2e
    from datetime import datetime
    def monthDate(monthsBack, day=10):
        now = datetime(2026,12,26)
        # mimic JS Date.UTC
        month = now.month - monthsBack
        year = now.year
        while month <= 0:
            month += 12
            year -= 1
        return date(year, month, day)
    for i in range(6,0,-1):
        t = Transaction(user_id=ledger.user, account_id=ledger.bank, category_id=ledger.expense, transaction_type='EXPENSE', title='Regular', amount=Decimal('100.00'), transaction_date=monthDate(i,10))
        db.add(t)
    spike = Transaction(user_id=ledger.user, account_id=ledger.bank, category_id=ledger.expense, transaction_type='EXPENSE', title='Laptop spike', amount=Decimal('9000.00'), transaction_date=monthDate(0,10))
    db.add(spike)
    db.flush()
    found = ad.detect_large_expense(db, ledger.user, 'INR')
    print('FOUND', len(found), [(f.title, f.amount) for f in found])
    assert len(found) >= 1
