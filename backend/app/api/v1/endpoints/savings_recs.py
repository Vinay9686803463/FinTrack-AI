from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.dependencies import DB, Verified
from app.services import savings_recommendations as sr

router = APIRouter(prefix="/savings-recs", tags=["Savings Recommendations"])


@router.get("", response_model=list[dict[str, Any]])
def list_recommendations(
    db: DB,
    user: Verified,
    currency: str = "INR",
):
    """Generate personalized savings recommendations.

    Analyzes spending patterns, recurring expenses, budget utilization,
    savings goals, and discretionary spending to produce actionable
    recommendations with estimated potential savings and calculation
    methodology.
    """
    try:
        recs = sr.generate_all_recommendations(db, user.id, currency=currency)
        return [
            {
                "id": r.id,
                "title": r.title,
                "explanation": r.explanation,
                "estimated_potential_savings": str(r.estimated_potential_savings)
                if r.estimated_potential_savings
                else None,
                "calculation_methodology": r.calculation_methodology,
                "assumptions": r.assumptions,
                "priority": r.priority,
                "related_category": r.related_category,
                "is_consent_gated": r.is_consent_gated,
            }
            for r in recs
        ]
    except Exception as exc:
        return JSONResponse(status_code=500, content={"detail": str(exc)})


@router.get("/priority", response_model=list[dict[str, Any]])
def recommendations_by_priority(
    db: DB,
    user: Verified,
    currency: str = "INR",
    min_priority: str = "medium",
):
    """Get recommendations filtered by minimum priority level."""
    try:
        all_recs = sr.generate_all_recommendations(db, user.id, currency=currency)
        priority_order = {"high": 0, "medium": 1, "low": 2}
        filtered = [
            r
            for r in all_recs
            if priority_order.get(r.priority, 99) <= priority_order.get(min_priority, 99)
        ]
        return [
            {
                "id": r.id,
                "title": r.title,
                "explanation": r.explanation,
                "estimated_potential_savings": str(r.estimated_potential_savings)
                if r.estimated_potential_savings
                else None,
                "priority": r.priority,
                "related_category": r.related_category,
            }
            for r in filtered
        ]
    except Exception as exc:
        return JSONResponse(status_code=500, content={"detail": str(exc)})
