from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import configure_mappers
from sqlalchemy.pool import NullPool, QueuePool

from app.core.config import Settings
from app.db import Base, Database
from app.db.preflight import inspect_database
from app.db.session import DatabaseUnavailable, build_engine, migration_url, normalize_url
from app.main import create_app
from app.models import User
from tests import postgres
from tests.conftest import alembic_config


def local_settings(**overrides):
    values = dict(
        app_env="test", database_url=None, test_database_url=None, direct_database_url=None
    )
    return Settings(_env_file=None, **(values | overrides))


def test_url_preserves_encoded_components_and_ssl():
    raw = f"{uuid4()}+@%/:?#"
    encoded = quote(raw, safe="")
    secret = SecretStr(
        f"postgresql://example:{encoded}@ep-test-pooler.example/db"
        "?channel_binding=require&sslmode=verify-full&application_name=a%2Bb"
    )
    url = normalize_url(secret)
    assert url.drivername == "postgresql+psycopg"
    assert url.password == raw
    assert url.query == {
        "channel_binding": "require",
        "sslmode": "verify-full",
        "application_name": "a+b",
    }
    with pytest.raises(DatabaseUnavailable):
        migration_url(local_settings(database_url=secret))
    direct = "postgresql+psycopg://ep-test.example/db?sslmode=disable"
    target = migration_url(local_settings(database_url=secret, direct_database_url=direct))
    assert target.host == "ep-test.example" and target.query["sslmode"] == "require"


@pytest.mark.parametrize(
    "url",
    ["bad", "postgresql+asyncpg://localhost/x", "postgresql://x:bad/db"],
    ids=["malformed", "async-driver", "port"],
)
def test_invalid_urls_redacted(url):
    with pytest.raises(DatabaseUnavailable) as exc:
        normalize_url(SecretStr(url))
    assert url not in str(exc.value)


def test_pool_and_timeout():
    url = normalize_url(SecretStr("postgresql://127.0.0.1/db"))
    for null, cls in ((True, NullPool), (False, QueuePool)):
        engine = build_engine(url, local_settings(db_null_pool=null))
        assert isinstance(engine.pool, cls)
        assert engine.hide_parameters and not engine.echo
        engine.dispose()
    with pytest.raises(ValidationError):
        local_settings(db_connect_timeout=0)


@pytest.mark.parametrize(
    "target",
    [
        "postgresql://127.0.0.1/fintrack",
        "postgresql://other.example/fintrack_test",
        "postgresql://127.0.0.1/fintrack_test?host=other.example",
        "postgresql://127.0.0.1/fintrack_test?service=elsewhere",
        "postgresql:///fintrack_test",
    ],
    ids=["normal-db", "remote", "host-override", "service-override", "no-host"],
)
def test_reject_unsafe_provisioning_targets(target):
    with pytest.raises(ValueError):
        postgres.test_server(local_settings(test_database_url=target))


def test_reject_same_application_or_migration_database():
    target = "postgresql://127.0.0.1/fintrack_test"
    for field in ("database_url", "direct_database_url"):
        with pytest.raises(ValueError):
            postgres.test_server(local_settings(test_database_url=target, **{field: target}))


def test_mappers_and_relationships():
    configure_mappers()
    assert len(Base.registry.mappers) == len(Base.metadata.tables) == 35
    assert {
        "subscriptions",
        "recurring_occurrences",
        "notification_preferences",
        "import_batches",
        "import_batch_rows",
        "transaction_tags",
        "transaction_tag_links",
        "budgets",
        "budget_allocations",
        "budget_period_records",
        "budget_thresholds",
        "savings_goals",
        "goal_contributions",
    } <= Base.metadata.tables.keys()
    for mapper in Base.registry.mappers:
        assert mapper.primary_key[0].type.python_type is UUID
        for relation in mapper.relationships:
            assert relation.back_populates
            assert relation.mapper.relationships[relation.back_populates].mapper == mapper
        for fk in mapper.local_table.foreign_key_constraints:
            assert fk.ondelete in {"CASCADE", "RESTRICT", "SET NULL"}


