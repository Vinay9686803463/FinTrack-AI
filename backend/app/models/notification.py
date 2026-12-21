from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, String, false, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Created, Owned
from app.models.common import choice

if TYPE_CHECKING:
    from app.models import User


class Notification(Owned, Created, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        choice(
            "notification_type",
            (
                "BUDGET_ALERT",
                "BILL_REMINDER",
                "GOAL_ACHIEVEMENT",
                "RECURRING_TRANSACTION",
                "UNUSUAL_SPENDING",
                "MONTHLY_REPORT",
                "SYSTEM",
                "SUBSCRIPTION_RENEWAL",
                "RECURRING_FAILED",
                "IMPORT_COMPLETED",
            ),
        ),
        CheckConstraint("is_read = (read_at IS NOT NULL)", name="read_state"),
        Index(None, "user_id", "is_read", "created_at"),
        Index(
            "ix_notifications_user_dedupe",
            "user_id",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
    )

    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str]
    notification_type: Mapped[str] = mapped_column(String(32))
    is_read: Mapped[bool] = mapped_column(server_default=false())
    read_at: Mapped[datetime | None]
    action_url: Mapped[str | None] = mapped_column(String(300))
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[UUID | None]
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    dismissed_at: Mapped[datetime | None]
    user: Mapped["User"] = relationship(back_populates="notifications")
