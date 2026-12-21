from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.models import Account, Category, Transaction, TransactionTagLink
from app.repositories import finance_repository as repo
from app.schemas.finance import (
    History,
    Money,
    TransactionCreate,
    TransactionResponse,
    TransactionUpdate,
)
from app.schemas.tags import Bulk, BulkResult
from app.services import duplicates, tag_service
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
    tag_id: UUID | None = None,
    source: Literal["IMPORT", "MANUAL", "RECURRING", "SUBSCRIPTION", "BILL"] | None = None,
    void_only: bool = False,
    sort: Annotated[str, Query(pattern="^(date|amount|title|created)$")] = "date",
    order: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    result = finance.list_transactions(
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
        tag_id=tag_id,
        source=source,
        void_only=void_only,
        currency=currency,
        sort=sort,
        order=order,
        page=page,
        page_size=page_size,
    )
    items = {row.id: dict(row, tag_ids=[]) for row in result["items"]}
    if items:
        for tx, tag in db.execute(
            select(TransactionTagLink.transaction_id, TransactionTagLink.tag_id)
            .where(
                TransactionTagLink.user_id == user.id, TransactionTagLink.transaction_id.in_(items)
            )
            .order_by(TransactionTagLink.tag_id)
        ):
            items[tx]["tag_ids"].append(tag)
    result["items"] = list(items.values())
    return result


@router.post("/bulk", response_model=BulkResult, dependencies=[Depends(workflow_limit)])
def bulk(data: Bulk, user: Verified, db: DB):
    result = tag_service.bulk(db, user, data)
    db.commit()
    return result


@router.post(
    "", response_model=TransactionResponse, status_code=201, dependencies=[Depends(workflow_limit)]
)
def create_transaction(
    data: TransactionCreate, user: Verified, db: DB, confirm_duplicate: bool = False
):
    account = repo.record(db, Account, user.id, data.account_id)
    duplicates.check_manual(db, user.id, data, account.currency, confirm_duplicate)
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


@router.patch(
    "/{transaction_id}", response_model=TransactionResponse, dependencies=[Depends(workflow_limit)]
)
def update_transaction(
    transaction_id: UUID,
    data: TransactionUpdate,
    user: Verified,
    db: DB,
    confirm_duplicate: bool = False,
):
    original = repo.record(db, Transaction, user.id, transaction_id, lock=True)
    draft = TransactionCreate.model_validate(original, from_attributes=True).model_copy(
        update=data.model_dump(exclude_unset=True)
    )
    account = repo.record(db, Account, user.id, draft.account_id)
    duplicates.check_manual(db, user.id, draft, account.currency, confirm_duplicate, original)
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
