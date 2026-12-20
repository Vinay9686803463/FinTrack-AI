from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import choice, positive

if TYPE_CHECKING:
    from app.models import GoalContribution, User


class SavingsGoal(Owned, Timestamps, Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        positive("target_amount"),
        choice("status", ("ACTIVE", "COMPLETED", "PAUSED", "CANCELLED")),
    )

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None]
    target_amount: Mapped[Decimal]
    target_date: Mapped[date | None]
    icon: Mapped[str | None] = mapped_column(String(64))
    color: Mapped[str | None] = mapped_column(String(7))
    status: Mapped[str] = mapped_column(String(12), server_default="ACTIVE")
    user: Mapped["User"] = relationship(back_populates="savings_goals")
    contributions: Mapped[list["GoalContribution"]] = relationship(
        back_populates="goal", foreign_keys="GoalContribution.goal_id", passive_deletes="all"
    )
