from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def by_email(db: Session, email: str, *, lock: bool = False) -> User | None:
    query = select(User).where(User.email == email)
    return db.scalar(query.with_for_update() if lock else query)


def lock_user(db: Session, uid: UUID) -> User | None:
    return db.get(User, uid, with_for_update=True, populate_existing=True)


def audit(
    db: Session,
    actor: User | None,
    action: str,
    *,
    outcome: str = "SUCCESS",
    session_id: UUID | None = None,
    subject_id: UUID | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            action=action,
            entity_type="SESSION" if session_id else "USER",
            entity_id=session_id or subject_id or (actor.id if actor else None),
            metadata_json={"outcome": outcome},
        )
    )