def test_round_trip_migration(pg_server):
    with postgres.fresh_database(pg_server) as url:
        engine = create_engine(url, poolclass=NullPool)
        with engine.connect() as conn:
            config = alembic_config(conn)
            heads = ScriptDirectory.from_config(config).get_heads()
            assert heads == ["0011_receipt_hash_and_extraction"]
            for attempt in range(2):
                command.upgrade(config, "head")
                command.check(config)
                assert set(inspect(conn).get_table_names()) == set(Base.metadata.tables) | {
                    "alembic_version"
                }
                assert (
                    conn.scalar(text("SELECT version_num FROM alembic_version"))
                    == "0011_receipt_hash_and_extraction"
                )
                conn.commit()
                if not attempt:
                    command.downgrade(config, "base")
                    assert set(inspect(conn).get_table_names()) == {"alembic_version"}
                    assert (
                        conn.scalar(
                            text(
                                "SELECT count(*) FROM pg_proc WHERE proname LIKE 'ft_%' "
                                "AND pronamespace = 'public'::regnamespace"
                            )
                        )
                        == 0
                    )
                    conn.commit()


def test_upgrade_preserves_existing_ledger(pg_server):
    with (
        postgres.fresh_database(pg_server) as url,
        create_engine(url, poolclass=NullPool).connect() as conn,
    ):
        config = alembic_config(conn)
        command.upgrade(config, "0003_finance_management")
        conn.execute(
            text("""
          WITH u AS (INSERT INTO users(email,full_name)
                     VALUES ('ledger@example.test','Ledger') RETURNING id),
          a AS (INSERT INTO accounts(user_id,name,account_type,opening_balance)
                SELECT id,'Bank','BANK',450.10 FROM u RETURNING id,user_id),
          c AS (INSERT INTO categories(user_id,name,category_type)
                SELECT id,'Salary','INCOME' FROM u RETURNING id)
          INSERT INTO transactions(user_id,account_id,category_id,title,
                                   transaction_type,amount,transaction_date)
          SELECT a.user_id,a.id,c.id,'Pay','INCOME',123.45,current_date FROM a,c
        """)
        )
        ledger = text(
            "SELECT u.id,a.id,a.opening_balance,t.id,t.amount,t.category_id "
            "FROM users u JOIN accounts a ON u.id=a.user_id "
            "JOIN transactions t ON t.account_id=a.id"
        )
        before = conn.execute(ledger).one()
        conn.commit()
        command.upgrade(config, "head")
        command.check(config)
        assert conn.execute(ledger).one() == before


def test_preflight_and_session_rollback(engine):
    settings = local_settings(database_url=engine.url.render_as_string(hide_password=False))
    version, tables, revision = inspect_database(engine.url, engine.url.database, settings)
    assert int(version) >= 150000 and tables == 36
    assert revision == "0011_receipt_hash_and_extraction"
    database = Database(settings)
    with pytest.raises(RuntimeError), database.session() as session:
        session.add(User(email="rollback@example.test", full_name="Rollback"))
        session.flush()
        raise RuntimeError("abort")
    with database.session() as session:
        assert session.scalar(select(User).where(User.email == "rollback@example.test")) is None
    database.dispose()


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def check_health(settings, expected):
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get("/api/v1/health/database")
        assert response.status_code == expected
        if expected == 200:
            assert response.json() == {"status": "healthy", "database": "connected"}
        else:
            assert response.json() == {"status": "unhealthy", "database": "disconnected"}
        assert (await client.get("/api/v1/health")).status_code == 200


@pytest.mark.anyio
async def test_connected(engine):
    await check_health(
        local_settings(database_url=engine.url.render_as_string(hide_password=False)), 200
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "target",
    [None, "bad-url", "postgresql:///missing?host=/nonexistent/fintrack"],
    ids=["missing", "invalid", "offline"],
)
async def test_unavailable(target):
    await check_health(local_settings(database_url=target), 503)
