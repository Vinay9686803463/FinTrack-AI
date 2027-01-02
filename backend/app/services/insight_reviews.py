"""Persistent, deduplicated review state for deterministic insight findings.

Findings are computed from the owner's ledger on read. Acknowledgment and
dismissal are stored in the existing ``notifications`` table using deterministic
``dedupe_key`` values, so repeated reads never create duplicates and review
history survives restarts without a schema migration.
"""

from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Notification
from app.repositories.ownership import owned

MAX_KEY = 200


def aggregate_id(ident: str, currency: str) -> str:
    """Separate same-period findings across currencies; retain the original INR IDs."""
    return ident if currency == "INR" else f"{ident}:{currency}"


def dedupe_key(prefix: str, ident: str) -> str:
    """Return a stable, bounded notification dedupe key."""
    key = f"{prefix}:{ident}"
    if len(key) > MAX_KEY:
        key = f"{prefix}:{sha256(ident.encode()).hexdigest()}"
    return key[:MAX_KEY]


def persist(
    db: Session,
    user_id: UUID,
    *,
    key: str,
    notification_type: str,
    title: str,
    message: str,
    entity_type: str,
    entity_id: UUID | None,
    action_url: str | None,
) -> int:
    """Insert review rows for new keys; leave existing review state untouched."""
    if not key:
        return 0
    stmt = (
        insert(Notification)
        .values(
            user_id=user_id,
            title=title[:200],
            message=message,
            notification_type=notification_type,
            entity_type=entity_type,
            entity_id=entity_id,
            action_url=action_url[:300] if action_url else None,
            dedupe_key=key,
        )
        .on_conflict_do_nothing(
            index_elements=["user_id", "dedupe_key"],
            index_where=Notification.dedupe_key.is_not(None),
        )
    )
    return len(db.scalars(stmt.returning(Notification.id)).all())


def review_map(db: Session, user_id: UUID, keys: set[str]) -> dict[str, Notification]:
    """Fetch persisted review records for the given keys, scoped to the owner."""
    if not keys:
        return {}
    rows = db.scalars(owned(Notification, user_id).where(Notification.dedupe_key.in_(keys))).all()
    return {row.dedupe_key: row for row in rows if row.dedupe_key}


def review_state(row: Notification | None) -> dict:
    if row is None:
        return {
            "review_id": None,
            "acknowledged": False,
            "dismissed": False,
            "read_at": None,
            "dismissed_at": None,
            "created_at": None,
        }
    return {
        "review_id": str(row.id),
        "acknowledged": bool(row.is_read),
        "dismissed": row.dismissed_at is not None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
        "dismissed_at": row.dismissed_at.isoformat() if row.dismissed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def resolve(db: Session, user_id: UUID, key: str, *, lock: bool = True) -> Notification | None:
    stmt = owned(Notification, user_id).where(Notification.dedupe_key == key)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def acknowledge(db: Session, user_id: UUID, key: str) -> Notification | None:
    row = resolve(db, user_id, key)
    if row is None:
        return None
    if not row.is_read:
        row.is_read = True
        row.read_at = datetime.now(UTC)
    db.commit()
    return row


def dismiss(db: Session, user_id: UUID, key: str) -> Notification | None:
    row = resolve(db, user_id, key)
    if row is None:
        return None
    if row.dismissed_at is None:
        row.dismissed_at = datetime.now(UTC)
    if not row.is_read:
        row.is_read = True
        row.read_at = row.dismissed_at
    db.commit()
    return row


def history(db: Session, user_id: UUID, prefix: str) -> list[dict]:
    """Return persisted review records, including dismissed ones, newest first."""
    rows = db.scalars(
        owned(Notification, user_id)
        .where(Notification.dedupe_key.like(f"{prefix}:%"))
        .order_by(Notification.created_at.desc(), Notification.id)
    ).all()
    return [
        {
            "id": row.dedupe_key.removeprefix(f"{prefix}:") if row.dedupe_key else "",
            "review_id": str(row.id),
            "title": row.title,
            "message": row.message,
            "entity_type": row.entity_type,
            "entity_id": str(row.entity_id) if row.entity_id else None,
            "action_url": row.action_url,
            **review_state(row),
        }
        for row in rows
    ]


def inbox_filter():
    """Review history is private state. Only separate inbox deliveries are editable."""
    return Notification.dedupe_key.is_(None) | ~(
        Notification.dedupe_key.startswith("anomaly:") | Notification.dedupe_key.startswith("rec:")
    )


def deliver(db, user_id, keys):
    """Insert delivery copies once for newly generated reviews in the same transaction."""
    from sqlalchemy import String, cast, func, literal, select

    from app.services.reminders import preferences

    if not keys or not preferences(db, user_id).in_app_enabled:
        return
    data = select(
        func.gen_random_uuid(),
        Notification.user_id,
        Notification.title,
        Notification.message,
        Notification.notification_type,
        Notification.entity_id,
        literal("insight"),
        literal("inbox:") + cast(Notification.id, String),
    ).where(Notification.user_id == user_id, Notification.dedupe_key.in_(keys))
    db.execute(
        insert(Notification)
        .from_select(
            [
                "id",
                "user_id",
                "title",
                "message",
                "notification_type",
                "entity_id",
                "entity_type",
                "dedupe_key",
            ],
            data,
        )
        .on_conflict_do_nothing(
            index_elements=["user_id", "dedupe_key"],
            index_where=Notification.dedupe_key.is_not(None),
        )
    )
