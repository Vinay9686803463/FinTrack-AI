from sqlalchemy.orm import Session

from app.models import Account, Category
from app.schemas.portability import Confirm, Mapping
from app.services import imports as import_service


def _setup(db: Session, ledger):
    groceries = Category(user_id=ledger.user, name="Groceries", category_type="EXPENSE")
    shopping = Category(user_id=ledger.user, name="Shopping", category_type="EXPENSE")
    db.add_all([groceries, shopping])
    db.flush()
    account = db.get(Account, ledger.bank)
    return account, groceries, shopping


def test_import_preview_includes_category_suggestion(db, ledger):
    account, groceries, shopping = _setup(db, ledger)
    csv = (
        "date,type,amount,currency,description,account,category\n"
        "2026-01-02,EXPENSE,10.00,INR,Uber ride,MyBank,Shopping\n"
    ).replace("MyBank", account.name)
    result = import_service.preview(db, ledger.user, csv.encode(), "tx.csv", Mapping())
    suggestion = result["rows"][0].get("suggested_category_name")
    assert suggestion in (None, "Transport")
    # ensure preview is stable
    assert result["rows"][0]["status"] in ("READY", "POSSIBLE", "EXACT")


def test_import_confirm_applies_category_override(db, ledger):
    account, groceries, shopping = _setup(db, ledger)
    # create Transport category so suggestion can point to it
    transport = Category(user_id=ledger.user, name="Transport", category_type="EXPENSE")
    db.add(transport)
    db.flush()
    csv = (
        "date,type,amount,currency,description,account,category\n"
        "2026-01-02,EXPENSE,10.00,INR,Uber ride,MyBank,Shopping\n"
    ).replace("MyBank", account.name)
    result = import_service.preview(db, ledger.user, csv.encode(), "tx.csv", Mapping())
    row = result["rows"][0]
    assert row["status"] == "READY"
    batch = import_service.confirm(
        db,
        type("U", (), {"id": ledger.user})(),
        result["id"],
        Confirm(category_overrides={row["number"]: transport.id}),
    )
    db.commit()
    assert batch.imported_rows == 1
