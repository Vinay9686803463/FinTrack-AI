from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Owned, Timestamps


class AIMerchantPreference(Owned, Timestamps, Base):
    __tablename__ = "ai_merchant_preferences"
    __table_args__ = (UniqueConstraint("user_id", "merchant_key"),)

    merchant_key: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[UUID] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
