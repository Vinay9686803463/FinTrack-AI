from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.dependencies import DB, Verified, csrf
from app.models import Category, Transaction
from app.repositories import finance_repository as repo
from app.repositories.ownership import ResourceNotFound, require_owned
from app.schemas.categorization import (
    AcceptCategorizationRequest,
    BulkCategorizeRequest,
    CategorizePreviewRequest,
    CategorySuggestionOut,
    ConfirmCategories,
    MerchantPreferenceCreate,
    MerchantPreferenceOut,
)
from app.services import categorization_service as svc


def _to_out(suggestion: svc.Suggestion | None, transaction_id: UUID) -> CategorySuggestionOut:
    if suggestion is None:
        return CategorySuggestionOut(transaction_id=transaction_id)
    return CategorySuggestionOut(
        transaction_id=suggestion.transaction_id,
        category_id=suggestion.category_id,
        category_name=suggestion.category_name,
        confidence=suggestion.confidence,
        explanation=suggestion.explanation,
        source=suggestion.source,
    )


router = APIRouter(prefix="/ai", tags=["AI"], dependencies=[Depends(csrf)])


@router.get("/categorize", response_model=CategorySuggestionOut)
def categorize(
    transaction_id: UUID,
    db: DB,
    user: Verified,
    request: Request,
    ai_fallback: bool = Query(default=False),
):
    transaction = require_owned(db, Transaction, user.id, transaction_id)
    ai = request.app.state.ai if ai_fallback else None
    suggestion = svc.suggest_with_fallback(db, user.id, transaction, ai=ai)
    return _to_out(suggestion, transaction.id)


@router.post("/categorize/preview", response_model=CategorySuggestionOut)
def categorize_preview(data: CategorizePreviewRequest, db: DB, user: Verified):
    suggestion = svc.suggest_for_text(
        db,
        user.id,
        merchant_name=data.merchant_name,
        description=data.description,
        category_type=data.transaction_type,
    )
    if suggestion is None:
        return CategorySuggestionOut(transaction_id=UUID(int=0))
    return _to_out(suggestion, UUID(int=0))


@router.post("/categorize/bulk", response_model=list[CategorySuggestionOut])
def categorize_bulk(data: BulkCategorizeRequest, db: DB, user: Verified):
    if len(data.transaction_ids) > svc.MAX_BULK_IDS:
        raise HTTPException(status_code=422, detail="Too many transaction ids")
    output: list[CategorySuggestionOut] = []
    for transaction_id in dict.fromkeys(data.transaction_ids):
        transaction = require_owned(db, Transaction, user.id, transaction_id)
        suggestion = svc.suggest(db, user.id, transaction)
        output.append(_to_out(suggestion, transaction_id))
    return output


@router.post("/categorize/accept", response_model=CategorySuggestionOut)
def accept(data: AcceptCategorizationRequest, db: DB, user: Verified):
    require_owned(db, Transaction, user.id, data.transaction_id)
    try:
        suggestion = svc.accept_suggestion(db, user.id, data.transaction_id)
    except LookupError:
        raise HTTPException(
            status_code=409, detail="No categorization suggestion available."
        ) from None
    return _to_out(suggestion, data.transaction_id)


@router.post("/categorize/accept-bulk", response_model=list[CategorySuggestionOut])
def accept_bulk(data: ConfirmCategories, db: DB, user: Verified):
    try:
        applied = svc.accept_suggestions(db, user.id, data.categories)
    except ResourceNotFound:
        raise
    except LookupError:
        raise repo.Conflict("No categorization suggestion available.") from None
    return [_to_out(item, item.transaction_id) for item in applied]


@router.post("/categorize/reject", response_model=CategorySuggestionOut)
def reject(data: AcceptCategorizationRequest, db: DB, user: Verified):
    transaction = require_owned(db, Transaction, user.id, data.transaction_id)
    payload = CategorySuggestionOut(transaction_id=transaction.id)
    if transaction.category_id is not None:
        category = db.get(Category, transaction.category_id)
        payload = CategorySuggestionOut(
            transaction_id=transaction.id,
            category_id=transaction.category_id,
            category_name=category.name if category else None,
            confidence="high",
            explanation="Manual categorization kept.",
            source="manual",
        )
    return payload


@router.get("/merchant-preferences", response_model=list[MerchantPreferenceOut])
def preferences(db: DB, user: Verified):
    result: list[MerchantPreferenceOut] = []
    for preference in svc.list_preferences(db, user.id):
        category = db.get(Category, preference.category_id)
        result.append(
            MerchantPreferenceOut(
                merchant_key=preference.merchant_key,
                category_id=preference.category_id,
                category_name=category.name if category else "",
            )
        )
    return result


@router.post("/merchant-preferences", response_model=MerchantPreferenceOut)
def set_preference(data: MerchantPreferenceCreate, db: DB, user: Verified):
    if not svc.normalize_merchant(data.merchant):
        raise HTTPException(status_code=422, detail="merchant must contain letters or numbers")
    category = repo.category(db, user.id, data.category_id, lock=True)
    if not category.is_active:
        raise repo.Conflict("Cannot use an archived category.")
    preference = svc.set_preference(db, user.id, data.merchant, data.category_id)
    return MerchantPreferenceOut(
        merchant_key=preference.merchant_key,
        category_id=preference.category_id,
        category_name=category.name,
    )


@router.delete("/merchant-preferences")
def delete_preference(db: DB, user: Verified, merchant: str = Query(...)):
    merchant_key = svc.normalize_merchant(merchant)
    if not merchant_key:
        raise HTTPException(status_code=422, detail="merchant must contain letters or numbers")
    svc.delete_preference(db, user.id, merchant_key)
    return {"detail": "Deleted"}
