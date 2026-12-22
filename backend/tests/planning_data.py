"""Synthetic ledger for the disposable planning and browser benchmarks."""

from sqlalchemy import text


def sample_expenses(db, uid, bank, category, day):
    db.execute(
        text("""
            INSERT INTO transactions
            (user_id,account_id,category_id,transaction_type,title,transaction_date,amount)
            SELECT :uid,:bank,:cat,'EXPENSE','Sample '||n,:day-(n%30),0.25
            FROM generate_series(1,10000) n
        """),
        dict(uid=uid, bank=bank, cat=category, day=day),
    )
    db.execute(text("ANALYZE transactions"))
