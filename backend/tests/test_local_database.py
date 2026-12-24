import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import make_url, text
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.db import Database, local_cluster
from app.db.local_cluster import (
    APP_ROLE,
    DB_NAME,
    OWNER_ROLE,
    LocalClusterError,
    cluster_urls,
    ensure_cluster,
    initialize_new_cluster,
    resolve_development_urls,
    validate_private_cluster,
)
from app.db.session import DatabaseUnavailable, migration_url, normalize_url
from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def private_cluster(tmp_path: Path) -> Path:
    root = tmp_path / "Windows File" / ".local-pg"
    (root / "data").mkdir(parents=True)
    (root / "data" / "PG_VERSION").write_text("18\n")
    (root / "fintrack-initialized").touch(mode=0o600)
    root.chmod(0o700)
    return root


def development_settings(**overrides):
    defaults = dict(_env_file=None, app_env="development")
    return Settings(**(defaults | overrides))


def deployed_settings():
    # Bypass deployment validation when testing resolution of a non-development app.
    return Settings.model_construct(
        app_env="production",
        jwt_secret_key=SecretStr("deploy-signing-0123456789abcdef0123456789abcdef"),
        upstash_redis_rest_url="https://example.upstash.io",
        upstash_redis_rest_token=SecretStr("deploy-redis-token"),
    )


def test_cluster_urls_encode_socket_path_with_spaces(tmp_path):
    root = tmp_path / "Windows File" / ".local-pg"
    app_url, owner_url = cluster_urls(root)
    assert " " not in app_url.render_as_string(hide_password=False)
    assert " " not in owner_url.render_as_string(hide_password=False)
    for url, role in ((app_url, APP_ROLE), (owner_url, OWNER_ROLE)):
        parsed = make_url(url.render_as_string(hide_password=False))
        assert parsed.drivername == "postgresql+psycopg"
        assert parsed.username == role
        assert parsed.database == DB_NAME
        assert parsed.query["host"] == str(root)


def test_private_cluster_lifecycle_starts_reuses_and_recovers(monkeypatch):
    if not shutil.which("pg_config") or (hasattr(os, "getuid") and os.getuid() == 0):
        pytest.skip("PostgreSQL 15+ server tools and a non-root user required")
    bindir = Path(subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
    if not all((bindir / name).is_file() for name in ("initdb", "pg_ctl", "postgres")):
        pytest.skip("PostgreSQL server tools are unavailable")
    for key in local_cluster.LIBPQ_OVERRIDES:
        monkeypatch.delenv(key, raising=False)
    parent = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else None
    with TemporaryDirectory(prefix="ft-pg-", dir=parent) as tmp:
        root = Path(tmp) / "Windows File" / ".local-pg"
        data = root / "data"
        app_url, owner_url = initialize_new_cluster(root)
        assert app_url.query["host"] == str(root) and owner_url.username == OWNER_ROLE
        assert " " not in app_url.render_as_string(hide_password=False)
        assert ensure_cluster(root) == (app_url, owner_url)
        subprocess.run([str(bindir / "pg_ctl"), "-D", str(data), "-m", "fast", "stop"], check=True)
        assert ensure_cluster(root) == (app_url, owner_url)
        with pytest.raises(LocalClusterError):
            initialize_new_cluster(root)
        subprocess.run([str(bindir / "pg_ctl"), "-D", str(data), "-m", "fast", "stop"], check=True)


def test_validate_private_cluster_rejects_unknown_paths(tmp_path):
    root = private_cluster(tmp_path)
    assert validate_private_cluster(root) == root
    root.chmod(0o755)
    with pytest.raises(LocalClusterError):
        validate_private_cluster(root)
    root.chmod(0o700)
    (root / "fintrack-initialized").unlink()
    with pytest.raises(LocalClusterError):
        validate_private_cluster(root)
    alias = tmp_path / "alias"
    alias.symlink_to(root)
    with pytest.raises(LocalClusterError):
        validate_private_cluster(alias)


def test_resolve_development_urls_respects_environment_and_explicit_urls(tmp_path, monkeypatch):
    root = private_cluster(tmp_path)
    monkeypatch.setattr(local_cluster, "ROOT", root)
    urls = resolve_development_urls(development_settings())
    assert urls is not None
    assert urls[0].query["host"] == str(root)
    assert resolve_development_urls(deployed_settings()) is None
    assert resolve_development_urls(development_settings(app_env="test")) is None
    explicit = SecretStr("postgresql+psycopg://reader@ep-pooler.example/db?sslmode=require")
    assert resolve_development_urls(development_settings(database_url=explicit)) is None
    monkeypatch.setattr(local_cluster, "ROOT", tmp_path / "missing")
    assert resolve_development_urls(development_settings()) is None


def test_migration_url_uses_canonical_owner_in_development(tmp_path, monkeypatch):
    root = private_cluster(tmp_path)
    monkeypatch.setattr(local_cluster, "ROOT", root)
    url = migration_url(development_settings())
    assert url.username == OWNER_ROLE
    assert url.query["host"] == str(root)
    with pytest.raises(DatabaseUnavailable):
        migration_url(deployed_settings())


async def test_create_app_resolves_local_database_only_in_development(engine, monkeypatch):
    monkeypatch.setattr(
        "app.main.resolve_development_urls",
        lambda settings, **k: (
            (engine.url, engine.url) if settings.app_env == "development" else None
        ),
    )
    monkeypatch.setattr("app.main.ensure_cluster", lambda *a, **k: (engine.url, engine.url))
    app = create_app(development_settings())
    assert app.state.local_database is True
    assert normalize_url(app.state.settings.database_url) == engine.url
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/health/database")
        assert response.status_code == 200
        assert response.json() == {"status": "healthy", "database": "connected"}
    app.state.database.dispose()

    deployed = create_app(deployed_settings())
    assert deployed.state.local_database is False
    async with AsyncClient(transport=ASGITransport(app=deployed), base_url="http://test") as client:
        response = await client.get("/api/v1/health/database")
        assert response.status_code == 503
    deployed.state.database.dispose()


async def test_database_unavailable_is_redacted(monkeypatch):
    secret = "top-secret-password-" + quote("private host")
    broken = SecretStr(f"postgresql+psycopg://reader:{secret}@127.0.0.1:1/db")
    app = create_app(Settings(_env_file=None, app_env="test", database_url=broken))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/health/database")
        assert response.status_code == 503
        assert "secret" not in response.text.lower()
    app.state.database.dispose()


def test_database_recovery_retries_only_connection_setup(engine, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=engine.url.render_as_string(hide_password=False),
    )
    calls = []
    original = Database.session_factory.fget

    @property
    def flaky(self):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("SELECT 1", {}, Exception("connection lost"))
        return original(self)

    monkeypatch.setattr(Database, "session_factory", flaky)
    recoveries = []
    database = Database(settings, recovery=lambda: (recoveries.append(1), True)[1])
    with database.session() as session:
        assert session.scalar(text("SELECT 1")) == 1
    assert len(recoveries) == 1 and len(calls) == 2
    database.dispose()


def test_database_recovery_failure_propagates(engine, monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=engine.url.render_as_string(hide_password=False),
    )

    @property
    def broken(self):
        raise OperationalError("SELECT 1", {}, Exception("connection lost"))

    monkeypatch.setattr(Database, "session_factory", broken)
    database = Database(settings, recovery=lambda: False)
    with pytest.raises(OperationalError):
        with database.session():
            pass
    database.dispose()
