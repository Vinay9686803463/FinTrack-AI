"""Add receipt file hash for duplicate detection."""

import sqlalchemy as sa
from alembic import op

revision = "0011_receipt_hash_and_extraction"
down_revision = "0010_ai_merchant_preferences"


def upgrade() -> None:
    op.add_column("receipts", sa.Column("file_hash", sa.String(length=64), nullable=True))
    op.create_index("ix_receipts_user_id_file_hash", "receipts", ["user_id", "file_hash"])


def downgrade() -> None:
    op.drop_index("ix_receipts_user_id_file_hash", table_name="receipts")
    op.drop_column("receipts", "file_hash")
