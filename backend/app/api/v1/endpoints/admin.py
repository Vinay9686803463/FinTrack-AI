from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text

from app.api.dependencies import DB, csrf, require_admin
from app.core.config import settings
from app.models import Notification, User

router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(csrf)])


@router.get("/overview")
def overview(_: Annotated[object, Depends(require_admin)], db: DB):
    total_users = db.scalar(select(func.count()).select_from(User)) or 0
    active_users = (
        db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(True))) or 0
    )
    verified_users = (
        db.scalar(select(func.count()).select_from(User).where(User.is_verified.is_(True))) or 0
    )
    admins = db.scalar(select(func.count()).select_from(User).where(User.role == "ADMIN")) or 0
    notifications = db.scalar(select(func.count()).select_from(Notification)) or 0
    db_ok = bool(db.scalar(select(func.count()).select_from(User)) is not None)
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "users": {
            "total": int(total_users),
            "active": int(active_users),
            "inactive": int(total_users - active_users),
            "verified": int(verified_users),
            "admins": int(admins),
        },
        "notifications": {"total": int(notifications)},
        "system": {
            "database": "healthy" if db_ok else "unavailable",
            "ai_provider_configured": bool(getattr(settings, "GEMINI_API_KEY", None) or getattr(settings, "AI_PROVIDER", None)),
            "scheduler_enabled": bool(getattr(settings, "SCHEDULER_ENABLED", False)),
            "email_configured": bool(getattr(settings, "SMTP_HOST", None)),
        },
        "privacy": (
            "Aggregates only. No private financial records, AI conversations, or receipt files "
            "are exposed."
        ),
    }
