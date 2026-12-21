from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Created

FLOW = ("INCOME", "EXPENSE")
FREQUENCIES = ("DAILY", "WEEKLY", "BIWEEKLY", "MONTHLY", "QUARTERLY", "HALF_YEARLY", "YEARLY")


class AdvancedOwner:
    """0004 tables use application-generated UUIDs and cascading owner FKs."""

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


METHODS = ("CASH", "UPI", "CREDIT_CARD", "DEBIT_CARD", "NET_BANKING", "WALLET", "OTHER")


def choice(column: str, values: tuple[str, ...]) -> CheckConstraint:
    """For schema constants only, never request data."""
    return CheckConstraint(f"{column} IN {values}", name=column)


def positive(column: str = "amount", *, allow_zero: bool = False) -> CheckConstraint:
    # PostgreSQL considers numeric NaN greater than all finite numbers.
    operator = ">=" if allow_zero else ">"
    return CheckConstraint(
        f"{column} {operator} 0 AND {column} <> 'NaN'::numeric", name=f"{column}_range"
    )


def owned_fk(column: str, parent: str, *, delete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["user_id", column], [f"{parent}.user_id", f"{parent}.id"], ondelete=delete
    )


def token_checks() -> tuple[CheckConstraint, ...]:
    return (
        CheckConstraint("token_hash ~ '^[a-f0-9]{64}$'", name="token_digest"),
        CheckConstraint("expires_at > created_at", name="expiry"),
    )


class Token(Created):
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(index=True)
