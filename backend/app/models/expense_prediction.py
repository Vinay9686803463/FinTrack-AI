from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned
from app.models.common import positive

if TYPE_CHECKING:
    from app.models import Category, User


class ExpensePrediction(Owned, Base):
    __tablename__ = "expense_predictions"
    __table_args__ = (
        positive("predicted_amount", allow_zero=True),
        CheckConstraint("prediction_month BETWEEN 1 AND 12", name="month"),
        CheckConstraint("prediction_year BETWEEN 1 AND 9999", name="year"),
        CheckConstraint("confidence_score BETWEEN 0 AND 1", name="confidence"),
        UniqueConstraint(
            "user_id",
            "prediction_year",
            "prediction_month",
            "category_id",
            postgresql_nulls_not_distinct=True,
        ),
    )

    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT")
    )
    predicted_amount: Mapped[Decimal]
    prediction_month: Mapped[int] = mapped_column(SmallInteger)
    prediction_year: Mapped[int] = mapped_column(SmallInteger)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    model_version: Mapped[str] = mapped_column(String(64))
    generated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    user: Mapped["User"] = relationship(back_populates="predictions")
    category: Mapped["Category | None"] = relationship(back_populates="predictions")
