"""Owner-scoped, deterministic savings recommendation review endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.services import insight_reviews as reviews
from app.services import savings_recommendations as sr

router = APIRouter(
    prefix="/savings-recs",
    tags=["Savings Recommendations"],
    dependencies=[Depends(csrf), Depends(workflow_limit)],
)

Currency = Annotated[str, Query(pattern=r"^[A-Z]{3}$")]
Priority = Literal["high", "medium", "low"]


@router.get("")
def list_recommendations(
    db: DB,
    user: Verified,
    currency: Currency = "INR",
    min_priority: Priority | None = None,
):
    """Return personalized recommendations with persisted review state."""
    return sr.list_recommendations(db, user.id, currency, min_priority=min_priority)


@router.get("/priority")
def recommendations_by_priority(
    db: DB,
    user: Verified,
    currency: Currency = "INR",
    min_priority: Priority = "medium",
):
    """Return recommendations at or above the requested priority."""
    return sr.list_recommendations(db, user.id, currency, min_priority=min_priority)


@router.get("/history")
def recommendation_history(db: DB, user: Verified):
    """Return persisted recommendation review history, including dismissed items."""
    return {"items": reviews.history(db, user.id, sr.PREFIX)}


@router.post("/generate")
def generate_recommendations(db: DB, user: Verified, currency: Currency = "INR"):
    """Persist new recommendations for review without overwriting existing decisions."""
    return sr.persist_recommendations(db, user.id, currency)


@router.post("/{recommendation_id}/acknowledge")
def acknowledge_recommendation(
    db: DB, user: Verified, recommendation_id: str, currency: Currency = "INR"
):
    """Persist acknowledgment for one recommendation owned by the signed-in user."""
    key = sr.review_key(db, user.id, recommendation_id, currency)
    row = reviews.acknowledge(db, user.id, key)
    if row is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return {
        "id": recommendation_id,
        "acknowledged": True,
        "review": reviews.review_state(row),
    }


@router.post("/{recommendation_id}/dismiss")
def dismiss_recommendation(
    db: DB, user: Verified, recommendation_id: str, currency: Currency = "INR"
):
    """Persist dismissal of one recommendation as not applicable."""
    key = sr.review_key(db, user.id, recommendation_id, currency)
    row = reviews.dismiss(db, user.id, key)
    if row is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return {"id": recommendation_id, "dismissed": True, "review": reviews.review_state(row)}
