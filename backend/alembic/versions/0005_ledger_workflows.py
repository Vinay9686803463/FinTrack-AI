"""Keep schedule anchors, transfer destinations, preview data and replay identity.

Revision ID: 0005_ledger_workflows
Revises: 0004_advanced_transactions
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_ledger_workflows"
down_revision = "0004_advanced_transactions"


def upgrade():
    op.add_column(
        "recurring_transactions",
        sa.Column("reminder_days_before", sa.SmallInteger(), nullable=False, server_default="1"),
    )
    op.create_check_constraint(
        "notice", "recurring_transactions", "reminder_days_before BETWEEN 0 AND 365"
    )
    # Legacy schedules predate the currency/status fields. Do not reactivate inactive rows.
    op.execute("""
        UPDATE recurring_transactions r SET currency=a.currency,
          status=CASE WHEN NOT r.is_active AND r.status='ACTIVE' THEN 'PAUSED' ELSE r.status END
        FROM accounts a WHERE a.id=r.account_id AND a.user_id=r.user_id AND
        (r.currency<>a.currency OR (NOT r.is_active AND r.status='ACTIVE'))
    """)
    op.add_column(
        "bill_reminders",
        sa.Column("bill_type", sa.String(16), nullable=False, server_default="CUSTOM"),
    )
    op.add_column("bill_reminders", sa.Column("destination_account_id", sa.Uuid()))
    op.add_column("bill_reminders", sa.Column("anchor_date", sa.Date()))
    op.add_column("bill_reminders", sa.Column("series_id", sa.Uuid()))
    op.create_foreign_key(
        None,
        "bill_reminders",
        "accounts",
        ["user_id", "destination_account_id"],
        ["user_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(None, "bill_reminders", ["user_id", "series_id", "due_date"])
    op.create_check_constraint(
        "bill_type",
        "bill_reminders",
        "bill_type IN ('ELECTRICITY','WATER','INTERNET','MOBILE','RENT','INSURANCE',"
        "'LOAN','CREDIT_CARD','TRANSFER','CUSTOM')",
    )
    op.create_check_constraint(
        "payment_link",
        "bill_reminders",
        "payment_transaction_id IS NULL OR payment_transfer_id IS NULL",
    )
    op.execute("UPDATE bill_reminders SET status='PAID' WHERE is_paid AND status<>'PAID'")
    op.add_column("import_batches", sa.Column("preview", JSONB()))
    op.create_index(None, "import_batches", ["user_id", "file_checksum"])
    op.add_column(
        "transactions", sa.Column("source", sa.String(16), nullable=False, server_default="MANUAL")
    )
    op.create_check_constraint(
        "source", "transactions", "source IN ('MANUAL','RECURRING','SUBSCRIPTION','BILL','IMPORT')"
    )
    op.execute(
        "UPDATE transactions SET source='RECURRING' WHERE recurring_transaction_id IS NOT NULL"
    )
    op.create_index(None, "transactions", ["user_id", "source", "transaction_date"])
    op.create_index(None, "transactions", ["user_id", "reference_number"])
    op.create_index(None, "subscriptions", ["user_id", "linked_recurring_transaction_id"])
    op.create_index(None, "bill_reminders", ["user_id", "payment_transfer_id"])
    op.create_table(
        "bulk_requests",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("request_key", sa.Uuid(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("user_id", "request_key"),
    )


def downgrade():
    op.drop_table("bulk_requests")
    op.drop_index("ix_bill_reminders_user_id_payment_transfer_id", table_name="bill_reminders")
    op.drop_index(
        "ix_subscriptions_user_id_linked_recurring_transaction_id", table_name="subscriptions"
    )
    op.drop_index("ix_transactions_user_id_reference_number", table_name="transactions")
    op.drop_column("transactions", "source")
    op.drop_column("import_batches", "preview")
    op.drop_index("ix_import_batches_user_id_file_checksum", table_name="import_batches")
    op.drop_constraint("payment_link", "bill_reminders", type_="check")
    for name in ("bill_type", "destination_account_id", "anchor_date", "series_id"):
        op.drop_column("bill_reminders", name)
    op.drop_column("recurring_transactions", "reminder_days_before")
