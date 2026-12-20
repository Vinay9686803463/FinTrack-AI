"""initial schema

Revision ID: 0001_fintrack
Revises: base
Create Date: 2026-12-20 16:42:41.994922

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from alembic.util import CommandError
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_fintrack"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "users",
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("google_id", sa.String(length=255), nullable=True),
        sa.Column("profile_image_url", sa.String(), nullable=True),
        sa.Column("phone_number", sa.String(length=24), nullable=True),
        sa.Column("role", sa.String(length=10), server_default="USER", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "email = lower(btrim(email)) AND email <> ''", name=op.f("ck_users_normalized_email")
        ),
        sa.CheckConstraint(
            "password_hash LIKE '$argon2id$%'", name=op.f("ck_users_encoded_password")
        ),
        sa.CheckConstraint("role IN ('USER', 'ADMIN')", name=op.f("ck_users_role")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("google_id", name=op.f("uq_users_google_id")),
    )
    op.create_table(
        "accounts",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("account_type", sa.String(length=16), nullable=False),
        sa.Column(
            "opening_balance",
            sa.Numeric(precision=19, scale=2),
            server_default="0.00",
            nullable=False,
        ),
        sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False),
        sa.Column("institution_name", sa.String(length=150), nullable=True),
        sa.Column("color", sa.String(length=7), nullable=True),
        sa.Column("icon", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "account_type IN ('CASH', 'BANK', 'SAVINGS', 'CREDIT_CARD', 'WALLET', 'OTHER')",
            name=op.f("ck_accounts_account_type"),
        ),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name=op.f("ck_accounts_currency")),
        sa.CheckConstraint(
            "opening_balance <> 'NaN'::numeric", name=op.f("ck_accounts_finite_balance")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_accounts_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_accounts")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_accounts_user_id_id")),
    )
    op.create_table(
        "ai_conversations",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ai_conversations_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_conversations")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_ai_conversations_user_id_id")),
    )
    op.create_table(
        "announcements",
        sa.Column("admin_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "expires_at > published_at", name=op.f("ck_announcements_publication_window")
        ),
        sa.ForeignKeyConstraint(
            ["admin_id"],
            ["users.id"],
            name=op.f("fk_announcements_admin_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_announcements")),
    )
    op.create_index(op.f("ix_announcements_admin_id"), "announcements", ["admin_id"], unique=False)
    op.create_table(
        "audit_logs",
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "action IN ('CREATE', 'UPDATE', 'ARCHIVE', 'DELETE', 'LOGIN', 'LOGOUT')",
            name=op.f("ck_audit_logs_action"),
        ),
        sa.CheckConstraint(
            "entity_type IN ('USER', 'CATEGORY', 'ANNOUNCEMENT', 'SYSTEM_SETTING', 'SESSION')",
            name=op.f("ck_audit_logs_entity_type"),
        ),
        sa.CheckConstraint(
            """metadata_json IN ('{}'::jsonb, '{"outcome":"SUCCESS"}'::jsonb,
            '{"outcome":"FAILURE"}'::jsonb, '{"outcome":"DENIED"}'::jsonb)""",
            name=op.f("ck_audit_logs_safe_metadata"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_audit_logs_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(
        op.f("ix_audit_logs_actor_user_id_created_at"),
        "audit_logs",
        ["actor_user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "bill_reminders",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("reminder_days_before", sa.SmallInteger(), server_default="3", nullable=False),
        sa.Column("is_paid", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name=op.f("ck_bill_reminders_amount_range")
        ),
        sa.CheckConstraint(
            "is_paid = (paid_at IS NOT NULL)", name=op.f("ck_bill_reminders_payment")
        ),
        sa.CheckConstraint("reminder_days_before >= 0", name=op.f("ck_bill_reminders_notice")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_bill_reminders_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bill_reminders")),
    )
    op.create_index(
        op.f("ix_bill_reminders_due_date_is_paid"),
        "bill_reminders",
        ["due_date", "is_paid"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bill_reminders_user_id_due_date"),
        "bill_reminders",
        ["user_id", "due_date"],
        unique=False,
    )
    op.create_table(
        "categories",
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category_type", sa.String(length=10), nullable=False),
        sa.Column("icon", sa.String(length=64), nullable=True),
        sa.Column("color", sa.String(length=7), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_categories_name")),
        sa.CheckConstraint(
            "category_type IN ('INCOME', 'EXPENSE')", name=op.f("ck_categories_category_type")
        ),
        sa.CheckConstraint("is_default = (user_id IS NULL)", name=op.f("ck_categories_scope")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_categories_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
    )
    op.create_index(
        "uq_categories_scope_name",
        "categories",
        ["user_id", "category_type", sa.literal_column("lower(btrim(name))")],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )
    op.create_table(
        "email_verification_tokens",
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "token_hash ~ '^[a-f0-9]{64}$'", name=op.f("ck_email_verification_tokens_token_digest")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_email_verification_tokens_expiry")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_email_verification_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_verification_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_email_verification_tokens_token_hash")),
    )
    op.create_index(
        op.f("ix_email_verification_tokens_expires_at"),
        "email_verification_tokens",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_email_verification_tokens_user_id"),
        "email_verification_tokens",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "notifications",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("notification_type", sa.String(length=32), nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "notification_type IN ('BUDGET_ALERT', 'BILL_REMINDER', 'GOAL_ACHIEVEMENT', "
            "'RECURRING_TRANSACTION', 'UNUSUAL_SPENDING', 'MONTHLY_REPORT', 'SYSTEM')",
            name=op.f("ck_notifications_notification_type"),
        ),
        sa.CheckConstraint(
            "is_read = (read_at IS NOT NULL)", name=op.f("ck_notifications_read_state")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notifications_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        op.f("ix_notifications_user_id_is_read_created_at"),
        "notifications",
        ["user_id", "is_read", "created_at"],
        unique=False,
    )
    op.create_table(
        "password_reset_tokens",
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "token_hash ~ '^[a-f0-9]{64}$'", name=op.f("ck_password_reset_tokens_token_digest")
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_password_reset_tokens_expiry")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_password_reset_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_password_reset_tokens_token_hash")),
    )
    op.create_index(
        op.f("ix_password_reset_tokens_expires_at"),
        "password_reset_tokens",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_password_reset_tokens_user_id"), "password_reset_tokens", ["user_id"], unique=False
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "token_hash ~ '^[a-f0-9]{64}$'", name=op.f("ck_refresh_tokens_token_digest")
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_refresh_tokens_expiry")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_refresh_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index(
        op.f("ix_refresh_tokens_expires_at"), "refresh_tokens", ["expires_at"], unique=False
    )
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"], unique=False)
    op.create_table(
        "savings_goals",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("target_amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("icon", sa.String(length=64), nullable=True),
        sa.Column("color", sa.String(length=7), nullable=True),
        sa.Column("status", sa.String(length=12), server_default="ACTIVE", nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'COMPLETED', 'PAUSED', 'CANCELLED')",
            name=op.f("ck_savings_goals_status"),
        ),
        sa.CheckConstraint(
            "target_amount > 0 AND target_amount <> 'NaN'::numeric",
            name=op.f("ck_savings_goals_target_amount_range"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_savings_goals_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_savings_goals")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_savings_goals_user_id_id")),
    )
    op.create_table(
        "system_settings",
        sa.Column("setting_key", sa.String(length=64), nullable=False),
        sa.Column("setting_value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("description", sa.String(length=128), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "description IN ('Maintenance mode', 'Registration enabled')",
            name=op.f("ck_system_settings_public_label"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(setting_value) = 'boolean'", name=op.f("ck_system_settings_boolean_flags")
        ),
        sa.CheckConstraint(
            "setting_key IN ('maintenance_mode', 'registration_enabled')",
            name=op.f("ck_system_settings_setting_key"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_system_settings_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_system_settings")),
        sa.UniqueConstraint("setting_key", name=op.f("uq_system_settings_setting_key")),
    )
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False),
        sa.Column("language", sa.String(length=16), server_default="en-IN", nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="Asia/Kolkata", nullable=False),
        sa.Column("theme", sa.String(length=10), server_default="DARK", nullable=False),
        sa.Column(
            "email_notifications", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("budget_alerts", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("bill_reminders", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("monthly_reports", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("ai_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "theme IN ('DARK', 'LIGHT', 'SYSTEM')", name=op.f("ck_user_settings_theme")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_settings_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_settings")),
        sa.UniqueConstraint("user_id", name=op.f("uq_user_settings_user_id")),
    )
    op.create_table(
        "ai_messages",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=12), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint("role IN ('USER', 'ASSISTANT')", name=op.f("ck_ai_messages_role")),
        sa.ForeignKeyConstraint(
            ["user_id", "conversation_id"],
            ["ai_conversations.user_id", "ai_conversations.id"],
            name=op.f("fk_ai_messages_user_id_conversation_id_ai_conversations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ai_messages_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_messages")),
    )
    op.create_index(
        op.f("ix_ai_messages_user_id_conversation_id_created_at"),
        "ai_messages",
        ["user_id", "conversation_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "budgets",
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("alert_threshold", sa.SmallInteger(), server_default="80", nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name=op.f("ck_budgets_amount_range")
        ),
        sa.CheckConstraint("alert_threshold BETWEEN 1 AND 100", name=op.f("ck_budgets_threshold")),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name=op.f("ck_budgets_month")),
        sa.CheckConstraint("year BETWEEN 1 AND 9999", name=op.f("ck_budgets_year")),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_budgets_category_id_categories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_budgets_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budgets")),
        sa.UniqueConstraint(
            "user_id",
            "year",
            "month",
            "category_id",
            name=op.f("uq_budgets_user_id_year_month_category_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "expense_predictions",
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("predicted_amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("prediction_month", sa.SmallInteger(), nullable=False),
        sa.Column("prediction_year", sa.SmallInteger(), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "predicted_amount >= 0 AND predicted_amount <> 'NaN'::numeric",
            name=op.f("ck_expense_predictions_predicted_amount_range"),
        ),
        sa.CheckConstraint(
            "confidence_score BETWEEN 0 AND 1", name=op.f("ck_expense_predictions_confidence")
        ),
        sa.CheckConstraint(
            "prediction_month BETWEEN 1 AND 12", name=op.f("ck_expense_predictions_month")
        ),
        sa.CheckConstraint(
            "prediction_year BETWEEN 1 AND 9999", name=op.f("ck_expense_predictions_year")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_expense_predictions_category_id_categories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_expense_predictions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_predictions")),
        sa.UniqueConstraint(
            "user_id",
            "prediction_year",
            "prediction_month",
            "category_id",
            name=op.f(
                "uq_expense_predictions_user_id_prediction_year_prediction_month_category_id"
            ),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "goal_contributions",
        sa.Column("goal_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("contribution_date", sa.Date(), nullable=False),
        sa.Column("contribution_type", sa.String(length=12), nullable=False),
        sa.Column("notes", sa.String(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric",
            name=op.f("ck_goal_contributions_amount_range"),
        ),
        sa.CheckConstraint(
            "contribution_type IN ('DEPOSIT', 'WITHDRAWAL')",
            name=op.f("ck_goal_contributions_contribution_type"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["accounts.user_id", "accounts.id"],
            name=op.f("fk_goal_contributions_user_id_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "goal_id"],
            ["savings_goals.user_id", "savings_goals.id"],
            name=op.f("fk_goal_contributions_user_id_goal_id_savings_goals"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_goal_contributions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_goal_contributions")),
    )
    op.create_index(
        op.f("ix_goal_contributions_user_id_goal_id_account_id"),
        "goal_contributions",
        ["user_id", "goal_id", "account_id"],
        unique=False,
    )
    op.create_table(
        "recurring_transactions",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("transaction_type", sa.String(length=10), nullable=False),
        sa.Column("payment_method", sa.String(length=20), server_default="OTHER", nullable=False),
        sa.Column("frequency", sa.String(length=10), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("next_execution_date", sa.Date(), nullable=True),
        sa.Column("last_execution_date", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric",
            name=op.f("ck_recurring_transactions_amount_range"),
        ),
        sa.CheckConstraint(
            "frequency IN ('DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY')",
            name=op.f("ck_recurring_transactions_frequency"),
        ),
        sa.CheckConstraint(
            "payment_method IN ('CASH', 'UPI', 'CREDIT_CARD', 'DEBIT_CARD', "
            "'NET_BANKING', 'WALLET', 'OTHER')",
            name=op.f("ck_recurring_transactions_payment_method"),
        ),
        sa.CheckConstraint(
            "transaction_type IN ('INCOME', 'EXPENSE')",
            name=op.f("ck_recurring_transactions_transaction_type"),
        ),
        sa.CheckConstraint(
            "NOT is_active OR next_execution_date IS NOT NULL",
            name=op.f("ck_recurring_transactions_active_schedule"),
        ),
        sa.CheckConstraint(
            "end_date >= start_date", name=op.f("ck_recurring_transactions_end_date")
        ),
        sa.CheckConstraint(
            "last_execution_date >= start_date", name=op.f("ck_recurring_transactions_last_date")
        ),
        sa.CheckConstraint(
            "next_execution_date >= start_date", name=op.f("ck_recurring_transactions_next_date")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_recurring_transactions_category_id_categories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["accounts.user_id", "accounts.id"],
            name=op.f("fk_recurring_transactions_user_id_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_recurring_transactions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recurring_transactions")),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_recurring_transactions_user_id_id")),
    )
    op.create_index(
        op.f("ix_recurring_transactions_next_execution_date_is_active"),
        "recurring_transactions",
        ["next_execution_date", "is_active"],
        unique=False,
    )
    op.create_table(
        "transfers",
        sa.Column("source_account_id", sa.Uuid(), nullable=False),
        sa.Column("destination_account_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("transfer_date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("reference_number", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name=op.f("ck_transfers_amount_range")
        ),
        sa.CheckConstraint("btrim(idempotency_key) <> ''", name=op.f("ck_transfers_request_key")),
        sa.CheckConstraint(
            "source_account_id <> destination_account_id",
            name=op.f("ck_transfers_different_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "destination_account_id"],
            ["accounts.user_id", "accounts.id"],
            name=op.f("fk_transfers_user_id_destination_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "source_account_id"],
            ["accounts.user_id", "accounts.id"],
            name=op.f("fk_transfers_user_id_source_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_transfers_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transfers")),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name=op.f("uq_transfers_user_id_idempotency_key")
        ),
    )
    op.create_index(
        op.f("ix_transfers_destination_account_id"),
        "transfers",
        ["destination_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transfers_source_account_id"), "transfers", ["source_account_id"], unique=False
    )
    op.create_index(
        op.f("ix_transfers_user_id_transfer_date"),
        "transfers",
        ["user_id", "transfer_date"],
        unique=False,
    )
    op.create_table(
        "transactions",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_type", sa.String(length=10), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=2), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("payment_method", sa.String(length=20), server_default="OTHER", nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("merchant_name", sa.String(length=200), nullable=True),
        sa.Column("reference_number", sa.String(length=128), nullable=True),
        sa.Column("recurring_transaction_id", sa.Uuid(), nullable=True),
        sa.Column("recurring_occurrence_date", sa.Date(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric", name=op.f("ck_transactions_amount_range")
        ),
        sa.CheckConstraint(
            "btrim(idempotency_key) <> ''", name=op.f("ck_transactions_request_key")
        ),
        sa.CheckConstraint(
            "payment_method IN ('CASH', 'UPI', 'CREDIT_CARD', 'DEBIT_CARD', "
            "'NET_BANKING', 'WALLET', 'OTHER')",
            name=op.f("ck_transactions_payment_method"),
        ),
        sa.CheckConstraint(
            "transaction_type IN ('INCOME', 'EXPENSE')",
            name=op.f("ck_transactions_transaction_type"),
        ),
        sa.CheckConstraint(
            "(recurring_transaction_id IS NULL) = (recurring_occurrence_date IS NULL)",
            name=op.f("ck_transactions_occurrence_pair"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_transactions_category_id_categories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "account_id"],
            ["accounts.user_id", "accounts.id"],
            name=op.f("fk_transactions_user_id_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "recurring_transaction_id"],
            ["recurring_transactions.user_id", "recurring_transactions.id"],
            name=op.f("fk_transactions_user_id_recurring_transaction_id_recurring_transactions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_transactions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transactions")),
        sa.UniqueConstraint(
            "recurring_transaction_id",
            "recurring_occurrence_date",
            name=op.f("uq_transactions_recurring_transaction_id_recurring_occurrence_date"),
        ),
        sa.UniqueConstraint("user_id", "id", name=op.f("uq_transactions_user_id_id")),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name=op.f("uq_transactions_user_id_idempotency_key")
        ),
    )
    op.create_index(
        op.f("ix_transactions_account_id_transaction_date"),
        "transactions",
        ["account_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transactions_user_id_category_id_transaction_date"),
        "transactions",
        ["user_id", "category_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transactions_user_id_transaction_date"),
        "transactions",
        ["user_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transactions_user_id_transaction_type_transaction_date"),
        "transactions",
        ["user_id", "transaction_type", "transaction_date"],
        unique=False,
    )
    op.create_table(
        "receipts",
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("merchant_name", sa.String(length=200), nullable=True),
        sa.Column("extracted_amount", sa.Numeric(precision=19, scale=2), nullable=True),
        sa.Column("extracted_date", sa.Date(), nullable=True),
        sa.Column(
            "extracted_data",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "processing_status", sa.String(length=16), server_default="PENDING", nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "extracted_amount >= 0 AND extracted_amount <> 'NaN'::numeric",
            name=op.f("ck_receipts_extracted_amount_range"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')",
            name=op.f("ck_receipts_processing_status"),
        ),
        sa.CheckConstraint(
            "storage_key ~ '^[a-zA-Z0-9_-][a-zA-Z0-9_./-]*$' AND position('..' in storage_key) = 0",
            name=op.f("ck_receipts_private_key"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "transaction_id"],
            ["transactions.user_id", "transactions.id"],
            name=op.f("fk_receipts_user_id_transaction_id_transactions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_receipts_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipts")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_receipts_storage_key")),
    )
    op.create_index(
        op.f("ix_receipts_user_id_transaction_id"),
        "receipts",
        ["user_id", "transaction_id"],
        unique=False,
    )
    _install_guards()


def _install_guards() -> None:
    # Scope/type and currency are immutable so later parent edits cannot invalidate a link.
    op.execute("""
        CREATE FUNCTION ft_immutable_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'immutable owner or classification' USING ERRCODE = '23514';
        END $$""")
    for table in (
        "accounts",
        "categories",
        "transactions",
        "transfers",
        "recurring_transactions",
        "savings_goals",
        "goal_contributions",
        "budgets",
        "expense_predictions",
        "ai_conversations",
        "ai_messages",
        "receipts",
        "bill_reminders",
        "notifications",
        "user_settings",
        "refresh_tokens",
        "email_verification_tokens",
        "password_reset_tokens",
    ):
        condition = "OLD.user_id IS DISTINCT FROM NEW.user_id"
        if table == "categories":
            condition += " OR OLD.category_type <> NEW.category_type"
        elif table == "accounts":
            condition += " OR OLD.currency <> NEW.currency"
        elif table == "goal_contributions":
            condition += " OR OLD.goal_id <> NEW.goal_id OR OLD.account_id <> NEW.account_id"
        op.execute(f"""
            CREATE TRIGGER immutable_scope BEFORE UPDATE ON {table}
            FOR EACH ROW WHEN ({condition}) EXECUTE FUNCTION ft_immutable_scope()
        """)

    op.execute("""
        CREATE FUNCTION ft_validate_category() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE expected_type text := 'EXPENSE';
        BEGIN
            IF NEW.category_id IS NULL THEN RETURN NEW; END IF;
            IF TG_TABLE_NAME IN ('transactions', 'recurring_transactions') THEN
                expected_type := NEW.transaction_type;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM categories WHERE id = NEW.category_id
                AND (is_default OR user_id = NEW.user_id) AND category_type = expected_type
            ) THEN
                RAISE EXCEPTION 'invalid category scope or type' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$""")
    for table in ("transactions", "recurring_transactions", "budgets", "expense_predictions"):
        op.execute(f"""
            CREATE TRIGGER category_scope BEFORE INSERT OR UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION ft_validate_category()
        """)

    op.execute("""
        CREATE FUNCTION ft_transfer_currency() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (SELECT currency FROM accounts
                WHERE id = NEW.source_account_id AND user_id = NEW.user_id)
               <> (SELECT currency FROM accounts
                WHERE id = NEW.destination_account_id AND user_id = NEW.user_id) THEN
                RAISE EXCEPTION 'currency mismatch' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""
        CREATE TRIGGER transfer_currency BEFORE INSERT OR UPDATE ON transfers
        FOR EACH ROW EXECUTE FUNCTION ft_transfer_currency()
    """)

    # Updating the goal serializes direct SQL writers as well as service calls. Re-read
    # the allocations after the lock, including changes by this statement.
    op.execute("""
        CREATE FUNCTION ft_check_allocation() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            owner uuid := COALESCE(NEW.user_id, OLD.user_id);
            goal uuid := COALESCE(NEW.goal_id, OLD.goal_id);
            account uuid := COALESCE(NEW.account_id, OLD.account_id);
        BEGIN
            UPDATE savings_goals SET updated_at = statement_timestamp()
                WHERE user_id = owner AND id = goal;
            IF (SELECT currency FROM accounts WHERE user_id = owner AND id = account) <> 'INR'
            OR (SELECT sum(CASE WHEN contribution_type = 'DEPOSIT' THEN amount ELSE -amount END)
                FROM goal_contributions
                WHERE user_id = owner AND goal_id = goal AND account_id = account) < 0 THEN
                RAISE EXCEPTION 'invalid INR goal allocation' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$""")
    op.execute("""
        CREATE TRIGGER goal_allocation AFTER INSERT OR UPDATE OR DELETE ON goal_contributions
        FOR EACH ROW EXECUTE FUNCTION ft_check_allocation()
    """)

    op.execute("""
        CREATE FUNCTION ft_check_admin() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE editor uuid;
        BEGIN
            IF TG_TABLE_NAME = 'announcements' THEN editor := NEW.admin_id;
            ELSE editor := NEW.updated_by;
            END IF;
            IF editor IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM users WHERE id = editor AND role = 'ADMIN' AND is_active FOR SHARE
            ) THEN
                RAISE EXCEPTION 'active admin required' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$""")
    for table in ("announcements", "system_settings"):
        op.execute(f"""
            CREATE TRIGGER admin_actor BEFORE INSERT OR UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION ft_check_admin()
        """)

    op.execute("""
        CREATE FUNCTION ft_touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.updated_at := statement_timestamp();
            RETURN NEW;
        END $$""")
    for table in (
        "users",
        "user_settings",
        "accounts",
        "categories",
        "transactions",
        "transfers",
        "budgets",
        "savings_goals",
        "goal_contributions",
        "recurring_transactions",
        "bill_reminders",
        "receipts",
        "ai_conversations",
        "announcements",
        "system_settings",
    ):
        op.execute(f"""
            CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION ft_touch_updated_at()
        """)


def downgrade() -> None:
    """Downgrade schema."""
    if not context.is_offline_mode() and not op.get_bind().scalar(
        sa.text("""
        SELECT current_database() ~ '^fintrack_test_[0-9a-f]{32}$'
           AND (inet_server_addr() IS NULL OR inet_server_addr() IN ('127.0.0.1', '::1'))
    """)
    ):
        raise CommandError("Initial rollback is restricted to disposable local test databases.")
    op.drop_index(op.f("ix_receipts_user_id_transaction_id"), table_name="receipts")
    op.drop_table("receipts")
    op.drop_index(
        op.f("ix_transactions_user_id_transaction_type_transaction_date"), table_name="transactions"
    )
    op.drop_index(op.f("ix_transactions_user_id_transaction_date"), table_name="transactions")
    op.drop_index(
        op.f("ix_transactions_user_id_category_id_transaction_date"), table_name="transactions"
    )
    op.drop_index(op.f("ix_transactions_account_id_transaction_date"), table_name="transactions")
    op.drop_table("transactions")
    op.drop_index(op.f("ix_transfers_user_id_transfer_date"), table_name="transfers")
    op.drop_index(op.f("ix_transfers_source_account_id"), table_name="transfers")
    op.drop_index(op.f("ix_transfers_destination_account_id"), table_name="transfers")
    op.drop_table("transfers")
    op.drop_index(
        op.f("ix_recurring_transactions_next_execution_date_is_active"),
        table_name="recurring_transactions",
    )
    op.drop_table("recurring_transactions")
    op.drop_index(
        op.f("ix_goal_contributions_user_id_goal_id_account_id"), table_name="goal_contributions"
    )
    op.drop_table("goal_contributions")
    op.drop_table("expense_predictions")
    op.drop_table("budgets")
    op.drop_index(
        op.f("ix_ai_messages_user_id_conversation_id_created_at"), table_name="ai_messages"
    )
    op.drop_table("ai_messages")
    op.drop_table("user_settings")
    op.drop_table("system_settings")
    op.drop_table("savings_goals")
    op.drop_index(op.f("ix_refresh_tokens_user_id"), table_name="refresh_tokens")
    op.drop_index(op.f("ix_refresh_tokens_expires_at"), table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_index(op.f("ix_password_reset_tokens_user_id"), table_name="password_reset_tokens")
    op.drop_index(op.f("ix_password_reset_tokens_expires_at"), table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")
    op.drop_index(op.f("ix_notifications_user_id_is_read_created_at"), table_name="notifications")
    op.drop_table("notifications")
    op.drop_index(
        op.f("ix_email_verification_tokens_user_id"), table_name="email_verification_tokens"
    )
    op.drop_index(
        op.f("ix_email_verification_tokens_expires_at"), table_name="email_verification_tokens"
    )
    op.drop_table("email_verification_tokens")
    op.drop_index("uq_categories_scope_name", table_name="categories")
    op.drop_table("categories")
    op.drop_index(op.f("ix_bill_reminders_user_id_due_date"), table_name="bill_reminders")
    op.drop_index(op.f("ix_bill_reminders_due_date_is_paid"), table_name="bill_reminders")
    op.drop_table("bill_reminders")
    op.drop_index(op.f("ix_audit_logs_actor_user_id_created_at"), table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index(op.f("ix_announcements_admin_id"), table_name="announcements")
    op.drop_table("announcements")
    op.drop_table("ai_conversations")
    op.drop_table("accounts")
    op.drop_table("users")
    for function in (
        "immutable_scope",
        "validate_category",
        "transfer_currency",
        "check_allocation",
        "check_admin",
        "touch_updated_at",
    ):
        op.execute(f"DROP FUNCTION ft_{function}()")
