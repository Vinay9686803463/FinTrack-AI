from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Created
from app.models.common import choice

if TYPE_CHECKING:
    from app.models import User


class AuditLog(Created, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        choice("action", ("CREATE", "UPDATE", "ARCHIVE", "DELETE", "LOGIN", "LOGOUT")),
        choice(
            "entity_type",
            (
                "USER",
                "CATEGORY",
                "ANNOUNCEMENT",
                "SYSTEM_SETTING",
                "SESSION",
                "ACCOUNT",
                "TRANSACTION",
                "TRANSFER",
                "RECEIPT",
                "BUDGET",
                "BUDGET_ALLOCATION",
                "BUDGET_ALERT",
                "BUDGET_PERIOD",
                "GOAL",
                "GOAL_CONTRIBUTION",
            ),
        ),
        CheckConstraint(
            """metadata_json IN ('{}'::jsonb, '{"outcome":"SUCCESS"}'::jsonb,
            '{"outcome":"FAILURE"}'::jsonb, '{"outcome":"DENIED"}'::jsonb)""",
            name="safe_metadata",
        ),
        Index(None, "actor_user_id", "created_at"),
    )

    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(32))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[UUID | None]
    metadata_json: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    actor: Mapped["User | None"] = relationship(back_populates="audit_logs")
