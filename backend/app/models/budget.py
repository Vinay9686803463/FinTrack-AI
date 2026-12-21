from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Owned, Timestamps
from app.models.common import owned_fk, positive

if TYPE_CHECKING:
    from app.models import Category, User

PERIOD_TYPES = ("WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL", "CUSTOM")


class Budget(Owned, Timestamps, Base):
    __tablename__ = "budgets"
    __table_args__ = (
        positive(),
        CheckConstraint(
            "period_type IN ('WEEKLY','MONTHLY','QUARTERLY','ANNUAL','CUSTOM')",
            name="budget_period_type",
        ),
        CheckConstraint(
            "currency = upper(currency) AND length(currency) = 3", name="budget_currency"
        ),
        CheckConstraint("end_date >= start_date", name="budget_period_dates"),
        CheckConstraint("rollover_cap > 0 AND rollover_cap <> 'NaN'::numeric", name="cap"),
        CheckConstraint(
            "rollover_amount >= 0 AND rollover_amount <> 'NaN'::numeric",
            name="budget_rollover_amount",
        ),
        CheckConstraint("month BETWEEN 1 AND 12", name="month"),
        CheckConstraint("year BETWEEN 1 AND 9999", name="year"),
        CheckConstraint("alert_threshold BETWEEN 1 AND 100", name="threshold"),
        UniqueConstraint("user_id", "id"),
        Index("ix_budgets_user_id_archived_start", "user_id", "is_archived", "start_date"),
        Index(
            "uq_budgets_owner_scope_window_active",
            "user_id",
            "currency",
            "start_date",
            "end_date",
            "category_id",
            unique=True,
            postgresql_where=text("is_archived = false"),
            postgresql_nulls_not_distinct=True,
        ),
    )

    name: Mapped[str] = mapped_column(String(120), server_default="Budget")
    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT")
    )
    amount: Mapped[Decimal]
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    period_type: Mapped[str] = mapped_column(String(12), server_default="MONTHLY")
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    alert_threshold: Mapped[int] = mapped_column(
        SmallInteger, server_default="80"
    )  # legacy/default
    rollover_enabled: Mapped[bool] = mapped_column(server_default=false())
    rollover_cap: Mapped[Decimal | None]
    rollover_amount: Mapped[Decimal] = mapped_column(server_default="0")
    is_archived: Mapped[bool] = mapped_column(server_default=false())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # legacy columns kept nullable for backfill compatibility
    month: Mapped[int | None] = mapped_column(SmallInteger)
    year: Mapped[int | None] = mapped_column(SmallInteger)

    user: Mapped["User"] = relationship(back_populates="budgets")
    category: Mapped["Category | None"] = relationship(back_populates="budgets")
    allocations: Mapped[list["BudgetAllocation"]] = relationship(
        back_populates="budget", cascade="all, delete-orphan"
    )
    periods: Mapped[list["BudgetPeriodRecord"]] = relationship(
        back_populates="budget", cascade="all, delete-orphan"
    )
    thresholds: Mapped[list["BudgetThreshold"]] = relationship(
        back_populates="budget", cascade="all, delete-orphan"
    )


class BudgetAllocation(Owned, Timestamps, Base):
    __tablename__ = "budget_allocations"
    __table_args__ = (
        owned_fk("budget_id", "budgets", delete="CASCADE"),
        positive(),
        UniqueConstraint("budget_id", "category_id", name="uq_budget_allocation_budget_category"),
        Index("ix_budget_allocations_user_budget", "user_id", "budget_id"),
    )

    budget_id: Mapped[UUID] = mapped_column()
    category_id: Mapped[UUID] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    amount: Mapped[Decimal]

    budget: Mapped["Budget"] = relationship(back_populates="allocations")


class BudgetPeriodRecord(Owned, Timestamps, Base):
    __tablename__ = "budget_period_records"
    __table_args__ = (
        owned_fk("budget_id", "budgets", delete="CASCADE"),
        positive("allocated_amount"),
        CheckConstraint(
            "rollover_in >= 0 AND rollover_in <> 'NaN'::numeric", name="budget_period_rollover"
        ),
        CheckConstraint(
            "effective_amount >= 0 AND effective_amount <> 'NaN'::numeric",
            name="budget_period_effective",
        ),
        CheckConstraint(
            "spent_amount >= 0 AND spent_amount <> 'NaN'::numeric", name="budget_period_spent"
        ),
        CheckConstraint("end_date >= start_date", name="budget_period_record_dates"),
        UniqueConstraint("budget_id", "start_date", "end_date", name="uq_budget_period_window"),
        Index("ix_budget_history", "user_id", "budget_id", "start_date"),
    )

    budget_id: Mapped[UUID] = mapped_column()
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    allocated_amount: Mapped[Decimal]
    rollover_in: Mapped[Decimal] = mapped_column(server_default="0")
    effective_amount: Mapped[Decimal]
    spent_amount: Mapped[Decimal] = mapped_column(server_default="0")
    currency: Mapped[str] = mapped_column(String(3), server_default="INR")
    is_closed: Mapped[bool] = mapped_column(server_default=false())

    budget: Mapped["Budget"] = relationship(back_populates="periods")


class BudgetThreshold(Owned, Timestamps, Base):
    __tablename__ = "budget_thresholds"
    __table_args__ = (
        owned_fk("budget_id", "budgets", delete="CASCADE"),
        CheckConstraint("percentage BETWEEN 1 AND 1000", name="budget_threshold_percentage"),
        UniqueConstraint("budget_id", "percentage", name="uq_budget_threshold_budget_percentage"),
        Index("ix_budget_thresholds_user_budget", "user_id", "budget_id"),
    )

    budget_id: Mapped[UUID] = mapped_column()
    percentage: Mapped[int] = mapped_column(SmallInteger)

    budget: Mapped["Budget"] = relationship(back_populates="thresholds")
