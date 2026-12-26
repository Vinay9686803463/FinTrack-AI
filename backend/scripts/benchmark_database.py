"""Reproducible PostgreSQL workload benchmark on a disposable private cluster.

Run from ``backend/`` with ``.venv/bin/python scripts/benchmark_database.py``.
The script creates a socket-only PostgreSQL cluster under the system temporary
directory, migrates a generated database, benchmarks read-only application
queries, prints plans and latency/query-count summaries, then removes the
temporary cluster when the process exits.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from alembic import command
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import (
    Account,
    Budget,
    Category,
    GoalContribution,
    Notification,
    Receipt,
    RecurringTransaction,
    SavingsGoal,
    Transaction,
    TransactionTag,
    TransactionTagLink,
    Transfer,
    User,
)
from app.repositories import analytics_repository
from app.services import (
    ai_assistant_service,
    anomaly_detection,
    budget_service,
    finance_service,
    financial_calculations,
    forecasting_service,
    savings_recommendations,
)
from tests.conftest import alembic_config
from tests.postgres import fresh_database, private_cluster

SEED = 20261226
OWNER_ROWS = 12_000
OTHER_ROWS = 1_200
TODAY = date(2026, 12, 26)
BASE_DAY = date(2017, 1, 1)
RUNS = 25
WARMUPS = 4


def ident(n: int) -> UUID:
    return UUID(int=n)


def percentile95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, (len(ordered) * 95 + 99) // 100 - 1)]


def populate(engine) -> dict[str, object]:
    rng = random.Random(SEED)
    owner_ids = [ident(1), ident(2)]
    account_ids: list[list[UUID]] = []
    category_ids: list[list[UUID]] = []
    transaction_ids: list[UUID] = []
    budget_ids: list[UUID] = []
    goal_ids: list[UUID] = []

    with engine.begin() as conn:
        conn.execute(
            User.__table__.insert(),
            [
                {
                    "id": owner_ids[0],
                    "full_name": "Benchmark Owner One",
                    "email": "bench-one@example.test",
                    "password_hash": "$argon2id$benchmark-placeholder",
                },
                {
                    "id": owner_ids[1],
                    "full_name": "Benchmark Owner Two",
                    "email": "bench-two@example.test",
                    "password_hash": "$argon2id$benchmark-placeholder",
                },
            ],
        )

        for owner_number, owner_id in enumerate(owner_ids):
            accounts = [ident(100 + owner_number * 10 + i) for i in range(4)]
            categories = [ident(200 + owner_number * 20 + i) for i in range(8)]
            account_ids.append(accounts)
            category_ids.append(categories)
            conn.execute(
                Account.__table__.insert(),
                [
                    {
                        "id": account_id,
                        "user_id": owner_id,
                        "name": f"Account {owner_number}-{i}",
                        "account_type": "BANK" if i < 2 else "CASH",
                        "currency": "INR" if i % 2 == 0 else "USD",
                        "opening_balance": Decimal("10000.00"),
                    }
                    for i, account_id in enumerate(accounts)
                ],
            )
            conn.execute(
                Category.__table__.insert(),
                [
                    {
                        "id": category_id,
                        "user_id": owner_id,
                        "name": f"Category {owner_number}-{i}",
                        "category_type": "INCOME" if i < 4 else "EXPENSE",
                        "is_default": False,
                        "is_active": True,
                    }
                    for i, category_id in enumerate(categories)
                ],
            )

        for owner_number, (owner_id, count) in enumerate(
            zip(owner_ids, (OWNER_ROWS, OTHER_ROWS), strict=True)
        ):
            rows = []
            for i in range(count):
                flow = "INCOME" if i % 5 == 0 else "EXPENSE"
                account_index = rng.randrange(4)
                category_index = rng.randrange(4) + (0 if flow == "INCOME" else 4)
                tx_id = ident(10_000 + owner_number * 100_000 + i)
                transaction_ids.append(tx_id)
                rows.append(
                    {
                        "id": tx_id,
                        "user_id": owner_id,
                        "account_id": account_ids[owner_number][account_index],
                        "category_id": category_ids[owner_number][category_index],
                        "transaction_type": flow,
                        "source": ("IMPORT", "MANUAL", "RECURRING")[i % 3],
                        "title": f"Synthetic {'salary' if flow == 'INCOME' else 'market'} {i % 71}",
                        "amount": Decimal(rng.randint(125, 125_000)) / 100,
                        "transaction_date": BASE_DAY + timedelta(days=rng.randrange(3650)),
                        "payment_method": "DEBIT_CARD",
                        "description": f"Seeded benchmark entry {i}",
                        "merchant_name": f"Merchant {i % 97}",
                        "reference_number": f"REF-{i % 997}",
                        "idempotency_key": f"bench-{owner_number}-{i}",
                    }
                )
                if len(rows) == 1000 or i == count - 1:
                    conn.execute(Transaction.__table__.insert(), rows)
                    rows.clear()

            for i in range(160):
                conn.execute(
                    Transfer.__table__.insert(),
                    {
                        "id": ident(500_000 + owner_number * 1000 + i),
                        "user_id": owner_id,
                        "source_account_id": account_ids[owner_number][i % 2],
                        "destination_account_id": account_ids[owner_number][(i % 2) + 2],
                        "amount": Decimal("5.25"),
                        "transfer_date": BASE_DAY + timedelta(days=i * 20),
                        "description": "Synthetic internal transfer",
                        "idempotency_key": f"bench-transfer-{owner_number}-{i}",
                    },
                )

            budget_id = ident(600 + owner_number)
            goal_id = ident(700 + owner_number)
            budget_ids.append(budget_id)
            goal_ids.append(goal_id)
            conn.execute(
                Budget.__table__.insert(),
                {
                    "id": budget_id,
                    "user_id": owner_id,
                    "name": "Synthetic monthly budget",
                    "category_id": category_ids[owner_number][4],
                    "amount": Decimal("2000.00"),
                    "currency": "INR",
                    "period_type": "MONTHLY",
                    "start_date": date(2026, 12, 1),
                    "end_date": date(2026, 12, 31),
                    "rollover_cap": Decimal("5000.00"),
                    "month": 12,
                    "year": 2026,
                },
            )
            conn.execute(
                SavingsGoal.__table__.insert(),
                {
                    "id": goal_id,
                    "user_id": owner_id,
                    "title": "Synthetic emergency fund",
                    "target_amount": Decimal("10000.00"),
                    "currency": "INR",
                    "target_date": date(2027, 12, 31),
                    "linked_account_id": account_ids[owner_number][0],
                },
            )
            conn.execute(
                RecurringTransaction.__table__.insert(),
                {
                    "id": ident(750 + owner_number),
                    "user_id": owner_id,
                    "account_id": account_ids[owner_number][0],
                    "category_id": category_ids[owner_number][4],
                    "title": "Synthetic monthly payment",
                    "amount": Decimal("25.00"),
                    "transaction_type": "EXPENSE",
                    "frequency": "MONTHLY",
                    "currency": "INR",
                    "mode": "MANUAL",
                    "status": "ACTIVE",
                    "start_date": date(2026, 1, 1),
                    "next_execution_date": date(2027, 1, 1),
                },
            )
            conn.execute(
                GoalContribution.__table__.insert(),
                {
                    "id": ident(800 + owner_number),
                    "user_id": owner_id,
                    "goal_id": goal_id,
                    "account_id": account_ids[owner_number][0],
                    "amount": Decimal("250.00"),
                    "contribution_date": TODAY - timedelta(days=8),
                    "contribution_type": "DEPOSIT",
                    "idempotency_key": f"bench-goal-{owner_number}",
                },
            )
            conn.execute(
                Receipt.__table__.insert(),
                {
                    "id": ident(900 + owner_number),
                    "user_id": owner_id,
                    "transaction_id": transaction_ids[0 if owner_number == 0 else OWNER_ROWS],
                    "storage_key": f"bench-{owner_number}/receipt.pdf",
                    "original_filename": "receipt.pdf",
                    "content_type": "application/pdf",
                    "size_bytes": 128,
                    "file_hash": f"{owner_number:064x}",
                },
            )

            tag_id = ident(1000 + owner_number)
            conn.execute(
                TransactionTag.__table__.insert(),
                {"id": tag_id, "user_id": owner_id, "name": "synthetic", "is_archived": False},
            )
            conn.execute(
                TransactionTagLink.__table__.insert(),
                {
                    "user_id": owner_id,
                    "transaction_id": transaction_ids[owner_number * OWNER_ROWS],
                    "tag_id": tag_id,
                },
            )
            conn.execute(
                Notification.__table__.insert(),
                [
                    {
                        "id": ident(2000 + owner_number * 100 + i),
                        "user_id": owner_id,
                        "title": f"Synthetic notice {i}",
                        "message": "Benchmark notification",
                        "notification_type": "SYSTEM",
                        "is_read": i % 3 == 0,
                        "read_at": datetime(2026, 12, 26, tzinfo=UTC) if i % 3 == 0 else None,
                    }
                    for i in range(100)
                ],
            )

    return {
        "owners": [str(value) for value in owner_ids],
        "owner_transactions": [OWNER_ROWS, OTHER_ROWS],
        "transactions_total": OWNER_ROWS + OTHER_ROWS,
        "account_ids": account_ids,
        "category_ids": category_ids,
        "budget_ids": budget_ids,
        "goal_ids": goal_ids,
        "receipt_hashes": [f"{i:064x}" for i in range(2)],
        "seed": SEED,
    }


def benchmark(engine, data: dict[str, object]) -> tuple[dict[str, object], dict[str, str]]:
    owner = UUID(data["owners"][0])
    account = data["account_ids"][0][0]
    goal_id = data["goal_ids"][0]
    budget_id = data["budget_ids"][0]
    captured: dict[str, list[tuple[str, tuple[object, ...] | dict[str, object] | None]]] = {}
    active_workload = ""

    def track(_conn, _cursor, statement, parameters, _context, _many):
        if active_workload and statement.lstrip().upper().startswith(("SELECT", "WITH")):
            captured.setdefault(active_workload, []).append((statement, parameters))

    event.listen(engine, "before_cursor_execute", track)

    workloads = {
        "dashboard_financial_summary": lambda db: list(
            financial_calculations.accounts_with_balances(db, owner).all()
        ),
        "monthly_income_expense": lambda db: (
            financial_calculations.monthly_income(db, owner, 2026, 12),
            financial_calculations.monthly_spending(db, owner, 2026, 12),
        ),
        "category_spending_aggregation": lambda db: financial_calculations.category_breakdown(
            db, owner
        ),
        "transaction_pagination": lambda db: finance_service.list_transactions(
            db, owner, date_from=date(2026, 10, 1), date_to=TODAY, page=1, page_size=20
        ),
        "transaction_search_filter": lambda db: finance_service.list_transactions(
            db, owner, search="market 12", date_from=date(2025, 1, 1), page_size=20
        ),
        "account_balance_reconciliation": lambda db: financial_calculations.current_account_balance(
            db, owner, account
        ),
        "budget_utilization": lambda db: budget_service._budget_spent(
            db,
            owner,
            db.get(Budget, budget_id),
        ),
        "savings_goal_progress": lambda db: financial_calculations.goal_progress(
            db, owner, goal_id
        ),
        "financial_reports": lambda db: (
            db.execute(
                analytics_repository.daily(
                    owner,
                    _window(),
                )
            ).all(),
            db.execute(analytics_repository.category_totals(owner, _window())).all(),
        ),
        "forecast_data_retrieval": lambda db: forecasting_service._monthly_spending_history(
            db, owner, months=24
        ),
        "anomaly_detection_inputs": lambda db: anomaly_detection._expenses(db, owner, "INR"),
        "savings_recommendation_inputs": lambda db: savings_recommendations._monthly_expenses(
            db, owner, "INR", TODAY
        ),
        "receipt_lookup_deduplication": lambda db: db.scalar(
            select(Receipt.id).where(
                Receipt.user_id == owner,
                Receipt.file_hash == data["receipt_hashes"][0],
            )
        ),
        "ai_financial_summary_retrieval": lambda db: ai_assistant_service._financial_context(
            db, owner
        ),
        "notification_retrieval": lambda db: db.scalars(
            select(Notification)
            .where(
                Notification.user_id == owner,
                Notification.is_read.is_(False),
                Notification.dismissed_at.is_(None),
            )
            .order_by(Notification.created_at.desc(), Notification.id)
            .limit(20)
        ).all(),
    }

    metrics: dict[str, object] = {}
    for name, workload in workloads.items():
        active_workload = name
        captured[name] = []
        for _ in range(WARMUPS):
            with Session(engine) as db:
                workload(db)
        elapsed: list[float] = []
        query_counts: list[int] = []
        for _ in range(RUNS):
            before_queries = len(captured[name])
            started = time.perf_counter()
            with Session(engine) as db:
                workload(db)
            elapsed.append((time.perf_counter() - started) * 1000)
            query_counts.append(len(captured[name]) - before_queries)
        metrics[name] = {
            "runs": RUNS,
            "warmups": WARMUPS,
            "median_ms": round(statistics.median(elapsed), 3),
            "p95_ms": round(percentile95(elapsed), 3),
            "median_select_count": int(statistics.median(query_counts)),
            "max_select_count": max(query_counts),
        }

    # Capture ANALYZE/BUFFERS plans for representative workload SELECTs. The
    # generated data are synthetic and this database is disposable/read-only here.
    plans: dict[str, str] = {}
    for name in (
        "dashboard_financial_summary",
        "transaction_pagination",
        "transaction_search_filter",
        "receipt_lookup_deduplication",
        "notification_retrieval",
    ):
        statement, params = captured[name][0]
        compiled = statement
        if isinstance(params, dict):
            bound = params
        else:
            bound = params or ()
        with engine.connect() as conn:
            result = conn.exec_driver_sql(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + compiled,
                bound,
            )
            plans[name] = "\n".join(row[0] for row in result)

    for name in ("transaction_pagination", "transaction_search_filter"):
        statement, params = captured[name][1]
        with engine.connect() as conn:
            result = conn.exec_driver_sql(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + statement,
                params or (),
            )
            plans[f"{name}_page"] = "\n".join(row[0] for row in result)

    event.remove(engine, "before_cursor_execute", track)
    return metrics, plans


def _window():
    from app.schemas.analytics import Window

    return Window(
        start=date(2026, 12, 1),
        end=TODAY,
        previous_start=date(2026, 11, 1),
        previous_end=date(2026, 11, 30),
        today=TODAY,
        interval="daily",
        timezone="UTC",
        currency="INR",
        account_id=None,
        category_id=None,
    )


def main() -> None:
    with private_cluster() as server, fresh_database(server) as url:
        engine = create_engine(url, hide_parameters=True)
        try:
            with engine.connect() as conn:
                cfg = alembic_config(conn)
                command.upgrade(cfg, "head")
                command.check(cfg)
                version = conn.exec_driver_sql("SHOW server_version").scalar_one()
                table_count = len(
                    conn.exec_driver_sql(
                        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                        "AND tablename <> 'alembic_version'"
                    ).all()
                )
                constraint_count = conn.exec_driver_sql(
                    "SELECT count(*) FROM pg_constraint c JOIN pg_namespace n "
                    "ON n.oid = c.connamespace WHERE n.nspname = 'public'"
                ).scalar_one()
                index_count = conn.exec_driver_sql(
                    "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public'"
                ).scalar_one()
                column_count = conn.exec_driver_sql(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
                ).scalar_one()
                constraint_types = dict(
                    conn.exec_driver_sql(
                        "SELECT c.contype, count(*) FROM pg_constraint c "
                        "JOIN pg_namespace n ON n.oid = c.connamespace "
                        "WHERE n.nspname = 'public' GROUP BY c.contype"
                    ).all()
                )
                index_features = conn.exec_driver_sql(
                    "SELECT count(*) FILTER (WHERE i.indnkeyatts > 1), "
                    "count(*) FILTER (WHERE i.indpred IS NOT NULL), "
                    "count(*) FILTER (WHERE i.indisunique) "
                    "FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid "
                    "JOIN pg_namespace n ON n.oid = t.relnamespace "
                    "WHERE n.nspname = 'public'"
                ).one()
                numeric_shapes = conn.exec_driver_sql(
                    "SELECT numeric_precision, numeric_scale, count(*) "
                    "FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND data_type = 'numeric' "
                    "GROUP BY numeric_precision, numeric_scale ORDER BY 1, 2"
                ).all()
                timestamp_types = dict(
                    conn.exec_driver_sql(
                        "SELECT data_type, count(*) FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND data_type LIKE 'timestamp%%' "
                        "GROUP BY data_type"
                    ).all()
                )
                revision = conn.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one()
            data = populate(engine)
            with engine.connect() as conn:
                conn.execute(text("ANALYZE"))
                actual = conn.execute(
                    text("SELECT count(*) FROM transactions WHERE user_id = :owner"),
                    {"owner": data["owners"][0]},
                ).scalar_one()
                other_actual = conn.execute(
                    text("SELECT count(*) FROM transactions WHERE user_id = :owner"),
                    {"owner": data["owners"][1]},
                ).scalar_one()
                assert actual >= 10_000
                assert other_actual == OTHER_ROWS
                assert (
                    conn.scalar(
                        select(func.sum(Transaction.amount)).where(
                            Transaction.user_id == UUID(data["owners"][0]),
                            Transaction.is_void.is_(False),
                        )
                    )
                    is not None
                )
            metrics, plans = benchmark(engine, data)
            report = {
                "postgresql": version,
                "revision": revision,
                "table_count": table_count,
                "constraint_count": constraint_count,
                "constraint_types": constraint_types,
                "index_count": index_count,
                "index_features": {
                    "composite": index_features[0],
                    "partial": index_features[1],
                    "unique": index_features[2],
                },
                "column_count": column_count,
                "numeric_shapes": numeric_shapes,
                "timestamp_types": timestamp_types,
                "dataset": {
                    **{
                        key: value
                        for key, value in data.items()
                        if key
                        not in {
                            "account_ids",
                            "category_ids",
                            "budget_ids",
                            "goal_ids",
                            "receipt_hashes",
                        }
                    },
                    "actual_primary_owner_transactions": actual,
                    "actual_other_owner_transactions": other_actual,
                    "accounts": 8,
                    "currencies": ["INR", "USD"],
                    "categories": 16,
                    "transfers": 320,
                    "budgets": 2,
                    "goals": 2,
                    "goal_contributions": 2,
                    "recurring_payments": 2,
                    "receipts": 2,
                    "notifications": 200,
                    "tags": 2,
                },
                "workloads": metrics,
                "plans": plans,
            }
            print(json.dumps(report, indent=2, default=str))
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
