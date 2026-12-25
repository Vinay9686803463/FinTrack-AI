"""Persist user-approved merchant categorization preferences."""

import sqlalchemy as sa
from alembic import op

revision = "0010_ai_merchant_preferences"
down_revision = "0009_ai_infrastructure"


def upgrade() -> None:
    op.create_table(
        "ai_merchant_preferences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("merchant_key", sa.String(length=200), nullable=False),
        sa.Column(
            "category_id",
            sa.Uuid(),
            sa.ForeignKey("categories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "merchant_key"),
    )


def downgrade() -> None:
    op.drop_table("ai_merchant_preferences")
