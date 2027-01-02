"""Owner-scoped, explainable unusual-spending review endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.models import Transaction
from app.repositories.ownership import owned
from app.services import anomaly_detection as ad
from app.services import insight_reviews as reviews

router = APIRouter(
    prefix="/anomaly",
    tags=["Anomaly Detection"],
    dependencies=[Depends(csrf), Depends(workflow_limit)],
)

Currency = Annotated[str, Query(pattern=r"^[A-Z]{3}$")]


@router.get("/user")
def user_anomalies(db: DB, user: Verified, currency: Currency = "INR"):
    """Return grouped deterministic findings with persisted review status."""
    return ad.get_user_anomalies(db, user.id, currency)


@router.get("/history")
def anomaly_history(db: DB, user: Verified):
    """Return persisted anomaly review history, including dismissed findings."""
    return {"items": reviews.history(db, user.id, ad.PREFIX)}


@router.post("/generate")
def generate_anomalies(db: DB, user: Verified, currency: Currency = "INR"):
    """Persist new findings for review without changing existing decisions."""
    return ad.persist_user_anomalies(db, user.id, currency)


@router.get("/transaction/{transaction_id}")
def anomaly_for_transaction(
    db: DB, user: Verified, transaction_id: UUID, currency: Currency = "INR"
):
    """Return findings attached to one owner-scoped transaction."""
    tx = db.scalar(owned(Transaction, user.id).where(Transaction.id == transaction_id))
    if tx is None:
        raise HTTPException(status_code=404, detail="Transaction not found")
    findings = ad.detect_anomalies_for_transaction(db, user.id, tx, currency=currency)
    states = reviews.review_map(db, user.id, {item.dedupe_key for item in findings})
    return {
        "transaction_id": str(transaction_id),
        "anomalies": [item.as_dict(states.get(item.dedupe_key)) for item in findings],
        "total_count": len(findings),
    }


@router.post("/{anomaly_id}/acknowledge")
def acknowledge_anomaly(db: DB, user: Verified, anomaly_id: str, currency: Currency = "INR"):
    """Persist acknowledgment for one finding owned by the signed-in user."""
    key = ad.review_key(db, user.id, anomaly_id, currency)
    row = reviews.acknowledge(db, user.id, key)
    if row is None:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    return {"id": anomaly_id, "acknowledged": True, "review": reviews.review_state(row)}


@router.post("/{anomaly_id}/dismiss")
def dismiss_anomaly(db: DB, user: Verified, anomaly_id: str, currency: Currency = "INR"):
    """Persist dismissal of one finding as a false positive."""
    key = ad.review_key(db, user.id, anomaly_id, currency)
    row = reviews.dismiss(db, user.id, key)
    if row is None:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    return {"id": anomaly_id, "dismissed": True, "review": reviews.review_state(row)}
