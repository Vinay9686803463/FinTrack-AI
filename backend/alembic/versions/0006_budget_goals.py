"""Budget and savings goal management.

Revision ID: 0006_budget_goals
Revises: 0005_ledger_workflows
Create Date: 2026-12-21 21:50:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_budget_goals"
down_revision = "0005_ledger_workflows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- budgets (extend existing table) ---
    op.add_column(
        "budgets",
        sa.Column("name", sa.String(length=120), server_default="Budget", nullable=False),
    )
    op.add_column(
        "budgets",
        sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False),
    )
    op.add_column(
        "budgets",
        sa.Column(
            "period_type", sa.String(length=12), server_default="MONTHLY", nullable=False
        ),
    )
    op.add_column("budgets", sa.Column("start_date", sa.Date(), nullable=True))
    op.add_column("budgets", sa.Column("end_date", sa.Date(), nullable=True))
    op.add_column(
        "budgets",
        sa.Column(
            "rollover_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "budgets",
        sa.Column(
            "rollover_amount", sa.Numeric(19, 2), server_default="0", nullable=False
        ),
    )
    op.add_column(
        "budgets",
        sa.Column(
            "is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column("budgets", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))

    op.alter_column("budgets", "month", existing_type=sa.SmallInteger(), nullable=True)
    op.alter_column("budgets", "year", existing_type=sa.SmallInteger(), nullable=True)

    op.execute(
        """
        UPDATE budgets
        SET start_date = make_date(year, month, 1),
            end_date = (make_date(year, month, 1) + interval '1 month - 1 day')::date,
            period_type = 'MONTHLY',
            currency = 'INR',
            name = COALESCE(name, 'Budget')
        WHERE start_date IS NULL AND year IS NOT NULL AND month IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE budgets
        SET start_date = CURRENT_DATE,
            end_date = CURRENT_DATE,
            period_type = COALESCE(period_type, 'MONTHLY'),
            currency = COALESCE(currency, 'INR'),
            name = COALESCE(name, 'Budget')
        WHERE start_date IS NULL OR end_date IS NULL
        """
    )

    op.alter_column("budgets", "start_date", existing_type=sa.Date(), nullable=False)
    op.alter_column("budgets", "end_date", existing_type=sa.Date(), nullable=False)

    op.create_check_constraint(
        "budget_period_type",
        "budgets",
        "period_type IN ('WEEKLY','MONTHLY','QUARTERLY','ANNUAL','CUSTOM')",
    )
    op.create_check_constraint(
        "budget_currency",
        "budgets",
        "currency = upper(currency) AND length(currency) = 3",
    )
    op.create_check_constraint("budget_period_dates", "budgets", "end_date >= start_date")
    op.create_check_constraint(
        "budget_rollover_amount",
        "budgets",
        "rollover_amount >= 0 AND rollover_amount <> 'NaN'::numeric",
    )

    op.drop_constraint("uq_budgets_user_id_year_month_category_id", "budgets", type_="unique")
    op.create_index(
        "uq_budgets_owner_scope_window_active",
        "budgets",
        ["user_id", "currency", "start_date", "end_date", "category_id"],
        unique=True,
        postgresql_where=sa.text("is_archived = false"),
        postgresql_nulls_not_distinct=True,
    )
    op.create_unique_constraint("uq_budgets_user_id_id", "budgets", ["user_id", "id"])
    op.create_index(
        "ix_budgets_user_id_archived_start",
        "budgets",
        ["user_id", "is_archived", "start_date"],
    )

    # --- budget allocations ---
    op.create_table(
        "budget_allocations",
        sa.Column("budget_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(19, 2), nullable=False),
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
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.CheckConstraint(
            "amount > 0 AND amount <> 'NaN'::numeric",
            name=op.f("ck_budget_allocations_amount_range"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "budget_id"],
            ["budgets.user_id", "budgets.id"],
            name=op.f("fk_budget_allocations_user_id_budget_id_budgets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_budget_allocations_category_id_categories"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_budget_allocations_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget_allocations")),
        sa.UniqueConstraint("budget_id", "category_id", name="uq_budget_allocation_budget_category"),
    )
    op.create_index(
        "ix_budget_allocations_user_budget", "budget_allocations", ["user_id", "budget_id"]
    )

    # --- budget period records ---
    op.create_table(
        "budget_period_records",
        sa.Column("budget_id", sa.Uuid(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("allocated_amount", sa.Numeric(19, 2), nullable=False),
        sa.Column("rollover_in", sa.Numeric(19, 2), server_default="0", nullable=False),
        sa.Column("effective_amount", sa.Numeric(19, 2), nullable=False),
        sa.Column("spent_amount", sa.Numeric(19, 2), server_default="0", nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False),
        sa.Column(
            "is_closed", sa.Boolean(), server_default=sa.text("false"), nullable=False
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
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.CheckConstraint(
            "allocated_amount > 0 AND allocated_amount <> 'NaN'::numeric",
            name=op.f("ck_budget_period_records_allocated_amount_range"),
        ),
        sa.CheckConstraint(
            "rollover_in >= 0 AND rollover_in <> 'NaN'::numeric",
            name="budget_period_rollover",
        ),
        sa.CheckConstraint(
            "effective_amount >= 0 AND effective_amount <> 'NaN'::numeric",
            name="budget_period_effective",
        ),
        sa.CheckConstraint(
            "spent_amount >= 0 AND spent_amount <> 'NaN'::numeric",
            name="budget_period_spent",
        ),
        sa.CheckConstraint("end_date >= start_date", name="budget_period_record_dates"),
        sa.ForeignKeyConstraint(
            ["user_id", "budget_id"],
            ["budgets.user_id", "budgets.id"],
            name=op.f("fk_budget_period_records_user_id_budget_id_budgets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_budget_period_records_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget_period_records")),
        sa.UniqueConstraint("budget_id", "start_date", "end_date", name="uq_budget_period_window"),
    )

    # --- budget thresholds ---
    op.create_table(
        "budget_thresholds",
        sa.Column("budget_id", sa.Uuid(), nullable=False),
        sa.Column("percentage", sa.SmallInteger(), nullable=False),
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
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.CheckConstraint("percentage BETWEEN 1 AND 1000", name="budget_threshold_percentage"),
        sa.ForeignKeyConstraint(
            ["user_id", "budget_id"],
            ["budgets.user_id", "budgets.id"],
            name=op.f("fk_budget_thresholds_user_id_budget_id_budgets"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_budget_thresholds_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget_thresholds")),
        sa.UniqueConstraint(
            "budget_id", "percentage", name="uq_budget_threshold_budget_percentage"
        ),
    )
    op.create_index("ix_budget_thresholds_user_budget", "budget_thresholds", ["user_id", "budget_id"])

    # --- savings goals (extend) ---
    op.add_column(
        "savings_goals",
        sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False),
    )
    op.add_column("savings_goals", sa.Column("linked_account_id", sa.Uuid(), nullable=True))
    op.add_column(
        "savings_goals",
        sa.Column(
            "is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column("savings_goals", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("savings_goals", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_savings_goals_user_id_linked_account_id_accounts",
        "savings_goals",
        "accounts",
        ["user_id", "linked_account_id"],
        ["user_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_savings_goals_user_id_archived_status",
        "savings_goals",
        ["user_id", "is_archived", "status"],
    )

    # --- notification preferences ---
    op.add_column(
        "notification_preferences",
        sa.Column(
            "budget_alerts_enabled",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("notification_preferences", "budget_alerts_enabled")

    op.drop_index("ix_savings_goals_user_id_archived_status", table_name="savings_goals")
    op.drop_constraint(
        "fk_savings_goals_user_id_linked_account_id_accounts",
        "savings_goals",
        type_="foreignkey",
    )
    op.drop_column("savings_goals", "completed_at")
    op.drop_column("savings_goals", "archived_at")
    op.drop_column("savings_goals", "is_archived")
    op.drop_column("savings_goals", "linked_account_id")
    op.drop_column("savings_goals", "currency")

    op.drop_index("ix_budget_thresholds_user_budget", table_name="budget_thresholds")
    op.drop_table("budget_thresholds")

    op.drop_table("budget_period_records")

    op.drop_index("ix_budget_allocations_user_budget", table_name="budget_allocations")
    op.drop_table("budget_allocations")

    op.drop_index("ix_budgets_user_id_archived_start", table_name="budgets")
    op.drop_constraint("uq_budgets_user_id_id", "budgets", type_="unique")
    op.drop_index("uq_budgets_owner_scope_window_active", table_name="budgets")
    op.create_unique_constraint(
        "uq_budgets_user_id_year_month_category_id",
        "budgets",
        ["user_id", "year", "month", "category_id"],
        postgresql_nulls_not_distinct=True,
    )
    op.drop_constraint("budget_rollover_amount", "budgets", type_="check")
    op.drop_constraint("budget_period_dates", "budgets", type_="check")
    op.drop_constraint("budget_currency", "budgets", type_="check")
    op.drop_constraint("budget_period_type", "budgets", type_="check")
    op.alter_column("budgets", "year", existing_type=sa.SmallInteger(), nullable=False)
    op.alter_column("budgets", "month", existing_type=sa.SmallInteger(), nullable=False)
    op.drop_column("budgets", "archived_at")
    op.drop_column("budgets", "is_archived")
    op.drop_column("budgets", "rollover_amount")
    op.drop_column("budgets", "rollover_enabled")
    op.drop_column("budgets", "end_date")
    op.drop_column("budgets", "start_date")
    op.drop_column("budgets", "period_type")
    op.drop_column("budgets", "currency")
    op.drop_column("budgets", "name")
