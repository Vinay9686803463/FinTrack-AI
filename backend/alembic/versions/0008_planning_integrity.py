"""Audit planning writes and validate allocations in the goal's own currency."""

import sqlalchemy as sa
from alembic import context, op
from alembic.util import CommandError

revision = "0008_planning_integrity"
down_revision = "0007_goal_contrib_key"

OLD_TYPES = (
    "'USER','CATEGORY','ANNOUNCEMENT','SYSTEM_SETTING','SESSION',"
    "'ACCOUNT','TRANSACTION','TRANSFER','RECEIPT'"
)
PLAN_TYPES = (
    "'BUDGET','BUDGET_ALLOCATION','BUDGET_ALERT','BUDGET_PERIOD','GOAL','GOAL_CONTRIBUTION'"
)


def _audit(types):
    op.drop_constraint("entity_type", "audit_logs", type_="check")
    op.create_check_constraint("entity_type", "audit_logs", f"entity_type IN ({types})")


def _allocation(currency):
    # Keep 0001's serialization and nonnegative per-account invariant, including DELETE.
    op.execute(f"""
        CREATE OR REPLACE FUNCTION ft_check_allocation() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            owner uuid := COALESCE(NEW.user_id, OLD.user_id);
            goal uuid := COALESCE(NEW.goal_id, OLD.goal_id);
            account uuid := COALESCE(NEW.account_id, OLD.account_id);
            goal_currency text;
        BEGIN
            UPDATE savings_goals SET updated_at = statement_timestamp()
                WHERE user_id = owner AND id = goal RETURNING currency INTO goal_currency;
            IF (SELECT currency FROM accounts WHERE user_id = owner AND id = account) <> {currency}
            OR (SELECT sum(CASE WHEN contribution_type = 'DEPOSIT' THEN amount ELSE -amount END)
                FROM goal_contributions
                WHERE user_id = owner AND goal_id = goal AND account_id = account) < 0 THEN
                RAISE EXCEPTION 'invalid goal allocation' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$""")


def upgrade():
    _audit(f"{OLD_TYPES},{PLAN_TYPES}")
    op.add_column("budgets", sa.Column("rollover_cap", sa.Numeric(19, 2)))
    op.create_check_constraint(
        "cap", "budgets", "rollover_cap > 0 AND rollover_cap <> 'NaN'::numeric"
    )
    op.create_index(
        "ix_goal_entries_history",
        "goal_contributions",
        ["user_id", "goal_id", "contribution_date", "created_at", "id"],
    )
    op.create_index(
        "ix_budget_history", "budget_period_records", ["user_id", "budget_id", "start_date"]
    )
    op.execute("""
        CREATE TRIGGER category_scope BEFORE INSERT OR UPDATE ON budget_allocations
        FOR EACH ROW EXECUTE FUNCTION ft_validate_category()
    """)
    op.execute("""
        CREATE TRIGGER immutable_goal_currency BEFORE UPDATE ON savings_goals
        FOR EACH ROW WHEN (OLD.currency <> NEW.currency) EXECUTE FUNCTION ft_immutable_scope()
    """)
    _allocation("goal_currency")
    # Migrated monthly budgets may predate the API. Never replace a closed snapshot.
    op.execute("""
        INSERT INTO budget_period_records
        (user_id, budget_id, start_date, end_date, allocated_amount, rollover_in,
         effective_amount, currency)
        SELECT user_id, id, start_date, end_date, amount, rollover_amount,
               amount + rollover_amount, currency FROM budgets
        ON CONFLICT (budget_id, start_date, end_date) DO NOTHING
    """)
    op.execute("""
        INSERT INTO budget_thresholds (user_id, budget_id, percentage)
        SELECT user_id, id, alert_threshold FROM budgets b WHERE NOT EXISTS
        (SELECT 1 FROM budget_thresholds t WHERE t.budget_id=b.id AND t.user_id=b.user_id)
    """)


def downgrade():
    if context.is_offline_mode() or not op.get_bind().scalar(
        sa.text("""
        SELECT current_database() ~ '^fintrack_test_[0-9a-f]{32}$'
        AND (inet_server_addr() IS NULL OR inet_server_addr() IN ('127.0.0.1', '::1'))
    """)
    ):
        raise CommandError("Rollback requires a disposable local test database.")
    _allocation("'INR'")
    op.execute("DROP TRIGGER immutable_goal_currency ON savings_goals")
    op.execute("DROP TRIGGER category_scope ON budget_allocations")
    op.drop_index("ix_budget_history", table_name="budget_period_records")
    op.drop_index("ix_goal_entries_history", table_name="goal_contributions")
    op.drop_constraint("cap", "budgets", type_="check")
    op.drop_column("budgets", "rollover_cap")
    _audit(OLD_TYPES)
