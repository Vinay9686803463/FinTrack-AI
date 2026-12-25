from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps
from app.models.common import choice

if TYPE_CHECKING:
    from app.models import User


class UserSettings(Timestamps, Base):
    __tablename__ = "user_settings"
    __table_args__ = (choice("theme", ("DARK", "LIGHT", "SYSTEM")),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    language: Mapped[str] = mapped_column(String(16), server_default="en-IN")
    timezone: Mapped[str] = mapped_column(String(64), server_default="Asia/Kolkata")
    theme: Mapped[str] = mapped_column(String(10), server_default="DARK")
    email_notifications: Mapped[bool] = mapped_column(server_default=true())
    budget_alerts: Mapped[bool] = mapped_column(server_default=true())
    bill_reminders: Mapped[bool] = mapped_column(server_default=true())
    monthly_reports: Mapped[bool] = mapped_column(server_default=false())
    ai_enabled: Mapped[bool] = mapped_column(server_default=false())
    ai_data_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped["User"] = relationship(back_populates="settings")
