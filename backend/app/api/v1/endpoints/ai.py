from fastapi import APIRouter, Depends, Request

from app.api.dependencies import DB, Verified, csrf
from app.schemas.ai import AIConsentUpdate, AIStatus, AIUsageSummary

router = APIRouter(prefix="/ai", tags=["AI"], dependencies=[Depends(csrf)])


@router.get("/status", response_model=AIStatus)
def status(request: Request, db: DB, user: Verified):
    return request.app.state.ai.status(db, user.id)


@router.get("/usage", response_model=AIUsageSummary)
def usage(request: Request, db: DB, user: Verified):
    return request.app.state.ai.usage_summary(db, user.id)


@router.post("/consent", response_model=AIStatus)
def consent(request: Request, db: DB, user: Verified, data: AIConsentUpdate):
    return request.app.state.ai.set_consent(db, user.id, granted=data.granted)
