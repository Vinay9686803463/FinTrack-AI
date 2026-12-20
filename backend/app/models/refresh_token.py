from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Index, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.common import Token, token_checks

if TYPE_CHECKING:
    from app.models import User


class RefreshToken(Token, Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        *token_checks(),
        Index("ix_refresh_tokens_user_session", "user_id", "session_id"),
        Index(
            "uq_refresh_tokens_live_session",
            "session_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    # All rotations of one login share a session id and an absolute expires_at.
    session_id: Mapped[UUID] = mapped_column(default=uuid4, server_default=func.gen_random_uuid())
    session_started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_activity_at: Mapped[datetime] = mapped_column(server_default=func.now())
    rotated_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    user: Mapped["User"] = relationship(back_populates="refresh_tokens")
