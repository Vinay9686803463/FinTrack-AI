from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Index, SmallInteger, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import positive

if TYPE_CHECKING:
    from app.models import User


class BillReminder(Owned, Timestamps, Base):
    __tablename__ = "bill_reminders"
    __table_args__ = (
        positive(),
        CheckConstraint("reminder_days_before >= 0", name="notice"),
        CheckConstraint("is_paid = (paid_at IS NOT NULL)", name="payment"),
        Index(None, "user_id", "due_date"),
        Index(None, "due_date", "is_paid"),
    )

    title: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal]
    due_date: Mapped[date]
    reminder_days_before: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    is_paid: Mapped[bool] = mapped_column(server_default=false())
    paid_at: Mapped[datetime | None]
    notes: Mapped[str | None]
    user: Mapped["User"] = relationship(back_populates="bill_reminders")
