from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import positive

if TYPE_CHECKING:
    from app.models import Category, User


class Budget(Owned, Timestamps, Base):
    __tablename__ = "budgets"
    __table_args__ = (
        positive(),
        CheckConstraint("month BETWEEN 1 AND 12", name="month"),
        CheckConstraint("year BETWEEN 1 AND 9999", name="year"),
        CheckConstraint("alert_threshold BETWEEN 1 AND 100", name="threshold"),
        UniqueConstraint(
            "user_id", "year", "month", "category_id", postgresql_nulls_not_distinct=True
        ),
    )

    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT")
    )
    amount: Mapped[Decimal]
    month: Mapped[int] = mapped_column(SmallInteger)
    year: Mapped[int] = mapped_column(SmallInteger)
    alert_threshold: Mapped[int] = mapped_column(SmallInteger, server_default="80")
    user: Mapped["User"] = relationship(back_populates="budgets")
    category: Mapped["Category | None"] = relationship(back_populates="budgets")
