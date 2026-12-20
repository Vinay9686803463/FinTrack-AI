"""Add account limits, reversible voids and receipt metadata without replacing rows."""

import sqlalchemy as sa
from alembic import context, op
from alembic.util import CommandError

revision = "0003_finance_management"
down_revision = "0002_auth_sessions"
branch_labels = None
depends_on = None

_DISPOSABLE = """
SELECT current_database() ~ '^fintrack_test_[0-9a-f]{32}$'
   AND (inet_server_addr() IS NULL OR inet_server_addr() IN ('127.0.0.1', '::1'))
"""


def upgrade() -> None:
    op.add_column("accounts", sa.Column("description", sa.String(length=500), nullable=True))
    op.add_column("accounts", sa.Column("credit_limit", sa.Numeric(19, 2), nullable=True))
    op.create_check_constraint(
        "credit_limit_range",
        "accounts",
        "credit_limit IS NULL OR (credit_limit > 0 AND credit_limit <> 'NaN'::numeric)",
    )
    op.add_column(
        "transactions",
        sa.Column("is_void", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("transactions", sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint("void_stamp", "transactions", "voided_at IS NULL OR is_void")
    op.add_column(
        "receipts",
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
    )
    op.drop_constraint("entity_type", "audit_logs", type_="check")
    op.create_check_constraint(
        "entity_type",
        "audit_logs",
        "entity_type IN ("
        "'USER', 'CATEGORY', 'ANNOUNCEMENT', 'SYSTEM_SETTING', 'SESSION', "
        "'ACCOUNT', 'TRANSACTION', 'TRANSFER', 'RECEIPT'"
        ")",
    )


def downgrade() -> None:
    if not context.is_offline_mode() and not op.get_bind().scalar(sa.text(_DISPOSABLE)):
        raise CommandError("Rollback requires a disposable local test database.")
    op.drop_constraint("entity_type", "audit_logs", type_="check")
    op.create_check_constraint(
        "entity_type",
        "audit_logs",
        "entity_type IN ('USER', 'CATEGORY', 'ANNOUNCEMENT', 'SYSTEM_SETTING', 'SESSION')",
    )
    op.drop_column("receipts", "size_bytes")
    op.drop_constraint("void_stamp", "transactions", type_="check")
    op.drop_column("transactions", "voided_at")
    op.drop_column("transactions", "is_void")
    op.drop_constraint("credit_limit_range", "accounts", type_="check")
    op.drop_column("accounts", "credit_limit")
    op.drop_column("accounts", "description")
