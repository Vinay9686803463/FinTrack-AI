from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Created, Timestamps
from app.models.common import AdvancedOwner, owned_fk

if TYPE_CHECKING:
    from app.models import User


class ImportBatch(AdvancedOwner, Timestamps, Base):
    __tablename__ = "import_batches"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        CheckConstraint("status IN ('PREVIEWED','CONFIRMED','FAILED')", name="import_batch_status"),
        Index("ix_import_batches_user_created", "user_id", "created_at"),
        Index(None, "user_id", "file_checksum"),
    )
    file_name: Mapped[str] = mapped_column(String(255))
    file_checksum: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), server_default="PREVIEWED")
    total_rows: Mapped[int] = mapped_column(server_default="0")
    imported_rows: Mapped[int] = mapped_column(server_default="0")
    duplicate_rows: Mapped[int] = mapped_column(server_default="0")
    failed_rows: Mapped[int] = mapped_column(server_default="0")
    summary: Mapped[str | None] = mapped_column(Text)
    preview: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    user: Mapped["User"] = relationship(back_populates="import_batches")
    rows: Mapped[list["ImportBatchRow"]] = relationship(
        back_populates="batch", passive_deletes="all"
    )


class ImportBatchRow(AdvancedOwner, Created, Base):
    __tablename__ = "import_batch_rows"
    __table_args__ = (
        owned_fk("batch_id", "import_batches", delete="CASCADE"),
        CheckConstraint(
            "status IN ('IMPORTED','DUPLICATE','FAILED','SKIPPED')", name="import_row_status"
        ),
        UniqueConstraint("batch_id", "row_number", name="uq_import_batch_row"),
        Index("ix_import_batch_rows_batch", "batch_id", "row_number"),
        Index("ix_import_batch_rows_user_fingerprint", "user_id", "fingerprint"),
    )
    batch_id: Mapped[UUID]
    row_number: Mapped[int]
    fingerprint: Mapped[str | None] = mapped_column(String(128))
    external_reference: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20))
    error_message: Mapped[str | None] = mapped_column(Text)
    transaction_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL")
    )
    batch: Mapped[ImportBatch] = relationship(back_populates="rows")
