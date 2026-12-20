from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Created, Owned, Timestamps

if TYPE_CHECKING:
    from app.models import User


class TransactionTag(Owned, Timestamps, Base):
    __tablename__ = "transaction_tags"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_transaction_tags_user_name"),
        CheckConstraint("char_length(trim(name)) > 0", name="tag_name_not_empty"),
        Index(None, "user_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(60))
    color: Mapped[str | None] = mapped_column(String(7))
    is_archived: Mapped[bool] = mapped_column(server_default=false())
    user: Mapped["User"] = relationship(back_populates="transaction_tags")
    links: Mapped[list["TransactionTagLink"]] = relationship(
        back_populates="tag", passive_deletes="all"
    )


class TransactionTagLink(Created, Base):
    __tablename__ = "transaction_tag_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "transaction_id"],
            ["transactions.user_id", "transactions.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "tag_id"],
            ["transaction_tags.user_id", "transaction_tags.id"],
            ondelete="CASCADE",
        ),
        Index(None, "tag_id"),
        Index(None, "user_id", "transaction_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=False
    )
    transaction_id: Mapped[UUID] = mapped_column(primary_key=True)
    tag_id: Mapped[UUID] = mapped_column(primary_key=True)
    tag: Mapped[TransactionTag] = relationship(back_populates="links")
