from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.dependencies import DB, Verified, csrf
from app.models import Account
from app.repositories import finance_repository as repo
from app.schemas.finance import AccountCreate, AccountResponse, AccountUpdate
from app.services import finance_service as finance
from app.services import financial_calculations as calc

router = APIRouter(prefix="/accounts", tags=["Accounts"], dependencies=[Depends(csrf)])


def _payload(db: DB, user_id, account):
    return finance.account_payload(account, calc.current_account_balance(db, user_id, account.id))


@router.get("", response_model=list[AccountResponse])
def list_accounts(user: Verified, db: DB):
    return finance.list_accounts(db, user.id)


@router.post("", response_model=AccountResponse, status_code=201)
def create_account(data: AccountCreate, user: Verified, db: DB):
    account = finance.create_account(db, user, data)
    db.commit()
    db.refresh(account)
    return _payload(db, user.id, account)


@router.get("/{account_id}", response_model=AccountResponse)
def get_account(account_id: UUID, user: Verified, db: DB):
    account = repo.record(db, Account, user.id, account_id)
    return _payload(db, user.id, account)


@router.patch("/{account_id}", response_model=AccountResponse)
def update_account(account_id: UUID, data: AccountUpdate, user: Verified, db: DB):
    account = finance.update_account(db, user, account_id, data)
    db.commit()
    db.refresh(account)
    return _payload(db, user.id, account)


@router.post("/{account_id}/archive", response_model=AccountResponse)
def archive_account(account_id: UUID, user: Verified, db: DB):
    account = finance.set_account_status(db, user, account_id, active=False)
    db.commit()
    db.refresh(account)
    return _payload(db, user.id, account)


@router.post("/{account_id}/restore", response_model=AccountResponse)
def restore_account(account_id: UUID, user: Verified, db: DB):
    account = finance.set_account_status(db, user, account_id, active=True)
    db.commit()
    db.refresh(account)
    return _payload(db, user.id, account)
