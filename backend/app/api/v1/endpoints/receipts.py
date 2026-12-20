from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import Response

from app.api.dependencies import DB, Verified, csrf
from app.schemas.finance import ReceiptResponse
from app.services import finance_service as finance

router = APIRouter(tags=["Receipts"], dependencies=[Depends(csrf)])


@router.post(
    "/transactions/{transaction_id}/receipts",
    response_model=ReceiptResponse,
    status_code=201,
)
async def upload_receipt(
    transaction_id: UUID,
    request: Request,
    user: Verified,
    db: DB,
    file: Annotated[UploadFile, File(...)],
):
    data = await file.read(5 * 1024 * 1024 + 1)
    receipt = finance.attach_receipt(
        db,
        user,
        transaction_id,
        content_type=file.content_type,
        filename=file.filename or "receipt",
        data=data,
        storage=request.app.state.receipts,
    )
    db.commit()
    db.refresh(receipt)
    return finance.receipt_payload(receipt)


@router.get("/transactions/{transaction_id}/receipts", response_model=list[ReceiptResponse])
def list_receipts(transaction_id: UUID, user: Verified, db: DB):
    return finance.list_receipts(db, user.id, transaction_id)


@router.get("/receipts/{receipt_id}/download")
def download_receipt(receipt_id: UUID, request: Request, user: Verified, db: DB):
    receipt, data = finance.read_receipt_any(db, user.id, receipt_id, request.app.state.receipts)
    name = receipt.original_filename.replace('"', "")
    return Response(
        content=data,
        media_type=receipt.content_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.delete("/receipts/{receipt_id}", status_code=204)
def delete_receipt(receipt_id: UUID, request: Request, user: Verified, db: DB):
    finance.remove_receipt_any(db, user, receipt_id, request.app.state.receipts)
    db.commit()
    return Response(status_code=204)
