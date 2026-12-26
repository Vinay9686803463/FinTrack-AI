"""Aggregate operations and explicit, audited administrative writes."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import Date, cast, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert

from app.api.dependencies import DB, Config, csrf, require_admin, workflow_limit
from app.models import (
    AIUsageDaily,
    Announcement,
    AuditLog,
    Notification,
    NotificationPreference,
    RecurringOccurrence,
    SystemSetting,
    User,
)
from app.services.insight_reviews import inbox_filter
from app.services.registration_policy import registration_enabled

Admin = Annotated[User, Depends(require_admin)]
router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(csrf), Depends(require_admin), Depends(workflow_limit)],
)


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=1200)


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


def record(db, actor, kind, key, action):
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            entity_type=kind,
            entity_id=key,
            action=action,
            metadata_json={"outcome": "SUCCESS"},
        )
    )
    db.commit()


@router.get("/overview")
def overview(db: DB, cfg: Config):
    today = datetime.now(UTC).date()
    start = today - timedelta(days=6)
    total, active, verified, admins = db.execute(
        select(
            func.count(User.id),
            func.count(User.id).filter(User.is_active),
            func.count(User.id).filter(User.is_verified),
            func.count(User.id).filter(User.role == "ADMIN"),
        )
    ).one()
    day = cast(func.timezone("UTC", User.created_at), Date)
    signups = dict(
        db.execute(select(day, func.count(User.id)).where(day >= start).group_by(day)).all()
    )
    calls, prompt, response = db.execute(
        select(
            func.sum(AIUsageDaily.request_count),
            func.sum(AIUsageDaily.prompt_tokens),
            func.sum(AIUsageDaily.response_tokens),
        ).where(AIUsageDaily.usage_date.between(start, today))
    ).one()
    latest, failed = db.execute(
        select(
            func.max(RecurringOccurrence.updated_at),
            func.count(RecurringOccurrence.id).filter(RecurringOccurrence.status == "FAILED"),
        )
    ).one()
    announcements = (
        db.execute(
            select(
                Announcement.id,
                Announcement.title,
                Announcement.message,
                Announcement.is_active,
                Announcement.published_at,
            )
            .order_by(Announcement.published_at.desc(), Announcement.id)
            .limit(50)
        )
        .mappings()
        .all()
    )
    audits = (
        db.execute(
            select(
                AuditLog.id,
                AuditLog.entity_type,
                AuditLog.action,
                AuditLog.entity_id,
                AuditLog.created_at,
            )
            .where(AuditLog.entity_type.in_(["ANNOUNCEMENT", "SYSTEM_SETTING"]))
            .order_by(AuditLog.created_at.desc(), AuditLog.id)
            .limit(50)
        )
        .mappings()
        .all()
    )
    return {
        "users": dict(
            total=total, active=active, inactive=total - active, admins=admins, verified=verified
        ),
        "registrations": [
            dict(day=d, count=signups.get(d, 0))
            for d in (start + timedelta(days=i) for i in range(7))
        ],
        "ai": dict(requests=calls or 0, prompt_tokens=prompt or 0, response_tokens=response or 0),
        "notifications": {
            "total": db.scalar(select(func.count(Notification.id)).where(inbox_filter()))
        },
        "registration_enabled": registration_enabled(db),
        "system": dict(
            database="healthy",
            ai_provider_configured=bool(cfg.gemini_api_key),
            email_configured=bool(cfg.smtp_host and cfg.smtp_from_email),
            last_occurrence_update=latest,
            failed_occurrences=failed,
        ),
        "announcements": [dict(row) for row in announcements],
        "audit": [dict(row) for row in audits],
        "privacy": "Aggregates only for user activity. Private account data is excluded.",
    }


@router.post("/announcements/{key}", status_code=201)
def publish(key: UUID, data: Publication, actor: Admin, db: DB):
    # A retry must reuse its publication ID, including after an ambiguous network failure.
    created = db.scalar(
        insert(Announcement)
        .values(
            id=key,
            admin_id=actor.id,
            title=data.title,
            message=data.message,
            is_active=True,
            published_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=[Announcement.id])
        .returning(Announcement.id)
    )
    if not created:
        old = db.get(Announcement, key)
        if old and (old.admin_id, old.title, old.message) == (actor.id, data.title, data.message):
            return {"id": key, "replayed": True}
        raise HTTPException(409, "Publication ID already used.")
    audience = (
        select(
            func.gen_random_uuid(),
            User.id,
            literal("SYSTEM"),
            literal(data.title),
            literal(data.message),
            literal("announcement"),
            literal(key),
            literal(f"announcement:{key}"),
        )
        .outerjoin(NotificationPreference, NotificationPreference.user_id == User.id)
        .where(
            User.is_active, User.is_verified, NotificationPreference.in_app_enabled.is_not(False)
        )
    )
    db.execute(
        insert(Notification).from_select(
            [
                "id",
                "user_id",
                "notification_type",
                "title",
                "message",
                "entity_type",
                "entity_id",
                "dedupe_key",
            ],
            audience,
        )
    )
    record(db, actor, "ANNOUNCEMENT", key, "CREATE")
    return {"id": key, "replayed": False}


@router.post("/announcements/{key}/withdraw")
def withdraw(key: UUID, actor: Admin, db: DB):
    item = db.get(Announcement, key, with_for_update=True)
    if not item:
        raise HTTPException(404, "Announcement not found.")
    if item.is_active:
        item.is_active = False
        db.execute(
            update(Notification)
            .where(
                Notification.entity_type == "announcement",
                Notification.entity_id == key,
                Notification.dismissed_at.is_(None),
            )
            .values(dismissed_at=datetime.now(UTC))
        )
        record(db, actor, "ANNOUNCEMENT", key, "ARCHIVE")
    return {"id": key}


@router.put("/registration")
def registration(data: Registration, actor: Admin, db: DB):
    stmt = insert(SystemSetting).values(
        setting_key="registration_enabled",
        setting_value=data.enabled,
        description="Registration enabled",
        updated_by=actor.id,
    )
    key = db.scalar(
        stmt.on_conflict_do_update(
            index_elements=["setting_key"],
            set_={
                "setting_value": data.enabled,
                "updated_by": actor.id,
                "updated_at": datetime.now(UTC),
            },
        ).returning(SystemSetting.id)
    )
    record(db, actor, "SYSTEM_SETTING", key, "UPDATE")
    return {"enabled": data.enabled}
