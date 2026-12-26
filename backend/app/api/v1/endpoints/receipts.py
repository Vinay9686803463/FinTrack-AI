from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from app.api.dependencies import DB, Verified, csrf
from app.schemas.finance import ReceiptResponse
from app.schemas.receipts import ReceiptConfirmRequest, ReceiptReviewUpdate
from app.services import finance_service as finance
from app.services import receipt_service as receipts
from app.services.ai_service import AIUnavailable
from app.services.receipt_extraction import (
    GeminiReceiptExtractionProvider,
    MockReceiptExtractionProvider,
    ReceiptExtractionUnavailable,
)
from app.services.receipt_storage import MAX_RECEIPT_BYTES

router = APIRouter(tags=["Receipts"], dependencies=[Depends(csrf)])


def _provider(request: Request):
    # tests can inject app.state.receipt_extractor; default is mock (no external calls)
    return getattr(request.app.state, "receipt_extractor", MockReceiptExtractionProvider())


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


@router.post("/receipts/upload", status_code=201)
def upload_receipt_standalone(
    request: Request,
    user: Verified,
    db: DB,
    file: Annotated[UploadFile, File(...)],
    transaction_id: Annotated[UUID | None, Query()] = None,
):
    request.app.state.limiter.take("receipt", str(user.id), 30, 60)
    data = file.file.read(MAX_RECEIPT_BYTES + 1)
    receipt, duplicate = receipts.upload_receipt(
        db,
        user,
        transaction_id=transaction_id,
        content_type=file.content_type,
        filename=file.filename or "receipt",
        data=data,
        storage=request.app.state.receipts,
    )
    out = receipts.payload(receipt)
    out["duplicate"] = duplicate
    return out


@router.get("/receipts")
def list_my_receipts(user: Verified, db: DB):
    return receipts.list_receipts(db, user.id)


@router.get("/transactions/{transaction_id}/receipts", response_model=list[ReceiptResponse])
def list_receipts(transaction_id: UUID, user: Verified, db: DB):
    return finance.list_receipts(db, user.id, transaction_id)


@router.get("/receipts/{receipt_id}")
def get_receipt(receipt_id: UUID, user: Verified, db: DB):
    return receipts.payload(receipts.get_receipt(db, user.id, receipt_id))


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


@router.post("/receipts/{receipt_id}/extract")
def extract_receipt(
    receipt_id: UUID,
    request: Request,
    user: Verified,
    db: DB,
    use_ai: Annotated[bool, Query()] = False,
):
    if not use_ai and request.app.state.settings.app_env != "test":
        raise HTTPException(400, "Choose manual review or explicitly request AI extraction.")
    provider = _provider(request)
    injected = getattr(request.app.state, "receipt_extractor", None)
    if (
        injected is not None
        and provider.name == "mock"
        and request.app.state.settings.app_env != "test"
    ):
        raise HTTPException(503, "AI receipt extraction is unavailable.")
    if use_ai and isinstance(provider, MockReceiptExtractionProvider) and not injected:
        if not request.app.state.settings.gemini_api_key:
            raise HTTPException(503, "AI receipt extraction is unavailable.")
        provider = GeminiReceiptExtractionProvider(request.app.state.settings)
    try:
        receipt = receipts.extract_receipt(
            db,
            actor=user,
            receipt_id=receipt_id,
            storage=request.app.state.receipts,
            provider=provider,
            ai=getattr(request.app.state, "ai", None),
        )
    except (ReceiptExtractionUnavailable, AIUnavailable) as exc:
        status = 403 if "consent" in str(exc).lower() else 503
        raise HTTPException(status_code=status, detail=str(exc)) from None
    return receipts.payload(receipt)


@router.patch("/receipts/{receipt_id}/review")
def review_receipt(receipt_id: UUID, data: ReceiptReviewUpdate, user: Verified, db: DB):
    return receipts.payload(receipts.update_review(db, user, receipt_id, data))


@router.post("/receipts/{receipt_id}/confirm")
def confirm_receipt(receipt_id: UUID, data: ReceiptConfirmRequest, user: Verified, db: DB):
    return receipts.payload(receipts.confirm_receipt_transaction(db, user, receipt_id, data))


@router.delete("/receipts/{receipt_id}", status_code=204)
def delete_receipt(receipt_id: UUID, request: Request, user: Verified, db: DB):
    finance.remove_receipt(db, user, receipt_id, request.app.state.receipts)
    return Response(status_code=204)
