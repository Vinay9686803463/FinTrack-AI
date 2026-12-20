from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy.orm import Mapped, relationship

from app.db.base import Base
from app.models.common import Token, token_checks

if TYPE_CHECKING:
    from app.models import User


class RefreshToken(Token, Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = token_checks()

    revoked_at: Mapped[datetime | None]
    user: Mapped["User"] = relationship(back_populates="refresh_tokens")
