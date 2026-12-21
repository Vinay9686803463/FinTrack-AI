from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps
from app.models.common import FREQUENCIES, AdvancedOwner, owned_fk

if TYPE_CHECKING:
    from app.models import RecurringTransaction, User


class RecurringOccurrence(AdvancedOwner, Timestamps, Base):
    __tablename__ = "recurring_occurrences"
    __table_args__ = (
        owned_fk("recurring_transaction_id", "recurring_transactions", delete="CASCADE"),
        UniqueConstraint(
            "recurring_transaction_id", "scheduled_date", name="uq_recurring_occurrence_date"
        ),
        CheckConstraint(
            "status IN ('PENDING','PROCESSED','FAILED','SKIPPED')", name="occurrence_status"
        ),
        Index("ix_recurring_occurrences_user_status_date", "user_id", "status", "scheduled_date"),
        Index("ix_recurring_occurrences_recurring", "recurring_transaction_id", "scheduled_date"),
    )
    recurring_transaction_id: Mapped[UUID]
    scheduled_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(12), server_default="PENDING")
    transaction_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL")
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None]
    schedule: Mapped["RecurringTransaction"] = relationship(back_populates="occurrences")


class Subscription(AdvancedOwner, Timestamps, Base):
    __tablename__ = "subscriptions"

    @property
    def mode(self):
        return self.schedule.mode if self.schedule else "MANUAL"

    __table_args__ = (
        owned_fk("account_id", "accounts", delete="SET NULL"),
        owned_fk("linked_recurring_transaction_id", "recurring_transactions", delete="SET NULL"),
        CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name="subscription_amount_range"
        ),
        CheckConstraint("currency = upper(currency)", name="subscription_currency"),
        CheckConstraint(f"billing_cycle IN {FREQUENCIES}", name="subscription_cycle"),
        CheckConstraint(
            "status IN ('ACTIVE','PAUSED','TRIAL','CANCELLED')", name="subscription_status"
        ),
        CheckConstraint("reminder_days_before >= 0", name="subscription_reminder"),
        Index("ix_subscriptions_user_status_next", "user_id", "status", "next_renewal_date"),
        Index(None, "user_id", "linked_recurring_transaction_id"),
    )
    name: Mapped[str] = mapped_column(String(120))
    provider: Mapped[str | None] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    billing_cycle: Mapped[str] = mapped_column(String(12))
    account_id: Mapped[UUID | None]
    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT")
    )
    next_renewal_date: Mapped[date | None]
    start_date: Mapped[date]
    trial_end_date: Mapped[date | None]
    cancellation_date: Mapped[date | None]
    reminder_days_before: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    status: Mapped[str] = mapped_column(String(12), server_default="ACTIVE")
    notes: Mapped[str | None] = mapped_column(Text)
    linked_recurring_transaction_id: Mapped[UUID | None] = mapped_column()
    user: Mapped["User"] = relationship(back_populates="subscriptions")
    schedule: Mapped["RecurringTransaction | None"] = relationship(
        back_populates="subscriptions", foreign_keys=[linked_recurring_transaction_id]
    )


class NotificationPreference(AdvancedOwner, Timestamps, Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("user_id"),)
    bill_reminders_enabled: Mapped[bool] = mapped_column(server_default=true())
    subscription_reminders_enabled: Mapped[bool] = mapped_column(server_default=true())
    recurring_reminders_enabled: Mapped[bool] = mapped_column(server_default=true())
    budget_alerts_enabled: Mapped[bool] = mapped_column(server_default=true())
    in_app_enabled: Mapped[bool] = mapped_column(server_default=true())
    user: Mapped["User"] = relationship(back_populates="notification_preference")
