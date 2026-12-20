"""Add session families without replacing any Step 2 rows."""

import sqlalchemy as sa
from alembic import context, op
from alembic.util import CommandError

revision = "0002_auth_sessions"
down_revision = "0001_fintrack"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "refresh_tokens",
        sa.Column(
            "session_id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")
        ),
    )
    for column in ("session_started_at", "last_activity_at"):
        op.add_column("refresh_tokens", sa.Column(column, sa.DateTime(timezone=True)))
        op.execute(f"UPDATE refresh_tokens SET {column} = created_at")
        op.alter_column("refresh_tokens", column, nullable=False, server_default=sa.func.now())
    op.add_column("refresh_tokens", sa.Column("rotated_at", sa.DateTime(timezone=True)))
    op.create_index("ix_refresh_tokens_user_session", "refresh_tokens", ["user_id", "session_id"])
    op.create_index(
        "uq_refresh_tokens_live_session",
        "refresh_tokens",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    if not context.is_offline_mode() and not op.get_bind().scalar(
        sa.text("""
        SELECT current_database() ~ '^fintrack_test_[0-9a-f]{32}$'
           AND (inet_server_addr() IS NULL OR inet_server_addr() IN ('127.0.0.1', '::1'))
    """)
    ):
        raise CommandError("Rollback requires a disposable local test database.")
    op.drop_index("uq_refresh_tokens_live_session", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_user_session", table_name="refresh_tokens")
    for column in ("rotated_at", "last_activity_at", "session_started_at", "session_id"):
        op.drop_column("refresh_tokens", column)
