from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import digest
from app.models import EmailVerificationToken, PasswordResetToken, RefreshToken
from app.repositories.user_repository import lock_user

type Link = type[EmailVerificationToken] | type[PasswordResetToken]


def locked_token(db: Session, model: Link | type[RefreshToken], raw: str):
    """All token writers take the same parent lock first, then re-read the token."""
    key = digest(raw)
    uid = db.scalar(select(model.user_id).where(model.token_hash == key))
    if not uid:
        return None, None
    user = lock_user(db, uid)
    token = db.scalar(
        select(model)
        .where(model.token_hash == key, model.user_id == uid)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return user, token


def invalidate_links(db: Session, model: Link, uid: UUID) -> None:
    db.execute(
        update(model)
        .where(model.user_id == uid, model.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )


def active_sessions(uid: UUID):
    return select(RefreshToken).where(
        RefreshToken.user_id == uid,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.expires_at > datetime.now(UTC),
    )


def revoke(db: Session, uid: UUID, sid: UUID | None = None) -> int:
    query = update(RefreshToken).where(
        RefreshToken.user_id == uid, RefreshToken.revoked_at.is_(None)
    )
    if sid:
        query = query.where(RefreshToken.session_id == sid)
    return db.execute(query.values(revoked_at=datetime.now(UTC))).rowcount
