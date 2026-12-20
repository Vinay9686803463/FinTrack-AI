from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DB, Verified, csrf
from app.models import Category, Transaction
from app.repositories import finance_repository as repo
from app.schemas.finance import (
    History,
    Money,
    TransactionCreate,
    TransactionResponse,
    TransactionUpdate,
)
from app.services import finance_service as finance

router = APIRouter(prefix="/transactions", tags=["Transactions"], dependencies=[Depends(csrf)])


def _payload(db: DB, transaction: Transaction) -> dict:
    account = transaction.account
    category = transaction.category
    if account is None or category is None:
        # fallback for fresh objects
        from app.models import Account

        account = db.get(Account, transaction.account_id)
        category = db.get(Category, transaction.category_id)
    return finance.transaction_payload(transaction, account.name, category.name)


@router.get("", response_model=History)
def list_transactions(
    user: Verified,
    db: DB,
    search: Annotated[str | None, Query(max_length=100)] = None,
    kind: Annotated[str | None, Query(pattern="^(INCOME|EXPENSE|TRANSFER)$")] = None,
    currency: Annotated[str | None, Query(pattern="^[A-Z]{3}$")] = None,
    category_id: UUID | None = None,
    account_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Annotated[Money | None, Query(ge=0)] = None,
    max_amount: Annotated[Money | None, Query(ge=0)] = None,
    include_void: bool = False,
    include_transfers: bool = False,
    sort: Annotated[str, Query(pattern="^(date|amount|title|created)$")] = "date",
    order: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return finance.list_transactions(
        db,
        user.id,
        search=search,
        kind=kind,
        category_id=category_id,
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        min_amount=min_amount,
        max_amount=max_amount,
        include_void=include_void,
        include_transfers=include_transfers,
        currency=currency,
        sort=sort,
        order=order,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=TransactionResponse, status_code=201)
def create_transaction(data: TransactionCreate, user: Verified, db: DB):
    entry = finance.create_transaction(db, user, data)
    db.commit()
    db.refresh(entry)
    return _payload(db, entry)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(transaction_id: UUID, user: Verified, db: DB):
    row = db.execute(
        repo.transaction_query(user.id).where(Transaction.id == transaction_id)
    ).first()
    if row is None:
        from app.repositories.finance_repository import NotFound

        raise NotFound("Transaction not found")
    return finance.transaction_payload(row[0], row[1], row[2])


@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction(transaction_id: UUID, data: TransactionUpdate, user: Verified, db: DB):
    entry = finance.update_transaction(db, user, transaction_id, data)
    db.commit()
    db.refresh(entry)
    return _payload(db, entry)


@router.delete("/{transaction_id}", response_model=TransactionResponse)
def void_transaction(transaction_id: UUID, user: Verified, db: DB):
    entry = finance.void_transaction(db, user, transaction_id)
    db.commit()
    db.refresh(entry)
    return _payload(db, entry)
