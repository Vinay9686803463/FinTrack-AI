from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps

if TYPE_CHECKING:
    from app.models import User


class Announcement(Timestamps, Base):
    __tablename__ = "announcements"
    __table_args__ = (CheckConstraint("expires_at > published_at", name="publication_window"),)

    admin_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str]
    is_active: Mapped[bool] = mapped_column(server_default=false())
    published_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    admin: Mapped["User"] = relationship(back_populates="announcements")
