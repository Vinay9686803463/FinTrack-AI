from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, false, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps
from app.models.common import FLOW, choice

if TYPE_CHECKING:
    from app.models import Budget, ExpensePrediction, RecurringTransaction, Transaction, User


class Category(Timestamps, Base):
    __tablename__ = "categories"

    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(100))
    category_type: Mapped[str] = mapped_column(String(10))
    icon: Mapped[str | None] = mapped_column(String(64))
    color: Mapped[str | None] = mapped_column(String(7))
    is_default: Mapped[bool] = mapped_column(server_default=false())
    is_active: Mapped[bool] = mapped_column(server_default=true())

    __table_args__ = (
        choice("category_type", FLOW),
        CheckConstraint("is_default = (user_id IS NULL)", name="scope"),
        CheckConstraint("btrim(name) <> ''", name="name"),
        Index(
            "uq_categories_scope_name",
            user_id,
            category_type,
            func.lower(func.btrim(name)),
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )

    user: Mapped["User | None"] = relationship(back_populates="categories")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="category", passive_deletes="all"
    )
    budgets: Mapped[list["Budget"]] = relationship(back_populates="category", passive_deletes="all")
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        back_populates="category", passive_deletes="all"
    )
    predictions: Mapped[list["ExpensePrediction"]] = relationship(
        back_populates="category", passive_deletes="all"
    )
