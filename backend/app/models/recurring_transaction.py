from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import FLOW, METHODS, choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import Account, Category, Transaction, User


class RecurringTransaction(Owned, Timestamps, Base):
    __tablename__ = "recurring_transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        owned_fk("account_id", "accounts"),
        choice("transaction_type", FLOW),
        choice("payment_method", METHODS),
        choice("frequency", ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")),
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
    frequency: Mapped[str] = mapped_column(String(10))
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
