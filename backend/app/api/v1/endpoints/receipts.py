from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import Response

from app.api.dependencies import DB, Verified, csrf
from app.schemas.finance import ReceiptResponse
from app.services import finance_service as finance
from app.services.receipt_storage import MAX_RECEIPT_BYTES

router = APIRouter(tags=["Receipts"], dependencies=[Depends(csrf)])


@router.post(
    "/transactions/{transaction_id}/receipts",
    response_model=ReceiptResponse,
    status_code=201,
)
def upload_receipt(
    transaction_id: UUID,
    request: Request,
    user: Verified,
    db: DB,
    file: Annotated[UploadFile, File(...)],
):
    request.app.state.limiter.take("receipt", str(user.id), 30, 60)
    data = file.file.read(MAX_RECEIPT_BYTES + 1)
    receipt = finance.attach_receipt(
        db,
        user,
        transaction_id,
        content_type=file.content_type,
        filename=file.filename or "receipt",
        data=data,
        storage=request.app.state.receipts,
    )
    return finance.receipt_payload(receipt)


@router.get("/transactions/{transaction_id}/receipts", response_model=list[ReceiptResponse])
def list_receipts(transaction_id: UUID, user: Verified, db: DB):
    return finance.list_receipts(db, user.id, transaction_id)


@router.get(
    "/receipts/{receipt_id}/download",
    response_class=Response,
    responses={200: {"description": "Private PDF, JPEG, PNG or WebP attachment"}},
)
def download_receipt(receipt_id: UUID, request: Request, user: Verified, db: DB):
    receipt, data = finance.read_receipt(db, user.id, receipt_id, request.app.state.receipts)
    name = quote(receipt.original_filename, safe="")
    return Response(
        content=data,
        media_type=receipt.content_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"},
    )


@router.delete("/receipts/{receipt_id}", status_code=204)
def delete_receipt(receipt_id: UUID, request: Request, user: Verified, db: DB):
    finance.remove_receipt(db, user, receipt_id, request.app.state.receipts)
    return Response(status_code=204)
