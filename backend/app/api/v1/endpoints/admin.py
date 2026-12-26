from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.dependencies import DB, csrf, require_admin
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
    return {
        "users": {
            "total": int(total_users),
            "active": int(active_users),
            "inactive": int(total_users - active_users),
            "verified": int(verified_users),
            "admins": int(admins),
        },
        "notifications": {"total": int(notifications)},
        "privacy": (
            "Aggregates only. No private financial records, AI conversations, or receipt files "
            "are exposed."
        ),
    }
