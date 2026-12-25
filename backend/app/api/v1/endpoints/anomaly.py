from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import DB, Verified
from app.services import anomaly_detection as ad
from app.services.ai_service import AIUnavailable
from app.models import Transaction


router = APIRouter(prefix="/anomaly", tags=["Anomaly Detection"])


@router.get("/transaction/{transaction_id}", response_model=Dict[str, Any])
def anomaly_for_transaction(
    transaction_id: str,
    db: DB,
    user: Verified,
):
    """Detect anomalies for a specific transaction.

    Returns a list of detected anomalies with explanations and review actions.
    """
    try:
        tx = db.get(Transaction, transaction_id)
        if tx is None or tx.user_id != user.id:
            return JSONResponse(status_code=404, content={"detail": "Transaction not found"})

        findings = ad.detect_anomalies_for_transaction(db, user.id, tx)
        return {
            "transaction_id": transaction_id,
            "anomalies": [a.__dict__ for a in findings],
            "total_count": len(findings),
        }
    except Exception as exc:
        return JSONResponse(status_code=500, content={"detail": str(exc)})


@router.get("/user", response_model=Dict[str, List[Dict[str, Any]]])
def user_anomalies(
    db: DB,
    user: Verified,
    include_spending_increase: bool = True,
    include_budget_deviation: bool = True,
):
    """Get all user-level anomalies.

    Returns a dict mapping anomaly type to list of anomalies for the user.
    """
    try:
        results = ad.get_user_anomalies(
            db, user.id,
            include_spending_increase=include_spending_increase,
            include_budget_deviation=include_budget_deviation,
        )
        # Convert to serializable format
        serializable: Dict[str, List[Dict[str, Any]]] = {}
        for anomaly_type, anomalies in results.items():
            serializable[anomaly_type] = [
                {
                    "id": a.id,
                    "type": a.type,
                    "severity": a.severity,
                    "explanation": a.explanation,
                    "historical_comparison": a.historical_comparison,
                    "relevant_transaction": a.relevant_transaction,
                    "detection_date": str(a.detection_date) if a.detection_date else None,
                    "suggested_review_action": a.suggested_review_action,
                    "acknowledged": a.acknowledged,
                    "dismissed": a.dismissed,
                }
                for a in anomalies
            ]
        return {"anomalies": serializable}
    except Exception as exc:
        return JSONResponse(status_code=500, content={"detail": str(exc)})


@router.post("/{anomaly_id}/acknowledge")
def acknowledge_anomaly(
    anomaly_id: str,
    db: DB,
    user: Verified,
):
    """Mark an anomaly as acknowledged by the user."""
    # In a full implementation, this would persist the acknowledgment
    # For now, return success
    return {"id": anomaly_id, "acknowledged": True, "detail": "Anomaly acknowledged"}


@router.post("/{anomaly_id}/dismiss")
def dismiss_anomaly(
    anomaly_id: str,
    db: DB,
    user: Verified,
):
    """Mark an anomaly as dismissed (false positive)."""
    # In a full implementation, this would persist the dismissal
    # For now, return success
    return {"id": anomaly_id, "dismissed": True, "detail": "Anomaly dismissed"}
