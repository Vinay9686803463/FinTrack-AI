from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, update

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.models import Notification, NotificationPreference
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.schemas.notifications import (
    NotificationList,
    NotificationResponse,
    NotificationResult,
    Preferences,
)
from app.services import reminders
from app.services.insight_reviews import inbox_filter

router = APIRouter(
    prefix="/notifications",
    tags=["Notifications"],
    dependencies=[Depends(csrf), Depends(workflow_limit)],
)


@router.get("", response_model=NotificationList)
def list_notifications(
    user: Verified,
    db: DB,
    page: int = Query(1, ge=1, le=1000),
    page_size: int = Query(20, ge=1, le=100),
    unread_only: bool = False,
    kind: str | None = Query(None, max_length=32),
):
    stmt = owned(Notification, user.id).where(inbox_filter(), Notification.dismissed_at.is_(None))
    if kind:
        stmt = stmt.where(Notification.notification_type == kind)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    unread = (
        total
        if unread_only
        else db.scalar(
            select(func.count()).select_from(stmt.where(Notification.is_read.is_(False)).subquery())
        )
    )
    items = db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": items,
        "unread_count": int(unread),
        "total": int(total),
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size,
    }


def delivery(db, uid, key):
    item = db.scalar(
        owned(Notification, uid)
        .where(Notification.id == key, inbox_filter(), Notification.dismissed_at.is_(None))
        .with_for_update()
    )
    if not item:
        raise repo.NotFound("Notification not found.")
    return item


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_read(notification_id: UUID, user: Verified, db: DB, read: bool = True):
    item = delivery(db, user.id, notification_id)
    if item.is_read != read:
        item.is_read = read
        item.read_at = datetime.now(UTC) if read else None
    db.commit()
    return item


@router.post("/read-all", response_model=NotificationResult)
def mark_all_read(user: Verified, db: DB):
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == user.id,
            inbox_filter(),
            ~Notification.is_read,
            Notification.dismissed_at.is_(None),
        )
        .values(is_read=True, read_at=datetime.now(UTC))
    )
    db.commit()
    return {"updated": result.rowcount}


@router.delete("/{notification_id}", status_code=204)
def dismiss(notification_id: UUID, user: Verified, db: DB):
    delivery(db, user.id, notification_id).dismissed_at = datetime.now(UTC)
    db.commit()


@router.get("/preferences", response_model=Preferences)
def preferences(user: Verified, db: DB):
    return reminders.preferences(db, user.id)


@router.put("/preferences", response_model=Preferences)
def save(user: Verified, db: DB, data: Preferences):
    row = db.scalar(owned(NotificationPreference, user.id)) or NotificationPreference(
        user_id=user.id
    )
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    db.add(row)
    db.commit()
    return data


@router.post("/generate", response_model=NotificationResult)
def generate(user: Verified, db: DB):
    count = reminders.generate(db, user.id)
    db.commit()
    return {"updated": count}
