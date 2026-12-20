from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Index, String, false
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
            ),
        ),
        CheckConstraint("is_read = (read_at IS NOT NULL)", name="read_state"),
        Index(None, "user_id", "is_read", "created_at"),
    )

    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str]
    notification_type: Mapped[str] = mapped_column(String(32))
    is_read: Mapped[bool] = mapped_column(server_default=false())
    read_at: Mapped[datetime | None]
    user: Mapped["User"] = relationship(back_populates="notifications")
