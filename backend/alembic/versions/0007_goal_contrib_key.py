"""Goal contribution idempotency key.

Revision ID: 0007_goal_contrib_key
Revises: 0006_budget_goals
Create Date: 2026-12-21 23:59:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_goal_contrib_key"
down_revision = "0006_budget_goals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "goal_contributions", sa.Column("idempotency_key", sa.String(length=128), nullable=True)
    )
    op.create_index(
        "uq_goal_contributions_user_id_idempotency_key",
        "goal_contributions",
        ["user_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_goal_contributions_user_id_idempotency_key", table_name="goal_contributions"
    )
    op.drop_column("goal_contributions", "idempotency_key")
