from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Created, Owned
from app.models.common import choice, owned_fk

if TYPE_CHECKING:
    from app.models import AIConversation, User


class AIMessage(Owned, Created, Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        owned_fk("conversation_id", "ai_conversations", delete="CASCADE"),
        choice("role", ("USER", "ASSISTANT")),
        Index(None, "user_id", "conversation_id", "created_at"),
    )

    conversation_id: Mapped[UUID] = mapped_column()
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str]
    user: Mapped["User"] = relationship(back_populates="messages")
    conversation: Mapped["AIConversation"] = relationship(
        back_populates="messages", foreign_keys=[conversation_id]
    )
