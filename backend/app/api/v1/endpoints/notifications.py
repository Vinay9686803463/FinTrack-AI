from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.dependencies import DB, Verified, csrf
from app.models import Notification
from app.repositories.ownership import ResourceNotFound
from app.schemas.notifications import NotificationList, NotificationResponse

router = APIRouter(prefix="/notifications", tags=["Notifications"], dependencies=[Depends(csrf)])


@router.get("", response_model=NotificationList)
def list_notifications(
    user: Verified,
    db: DB,
    page: int = Query(1, ge=1, le=1000),
    page_size: int = Query(20, ge=1, le=100),
    unread_only: bool = False,
):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    unread = (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        )
        or 0
    )
    items = db.scalars(
        stmt.order_by(Notification.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": items,
        "unread_count": int(unread),
        "total": int(total),
        "page": page,
        "page_size": page_size,
    }


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_read(notification_id: UUID, user: Verified, db: DB):
    item = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if not item:
        raise ResourceNotFound("Notification not found.")
    if not item.is_read:
        item.is_read = True
        item.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(item)
    return item


@router.post("/read-all")
def mark_all_read(user: Verified, db: DB):
    now = datetime.now(UTC)
    items = db.scalars(
        select(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))
    ).all()
    for item in items:
        item.is_read = True
        item.read_at = now
    db.commit()
    return {"updated": len(items)}
