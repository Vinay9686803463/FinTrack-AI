"""Add advanced transaction management tables and columns.

Revision ID: 0004_advanced_transactions
Revises: 0003_finance_management
Create Date: 2026-12-20 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_advanced_transactions"
down_revision: str | Sequence[str] | None = "0003_finance_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
UTC = sa.text("CURRENT_TIMESTAMP")


def _utc(column: str) -> sa.Column:
    return sa.Column(column, sa.DateTime(timezone=True), nullable=False, server_default=UTC)


def upgrade() -> None:
    # --- recurring transactions extensions ---
    op.add_column("recurring_transactions", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "recurring_transactions",
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
    )
    op.add_column(
        "recurring_transactions",
        sa.Column("interval_count", sa.SmallInteger(), nullable=False, server_default="1"),
    )
    op.add_column(
        "recurring_transactions",
        sa.Column("mode", sa.String(length=10), nullable=False, server_default="MANUAL"),
    )
    op.add_column(
        "recurring_transactions",
        sa.Column("status", sa.String(length=12), nullable=False, server_default="ACTIVE"),
    )
    op.add_column(
        "recurring_transactions",
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Asia/Kolkata"),
    )
    op.create_check_constraint(
        "rt_currency", "recurring_transactions", "currency = upper(currency)"
    )
    op.create_check_constraint("rt_interval", "recurring_transactions", "interval_count > 0")
    op.create_check_constraint(
        "rt_mode", "recurring_transactions", "mode IN ('AUTOMATIC','MANUAL')"
    )
    op.create_check_constraint(
        "rt_status",
        "recurring_transactions",
        "status IN ('ACTIVE','PAUSED','COMPLETED','CANCELLED')",
    )
    # widen frequency column and replace constraint
    op.alter_column(
        "recurring_transactions",
        "frequency",
        existing_type=sa.String(length=10),
        type_=sa.String(length=12),
    )
    op.drop_constraint(
        op.f("ck_recurring_transactions_frequency"), "recurring_transactions", type_="check"
    )
    op.create_check_constraint(
        "frequency",
        "recurring_transactions",
        "frequency IN ('DAILY','WEEKLY','BIWEEKLY','MONTHLY','QUARTERLY','HALF_YEARLY','YEARLY')",
    )
    op.create_index(
        "ix_recurring_transactions_user_status_next",
        "recurring_transactions",
        ["user_id", "status", "next_execution_date"],
    )

    op.create_table(
        "recurring_occurrences",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recurring_transaction_id", UUID, nullable=False),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="PENDING"),
        sa.Column(
            "transaction_id",
            UUID,
            sa.ForeignKey("transactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        _utc("created_at"),
        _utc("updated_at"),
        sa.ForeignKeyConstraint(
            ["user_id", "recurring_transaction_id"],
            ["recurring_transactions.user_id", "recurring_transactions.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "recurring_transaction_id", "scheduled_date", name="uq_recurring_occurrence_date"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','PROCESSED','FAILED','SKIPPED')", name="occurrence_status"
        ),
    )
    op.create_index(
        "ix_recurring_occurrences_user_status_date",
        "recurring_occurrences",
        ["user_id", "status", "scheduled_date"],
    )
    op.create_index(
        "ix_recurring_occurrences_recurring",
        "recurring_occurrences",
        ["recurring_transaction_id", "scheduled_date"],
    )

    # --- subscriptions ---
    op.create_table(
        "subscriptions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
        sa.Column("billing_cycle", sa.String(length=12), nullable=False),
        sa.Column("account_id", UUID, nullable=True),
        sa.Column(
            "category_id", UUID, sa.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column("next_renewal_date", sa.Date(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("trial_end_date", sa.Date(), nullable=True),
        sa.Column("cancellation_date", sa.Date(), nullable=True),
        sa.Column("reminder_days_before", sa.SmallInteger(), nullable=False, server_default="3"),
        sa.Column("status", sa.String(length=12), nullable=False, server_default="ACTIVE"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("linked_recurring_transaction_id", UUID, nullable=True),
        _utc("created_at"),
        _utc("updated_at"),
        sa.ForeignKeyConstraint(
            ["user_id", "account_id"], ["accounts.user_id", "accounts.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "linked_recurring_transaction_id"],
            ["recurring_transactions.user_id", "recurring_transactions.id"],
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name="subscription_amount_range"
        ),
        sa.CheckConstraint("currency = upper(currency)", name="subscription_currency"),
        sa.CheckConstraint(
            "billing_cycle IN ("
            "'DAILY','WEEKLY','BIWEEKLY','MONTHLY','QUARTERLY','HALF_YEARLY','YEARLY')",
            name="subscription_cycle",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE','PAUSED','TRIAL','CANCELLED')", name="subscription_status"
        ),
        sa.CheckConstraint("reminder_days_before >= 0", name="subscription_reminder"),
    )
    op.create_index(
        "ix_subscriptions_user_status_next",
        "subscriptions",
        ["user_id", "status", "next_renewal_date"],
    )

    # --- bills extensions ---
    op.add_column("bill_reminders", sa.Column("provider", sa.String(length=120), nullable=True))
    op.add_column(
        "bill_reminders",
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
    )
    op.add_column("bill_reminders", sa.Column("account_id", UUID, nullable=True))
    op.add_column(
        "bill_reminders",
        sa.Column(
            "category_id", UUID, sa.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=True
        ),
    )
    op.add_column(
        "bill_reminders",
        sa.Column("status", sa.String(length=12), nullable=False, server_default="UPCOMING"),
    )
    op.add_column("bill_reminders", sa.Column("frequency", sa.String(length=12), nullable=True))
    op.add_column("bill_reminders", sa.Column("next_due_date", sa.Date(), nullable=True))
    op.add_column(
        "bill_reminders",
        sa.Column(
            "payment_transaction_id",
            UUID,
            sa.ForeignKey("transactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "bill_reminders",
        sa.Column(
            "payment_transfer_id",
            UUID,
            sa.ForeignKey("transfers.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "bill_reminders",
        sa.Column("reminder_days", sa.String(length=40), nullable=False, server_default="3"),
    )
    op.create_foreign_key(
        "fk_bill_reminders_account_owner",
        "bill_reminders",
        "accounts",
        ["user_id", "account_id"],
        ["user_id", "id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint("bill_currency", "bill_reminders", "currency = upper(currency)")
    op.create_check_constraint(
        "bill_status",
        "bill_reminders",
        "status IN ('UPCOMING','DUE_TODAY','OVERDUE','PAID','CANCELLED')",
    )
    op.create_index(
        "ix_bill_reminders_user_status_due", "bill_reminders", ["user_id", "status", "due_date"]
    )

    # --- notifications extensions ---
    op.add_column("notifications", sa.Column("action_url", sa.String(length=300), nullable=True))
    op.add_column("notifications", sa.Column("entity_type", sa.String(length=40), nullable=True))
    op.add_column("notifications", sa.Column("entity_id", UUID, nullable=True))
    op.add_column("notifications", sa.Column("dedupe_key", sa.String(length=200), nullable=True))
    op.add_column(
        "notifications", sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        "notification_type",
        "notifications",
        "notification_type IN ("
        "'BUDGET_ALERT','BILL_REMINDER','GOAL_ACHIEVEMENT','RECURRING_TRANSACTION',"
        "'UNUSUAL_SPENDING','MONTHLY_REPORT','SYSTEM','SUBSCRIPTION_RENEWAL',"
        "'RECURRING_FAILED','IMPORT_COMPLETED')",
    )
    op.create_index(
        "ix_notifications_user_dedupe",
        "notifications",
        ["user_id", "dedupe_key"],
        unique=True,
        postgresql_where=sa.text("dedupe_key IS NOT NULL"),
    )

    op.create_table(
        "notification_preferences",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id",
            UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "bill_reminders_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "subscription_reminders_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "recurring_reminders_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _utc("created_at"),
        _utc("updated_at"),
    )

    # --- tags ---
    op.create_table(
        "transaction_tags",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        _utc("created_at"),
        _utc("updated_at"),
        sa.UniqueConstraint("user_id", "id"),
        sa.UniqueConstraint("user_id", "name", name="uq_transaction_tags_user_name"),
        sa.CheckConstraint("char_length(trim(name)) > 0", name="tag_name_not_empty"),
    )
    op.create_index("ix_transaction_tags_user_name", "transaction_tags", ["user_id", "name"])

    op.create_table(
        "transaction_tag_links",
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("transaction_id", UUID, nullable=False),
        sa.Column("tag_id", UUID, nullable=False),
        _utc("created_at"),
        sa.PrimaryKeyConstraint("transaction_id", "tag_id"),
        sa.ForeignKeyConstraint(
            ["user_id", "transaction_id"],
            ["transactions.user_id", "transactions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "tag_id"],
            ["transaction_tags.user_id", "transaction_tags.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_transaction_tag_links_tag", "transaction_tag_links", ["tag_id"])
    op.create_index(
        "ix_transaction_tag_links_user_tx", "transaction_tag_links", ["user_id", "transaction_id"]
    )

    # --- import batches ---
    op.create_table(
        "import_batches",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_checksum", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PREVIEWED"),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("imported_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary", sa.Text(), nullable=True),
        _utc("created_at"),
        _utc("updated_at"),
        sa.CheckConstraint(
            "status IN ('PREVIEWED','CONFIRMED','FAILED')", name="import_batch_status"
        ),
        sa.UniqueConstraint("user_id", "id"),
    )
    op.create_index("ix_import_batches_user_created", "import_batches", ["user_id", "created_at"])

    op.create_table(
        "import_batch_rows",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("batch_id", UUID, nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(length=128), nullable=True),
        sa.Column("external_reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "transaction_id",
            UUID,
            sa.ForeignKey("transactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        _utc("created_at"),
        sa.ForeignKeyConstraint(
            ["user_id", "batch_id"],
            ["import_batches.user_id", "import_batches.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('IMPORTED','DUPLICATE','FAILED','SKIPPED')", name="import_row_status"
        ),
        sa.UniqueConstraint("batch_id", "row_number", name="uq_import_batch_row"),
    )
    op.create_index("ix_import_batch_rows_batch", "import_batch_rows", ["batch_id", "row_number"])
    op.create_index(
        "ix_import_batch_rows_user_fingerprint", "import_batch_rows", ["user_id", "fingerprint"]
    )


def downgrade() -> None:
    op.drop_index("ix_import_batch_rows_user_fingerprint", table_name="import_batch_rows")
    op.drop_index("ix_import_batch_rows_batch", table_name="import_batch_rows")
    op.drop_table("import_batch_rows")
    op.drop_index("ix_import_batches_user_created", table_name="import_batches")
    op.drop_table("import_batches")

    op.drop_index("ix_transaction_tag_links_user_tx", table_name="transaction_tag_links")
    op.drop_index("ix_transaction_tag_links_tag", table_name="transaction_tag_links")
    op.drop_table("transaction_tag_links")
    op.drop_index("ix_transaction_tags_user_name", table_name="transaction_tags")
    op.drop_table("transaction_tags")

    op.drop_table("notification_preferences")
    op.drop_index("ix_notifications_user_dedupe", table_name="notifications")
    op.drop_constraint(op.f("ck_notifications_notification_type"), "notifications", type_="check")
    op.create_check_constraint(
        "notification_type",
        "notifications",
        "notification_type IN ("
        "'BUDGET_ALERT', 'BILL_REMINDER', 'GOAL_ACHIEVEMENT', "
        "'RECURRING_TRANSACTION', 'UNUSUAL_SPENDING', 'MONTHLY_REPORT', 'SYSTEM')",
    )
    op.drop_column("notifications", "dismissed_at")
    op.drop_column("notifications", "dedupe_key")
    op.drop_column("notifications", "entity_id")
    op.drop_column("notifications", "entity_type")
    op.drop_column("notifications", "action_url")

    op.drop_index("ix_bill_reminders_user_status_due", table_name="bill_reminders")
    op.drop_constraint("bill_status", "bill_reminders", type_="check")
    op.drop_constraint("bill_currency", "bill_reminders", type_="check")
    op.drop_constraint("fk_bill_reminders_account_owner", "bill_reminders", type_="foreignkey")
    op.drop_column("bill_reminders", "reminder_days")
    op.drop_column("bill_reminders", "payment_transfer_id")
    op.drop_column("bill_reminders", "payment_transaction_id")
    op.drop_column("bill_reminders", "next_due_date")
    op.drop_column("bill_reminders", "frequency")
    op.drop_column("bill_reminders", "status")
    op.drop_column("bill_reminders", "category_id")
    op.drop_column("bill_reminders", "account_id")
    op.drop_column("bill_reminders", "currency")
    op.drop_column("bill_reminders", "provider")

    op.drop_index("ix_subscriptions_user_status_next", table_name="subscriptions")
    op.drop_table("subscriptions")

    op.drop_index("ix_recurring_occurrences_recurring", table_name="recurring_occurrences")
    op.drop_index("ix_recurring_occurrences_user_status_date", table_name="recurring_occurrences")
    op.drop_table("recurring_occurrences")

    op.drop_index("ix_recurring_transactions_user_status_next", table_name="recurring_transactions")
    op.drop_constraint(
        op.f("ck_recurring_transactions_frequency"), "recurring_transactions", type_="check"
    )
    op.alter_column(
        "recurring_transactions",
        "frequency",
        existing_type=sa.String(length=12),
        type_=sa.String(length=10),
    )
    op.create_check_constraint(
        "frequency",
        "recurring_transactions",
        "frequency IN ('DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY')",
    )
    op.drop_constraint("rt_status", "recurring_transactions", type_="check")
    op.drop_constraint("rt_mode", "recurring_transactions", type_="check")
    op.drop_constraint("rt_interval", "recurring_transactions", type_="check")
    op.drop_constraint("rt_currency", "recurring_transactions", type_="check")
    op.drop_column("recurring_transactions", "timezone")
    op.drop_column("recurring_transactions", "status")
    op.drop_column("recurring_transactions", "mode")
    op.drop_column("recurring_transactions", "interval_count")
    op.drop_column("recurring_transactions", "currency")
    op.drop_column("recurring_transactions", "description")
