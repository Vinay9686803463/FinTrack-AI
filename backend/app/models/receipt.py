from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import Transaction, User


class Receipt(Owned, Timestamps, Base):
    __tablename__ = "receipts"
    __table_args__ = (
        owned_fk("transaction_id", "transactions"),
        choice("processing_status", ("PENDING", "PROCESSING", "COMPLETED", "FAILED")),
        positive("extracted_amount", allow_zero=True),
        CheckConstraint(
            "storage_key ~ '^[a-zA-Z0-9_-][a-zA-Z0-9_./-]*$' AND position('..' in storage_key) = 0",
            name="private_key",
        ),
        Index(None, "user_id", "transaction_id"),
        Index("ix_receipts_user_id_file_hash", "user_id", "file_hash"),
    )

    transaction_id: Mapped[UUID | None] = mapped_column()
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger, server_default="0")
    file_hash: Mapped[str | None] = mapped_column(String(64))
    merchant_name: Mapped[str | None] = mapped_column(String(200))
    extracted_amount: Mapped[Decimal | None]
    extracted_date: Mapped[date | None]
    extracted_data: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    processing_status: Mapped[str] = mapped_column(String(16), server_default="PENDING")
    user: Mapped["User"] = relationship(back_populates="receipts")
    transaction: Mapped["Transaction | None"] = relationship(
        back_populates="receipts", foreign_keys=[transaction_id]
    )
