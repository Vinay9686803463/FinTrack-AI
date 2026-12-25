"""Read-only preflight. Print no address, DSN, identifiers, table data or driver errors."""

from argparse import ArgumentParser

from sqlalchemy import URL, text

from app.core.config import Settings
from app.db.session import build_engine, migration_url, runtime_url


def inspect_database(url: URL, expected_name: str, settings: Settings) -> tuple[str, int, str]:
    engine = build_engine(url, settings, direct=True)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            if conn.scalar(text("SELECT current_database()")) != expected_name:
                raise ValueError("Unexpected database")
            version = conn.scalar(text("SHOW server_version_num"))
            count = conn.scalar(
                text("""
                SELECT count(*) FROM pg_catalog.pg_tables
                WHERE schemaname NOT IN ('pg_catalog','information_schema')
                  AND schemaname NOT LIKE 'pg_toast%'
            """)
            )
            revision = "absent"
            if conn.scalar(text("SELECT to_regclass('public.alembic_version')")):
                heads = conn.scalars(text("SELECT version_num FROM public.alembic_version")).all()
                known = {
                    "0001_fintrack",
                    "0002_auth_sessions",
                    "0003_finance_management",
                    "0004_advanced_transactions",
                    "0005_ledger_workflows",
                    "0006_budget_goals",
                    "0007_goal_contrib_key",
                    "0008_planning_integrity",
                    "0009_ai_infrastructure",
                    "0010_ai_merchant_preferences",
                    "0011_receipt_hash_and_extraction",
                }
                revision = (
                    heads[0] if len(heads) == 1 and heads[0] in known else "other or unversioned"
                )
            return version, count, revision
    finally:
        engine.dispose()


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("--expected-database", required=True)
    args = parser.parse_args()
    settings = Settings()
    try:
        runtime = runtime_url(settings)
        direct = migration_url(settings)
        for label, url in (("runtime", runtime), ("direct", direct)):
            version, count, revision = inspect_database(url, args.expected_database, settings)
            print(
                f"{label}: name matches; PostgreSQL {version}; tables {count}; revision {revision}"
            )
    except Exception:
        raise SystemExit(
            "Preflight failed. Verify the target name and connection settings."
        ) from None


if __name__ == "__main__":
    main()
