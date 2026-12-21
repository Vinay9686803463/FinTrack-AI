from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import User


class BillReminder(Owned, Timestamps, Base):
    __tablename__ = "bill_reminders"
    __table_args__ = (
        positive(),
        choice(
            "bill_type",
            (
                "ELECTRICITY",
                "WATER",
                "INTERNET",
                "MOBILE",
                "RENT",
                "INSURANCE",
                "LOAN",
                "CREDIT_CARD",
                "TRANSFER",
                "CUSTOM",
            ),
        ),
        owned_fk("destination_account_id", "accounts"),
        UniqueConstraint("user_id", "series_id", "due_date"),
        CheckConstraint(
            "payment_transaction_id IS NULL OR payment_transfer_id IS NULL", name="payment_link"
        ),
        Index(None, "user_id", "payment_transfer_id"),
        CheckConstraint("reminder_days_before >= 0", name="notice"),
        CheckConstraint("is_paid = (paid_at IS NOT NULL)", name="payment"),
        Index(None, "user_id", "due_date"),
        Index(None, "due_date", "is_paid"),
        Index("ix_bill_reminders_user_status_due", "user_id", "status", "due_date"),
        CheckConstraint("currency = upper(currency)", name="bill_currency"),
        CheckConstraint(
            "status IN ('UPCOMING','DUE_TODAY','OVERDUE','PAID','CANCELLED')", name="bill_status"
        ),
        ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["accounts.user_id", "accounts.id"],
            name="fk_bill_reminders_account_owner",
            ondelete="SET NULL",
        ),
    )

    title: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal]
    due_date: Mapped[date]
    bill_type: Mapped[str] = mapped_column(String(16), server_default="CUSTOM")
    destination_account_id: Mapped[UUID | None]
    series_id: Mapped[UUID | None]
    anchor_date: Mapped[date | None]
    provider: Mapped[str | None] = mapped_column(String(120))
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    account_id: Mapped[UUID | None]
    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT")
    )
    frequency: Mapped[str | None] = mapped_column(String(12))
    next_due_date: Mapped[date | None]
    payment_transaction_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL")
    )
    payment_transfer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transfers.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(12), server_default="UPCOMING")
    reminder_days: Mapped[str] = mapped_column(String(40), server_default="3")
    reminder_days_before: Mapped[int] = mapped_column(SmallInteger, server_default="3")
    is_paid: Mapped[bool] = mapped_column(server_default=false())
    paid_at: Mapped[datetime | None]
    notes: Mapped[str | None]
    user: Mapped["User"] = relationship(back_populates="bill_reminders")
