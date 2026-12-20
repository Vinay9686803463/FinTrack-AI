from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps
from app.models.common import choice

if TYPE_CHECKING:
    from app.models import User


class SystemSetting(Timestamps, Base):
    __tablename__ = "system_settings"
    __table_args__ = (
        choice("setting_key", ("maintenance_mode", "registration_enabled")),
        CheckConstraint("jsonb_typeof(setting_value) = 'boolean'", name="boolean_flags"),
        CheckConstraint(
            "description IN ('Maintenance mode', 'Registration enabled')", name="public_label"
        ),
    )

    setting_key: Mapped[str] = mapped_column(String(64), unique=True)
    setting_value: Mapped[bool] = mapped_column(JSONB)
    description: Mapped[str | None] = mapped_column(String(128))
    updated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    editor: Mapped["User | None"] = relationship(back_populates="updated_settings")
