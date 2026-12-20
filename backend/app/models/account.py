from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import choice

if TYPE_CHECKING:
    from app.models import GoalContribution, RecurringTransaction, Transaction, Transfer, User


class Account(Owned, Timestamps, Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        choice("account_type", ("CASH", "BANK", "SAVINGS", "CREDIT_CARD", "WALLET", "OTHER")),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("opening_balance <> 'NaN'::numeric", name="finite_balance"),
        CheckConstraint(
            "credit_limit IS NULL OR (credit_limit > 0 AND credit_limit <> 'NaN'::numeric)",
            name="credit_limit_range",
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    account_type: Mapped[str] = mapped_column(String(16))
    opening_balance: Mapped[Decimal] = mapped_column(server_default="0.00")
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    institution_name: Mapped[str | None] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(String(500))
    credit_limit: Mapped[Decimal | None] = mapped_column()
    color: Mapped[str | None] = mapped_column(String(7))
    icon: Mapped[str | None] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(server_default=true())
    user: Mapped["User"] = relationship(back_populates="accounts")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="account", foreign_keys="Transaction.account_id", passive_deletes="all"
    )
    outgoing_transfers: Mapped[list["Transfer"]] = relationship(
        back_populates="source", foreign_keys="Transfer.source_account_id", passive_deletes="all"
    )
    incoming_transfers: Mapped[list["Transfer"]] = relationship(
        back_populates="destination",
        foreign_keys="Transfer.destination_account_id",
        passive_deletes="all",
    )
    contributions: Mapped[list["GoalContribution"]] = relationship(
        back_populates="account", foreign_keys="GoalContribution.account_id", passive_deletes="all"
    )
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        back_populates="account",
        foreign_keys="RecurringTransaction.account_id",
        passive_deletes="all",
    )
