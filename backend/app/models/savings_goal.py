from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, Index, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import Account, GoalContribution, User


class SavingsGoal(Owned, Timestamps, Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        owned_fk("linked_account_id", "accounts"),
        positive("target_amount"),
        choice("status", ("ACTIVE", "COMPLETED", "PAUSED", "CANCELLED")),
        Index("ix_savings_goals_user_id_archived_status", "user_id", "is_archived", "status"),
    )

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None]
    target_amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    target_date: Mapped[date | None]
    linked_account_id: Mapped[UUID | None] = mapped_column()
    icon: Mapped[str | None] = mapped_column(String(64))
    color: Mapped[str | None] = mapped_column(String(7))
    status: Mapped[str] = mapped_column(String(12), server_default="ACTIVE")
    is_archived: Mapped[bool] = mapped_column(server_default=false())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="savings_goals")
    contributions: Mapped[list["GoalContribution"]] = relationship(
        back_populates="goal", foreign_keys="GoalContribution.goal_id", passive_deletes="all"
    )
