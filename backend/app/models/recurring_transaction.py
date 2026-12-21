from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import FLOW, FREQUENCIES, METHODS, choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import Account, Category, RecurringOccurrence, Subscription, Transaction, User


class RecurringTransaction(Owned, Timestamps, Base):
    __tablename__ = "recurring_transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        owned_fk("account_id", "accounts"),
        choice("transaction_type", FLOW),
        choice("payment_method", METHODS),
        choice("frequency", FREQUENCIES),
        CheckConstraint("currency = upper(currency)", name="rt_currency"),
        CheckConstraint("interval_count > 0", name="rt_interval"),
        CheckConstraint("reminder_days_before BETWEEN 0 AND 365", name="notice"),
        CheckConstraint("mode IN ('AUTOMATIC','MANUAL')", name="rt_mode"),
        CheckConstraint("status IN ('ACTIVE','PAUSED','COMPLETED','CANCELLED')", name="rt_status"),
        Index(
            "ix_recurring_transactions_user_status_next", "user_id", "status", "next_execution_date"
        ),
        positive(),
        CheckConstraint("end_date >= start_date", name="end_date"),
        CheckConstraint("next_execution_date >= start_date", name="next_date"),
        CheckConstraint("last_execution_date >= start_date", name="last_date"),
        CheckConstraint("NOT is_active OR next_execution_date IS NOT NULL", name="active_schedule"),
        Index(None, "next_execution_date", "is_active"),
    )

    account_id: Mapped[UUID] = mapped_column()
    category_id: Mapped[UUID] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal]
    transaction_type: Mapped[str] = mapped_column(String(10))
    payment_method: Mapped[str] = mapped_column(String(20), server_default="OTHER")
    frequency: Mapped[str] = mapped_column(String(12))
    description: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    interval_count: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    reminder_days_before: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    mode: Mapped[str] = mapped_column(String(10), server_default="MANUAL")
    status: Mapped[str] = mapped_column(String(12), server_default="ACTIVE")
    timezone: Mapped[str] = mapped_column(String(64), server_default="Asia/Kolkata")
    occurrences: Mapped[list["RecurringOccurrence"]] = relationship(
        back_populates="schedule", passive_deletes="all"
    )
    subscriptions: Mapped[list["Subscription"]] = relationship(
        back_populates="schedule",
        foreign_keys="Subscription.linked_recurring_transaction_id",
        passive_deletes="all",
    )
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    next_execution_date: Mapped[date | None]
    last_execution_date: Mapped[date | None]
    is_active: Mapped[bool] = mapped_column(server_default=true())
    user: Mapped["User"] = relationship(back_populates="recurring_transactions")
    account: Mapped["Account"] = relationship(
        back_populates="recurring_transactions", foreign_keys=[account_id]
    )
    category: Mapped["Category"] = relationship(back_populates="recurring_transactions")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="recurring_transaction",
        foreign_keys="Transaction.recurring_transaction_id",
        passive_deletes="all",
    )
