from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import choice, owned_fk, positive

if TYPE_CHECKING:
    from app.models import Account, SavingsGoal, User


class GoalContribution(Owned, Timestamps, Base):
    __tablename__ = "goal_contributions"
    __table_args__ = (
        owned_fk("goal_id", "savings_goals"),
        owned_fk("account_id", "accounts"),
        positive(),
        choice("contribution_type", ("DEPOSIT", "WITHDRAWAL")),
        Index(None, "user_id", "goal_id", "account_id"),
        Index(
            "ix_goal_entries_history", "user_id", "goal_id", "contribution_date", "created_at", "id"
        ),
        Index(
            "uq_goal_contributions_user_id_idempotency_key",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    goal_id: Mapped[UUID] = mapped_column()
    account_id: Mapped[UUID] = mapped_column()
    amount: Mapped[Decimal]
    contribution_date: Mapped[date]
    contribution_type: Mapped[str] = mapped_column(String(12))
    notes: Mapped[str | None]
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    user: Mapped["User"] = relationship(back_populates="contributions")
    goal: Mapped["SavingsGoal"] = relationship(
        back_populates="contributions", foreign_keys=[goal_id]
    )
    account: Mapped["Account"] = relationship(
        back_populates="contributions", foreign_keys=[account_id]
    )
