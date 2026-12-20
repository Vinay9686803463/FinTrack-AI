from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DB, Verified, csrf
from app.repositories import finance_repository as repo
from app.schemas.finance import Page, TransferCreate, TransferResponse
from app.services import finance_service as finance

router = APIRouter(prefix="/transfers", tags=["Transfers"], dependencies=[Depends(csrf)])


def _payload(db: DB, user_id, transfer):
    return finance.transfer_payloads(db, user_id, [transfer])[0]


@router.get("", response_model=Page[TransferResponse])
def list_transfers(
    user: Verified,
    db: DB,
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return finance.list_transfers(db, user.id, page=page, page_size=page_size)


@router.post("", response_model=TransferResponse, status_code=201)
def create_transfer(data: TransferCreate, user: Verified, db: DB):
    transfer = finance.create_transfer(db, user, data)
    db.commit()
    db.refresh(transfer)
    return _payload(db, user.id, transfer)


@router.get("/{transfer_id}", response_model=TransferResponse)
def get_transfer(transfer_id: UUID, user: Verified, db: DB):
    transfer = repo.transfer_for(db, user.id, transfer_id)
    return _payload(db, user.id, transfer)


@router.post("/{transfer_id}/reverse", response_model=TransferResponse, status_code=201)
def reverse_transfer(transfer_id: UUID, user: Verified, db: DB):
    transfer = finance.reverse_transfer(db, user, transfer_id)
    db.commit()
    db.refresh(transfer)
    return _payload(db, user.id, transfer)
