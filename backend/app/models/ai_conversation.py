from typing import TYPE_CHECKING

from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps

if TYPE_CHECKING:
    from app.models import AIMessage, User


class AIConversation(Owned, Timestamps, Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (UniqueConstraint("user_id", "id"),)

    title: Mapped[str] = mapped_column(String(200))
    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["AIMessage"]] = relationship(
        back_populates="conversation",
        foreign_keys="AIMessage.conversation_id",
        passive_deletes="all",
    )
