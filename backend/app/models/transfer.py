from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import owned_fk, positive

if TYPE_CHECKING:
    from app.models import Account, User


class Transfer(Owned, Timestamps, Base):
    __tablename__ = "transfers"
    __table_args__ = (
        owned_fk("source_account_id", "accounts"),
        owned_fk("destination_account_id", "accounts"),
        CheckConstraint("source_account_id <> destination_account_id", name="different_accounts"),
        CheckConstraint("btrim(idempotency_key) <> ''", name="request_key"),
        positive(),
        UniqueConstraint("user_id", "idempotency_key"),
        Index(None, "user_id", "transfer_date"),
        Index(None, "source_account_id"),
        Index(None, "destination_account_id"),
    )

    source_account_id: Mapped[UUID] = mapped_column()
    destination_account_id: Mapped[UUID] = mapped_column()
    amount: Mapped[Decimal]
    transfer_date: Mapped[date]
    description: Mapped[str | None]
    reference_number: Mapped[str | None] = mapped_column(String(128))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    user: Mapped["User"] = relationship(back_populates="transfers")
    source: Mapped["Account"] = relationship(
        back_populates="outgoing_transfers", foreign_keys=[source_account_id]
    )
    destination: Mapped["Account"] = relationship(
        back_populates="incoming_transfers", foreign_keys=[destination_account_id]
    )
