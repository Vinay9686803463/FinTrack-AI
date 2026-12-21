from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Created, Owned, Timestamps
from app.models.common import FLOW, METHODS, choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import (
        Account,
        Category,
        Receipt,
        RecurringTransaction,
        TransactionTagLink,
        User,
    )


class Transaction(Owned, Timestamps, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        owned_fk("account_id", "accounts"),
        owned_fk("recurring_transaction_id", "recurring_transactions"),
        UniqueConstraint("user_id", "id"),
        UniqueConstraint("user_id", "idempotency_key"),
        UniqueConstraint("recurring_transaction_id", "recurring_occurrence_date"),
        CheckConstraint(
            "(recurring_transaction_id IS NULL) = (recurring_occurrence_date IS NULL)",
            name="occurrence_pair",
        ),
        CheckConstraint("btrim(idempotency_key) <> ''", name="request_key"),
        CheckConstraint("voided_at IS NULL OR is_void", name="void_stamp"),
        choice("transaction_type", FLOW),
        choice("payment_method", METHODS),
        choice("source", ("MANUAL", "RECURRING", "SUBSCRIPTION", "BILL", "IMPORT")),
        Index(None, "user_id", "source", "transaction_date"),
        Index(None, "user_id", "reference_number"),
        positive(),
        Index(None, "user_id", "transaction_date"),
        Index(None, "account_id", "transaction_date"),
        Index(None, "user_id", "category_id", "transaction_date"),
        Index(None, "user_id", "transaction_type", "transaction_date"),
    )

    account_id: Mapped[UUID] = mapped_column()
    category_id: Mapped[UUID] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    transaction_type: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(16), server_default="MANUAL")
    title: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal]
    transaction_date: Mapped[date]
    payment_method: Mapped[str] = mapped_column(String(20), server_default="OTHER")
    description: Mapped[str | None]
    merchant_name: Mapped[str | None] = mapped_column(String(200))
    reference_number: Mapped[str | None] = mapped_column(String(128))
    recurring_transaction_id: Mapped[UUID | None] = mapped_column()
    recurring_occurrence_date: Mapped[date | None]
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    is_void: Mapped[bool] = mapped_column(server_default=false())
    voided_at: Mapped[datetime | None]
    user: Mapped["User"] = relationship(back_populates="transactions")
    tag_links: Mapped[list["TransactionTagLink"]] = relationship(
        back_populates="transaction",
        foreign_keys="TransactionTagLink.transaction_id",
        passive_deletes="all",
    )
    account: Mapped["Account"] = relationship(
        back_populates="transactions", foreign_keys=[account_id]
    )
    category: Mapped["Category"] = relationship(back_populates="transactions")
    recurring_transaction: Mapped["RecurringTransaction | None"] = relationship(
        back_populates="transactions", foreign_keys=[recurring_transaction_id]
    )
    receipts: Mapped[list["Receipt"]] = relationship(
        back_populates="transaction", foreign_keys="Receipt.transaction_id", passive_deletes="all"
    )


class BulkRequest(Owned, Created, Base):
    __tablename__ = "bulk_requests"
    __table_args__ = (UniqueConstraint("user_id", "request_key"),)
    request_key: Mapped[UUID]
    digest: Mapped[str] = mapped_column(String(64))
