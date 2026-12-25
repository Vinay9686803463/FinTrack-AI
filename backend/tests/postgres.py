"""Provision disposable PostgreSQL databases without touching an application database."""

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import URL, create_engine, inspect, text
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.db.session import DatabaseUnavailable, normalize_url


class PostgresMissing(Exception):
    pass


def test_server(settings: Settings) -> URL:
    """Allow an explicit local provisioning database only, never migrations on it."""
    try:
        url = normalize_url(settings.test_database_url)
        if (
            url.host not in {"127.0.0.1", "::1"}
            or url.database != "fintrack_test"
            or url.query
            or any(os.getenv(k) for k in ("PGSERVICE", "PGHOSTADDR", "PGOPTIONS"))
        ):
            raise ValueError("Unsafe TEST_DATABASE_URL")
        for current in (settings.database_url, settings.direct_database_url):
            if current and normalize_url(current).database == url.database:
                raise ValueError("Test database must be distinct")
    except DatabaseUnavailable:
        raise ValueError("Unsafe test database configuration") from None
    return url


@contextmanager
def private_cluster() -> Iterator[URL]:
    """A random mode-0700 socket directory, no TCP listener or system service."""
    if any(os.getenv(k) for k in ("PGSERVICE", "PGHOSTADDR", "PGOPTIONS")):
        raise ValueError("Unset libpq connection overrides before provisioning tests")
    pg_config = shutil.which("pg_config")
    if not pg_config or (hasattr(os, "getuid") and os.getuid() == 0):
        raise PostgresMissing("PostgreSQL 15+ server tools and a non-root user required")
    bindir = Path(subprocess.check_output([pg_config, "--bindir"], text=True).strip())
    if not all((bindir / name).is_file() for name in ("pg_ctl", "initdb")):
        raise PostgresMissing("Missing initdb or pg_ctl")
    parent = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else None
    with TemporaryDirectory(prefix="fintrack-pg-", dir=parent) as tmp:
        data = Path(tmp) / "cluster"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        subprocess.run(
            [
                bindir / "initdb",
                "-D",
                data,
                "--no-sync",
                "--encoding=UTF8",
                "--locale=C",
                "--auth-local=trust",
                "--auth-host=reject",
                "-U",
                "fintrack_test",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            env=env,
        )
        ctl = [bindir / "pg_ctl", "-D", data, "-w"]
        subprocess.run(
            [
                *ctl,
                "-l",
                Path(tmp) / "postgres.log",
                "-o",
                f"-F -k {tmp} -c listen_addresses='' -c timezone=UTC",
                "start",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            env=env,
        )
        try:
            yield URL.create(
                "postgresql+psycopg",
                username="fintrack_test",
                database="postgres",
                query={"host": tmp},
            )
        finally:
            subprocess.run(
                [*ctl, "-m", "fast", "stop"], check=True, stdout=subprocess.DEVNULL, env=env
            )


@contextmanager
def fresh_database(server: URL) -> Iterator[URL]:
    # DDL only uses a name generated here. Never DROP a database supplied by the caller.
    name = f"fintrack_test_{uuid4().hex}"
    engine = create_engine(server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with engine.connect() as connection:
        if not connection.scalar(
            text("SELECT inet_server_addr() IS NULL OR inet_server_addr() IN ('127.0.0.1', '::1')")
        ):
            raise ValueError("Only a local test server is permitted")
        if connection.dialect.server_version_info < (15,):
            raise PostgresMissing("PostgreSQL 15+ required")
        connection.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE template0')
        try:
            yield server.set(database=name)
        finally:
            connection.exec_driver_sql(f'DROP DATABASE "{name}"')


def verify_migrations() -> None:
    """Run the real CLI against a fresh, socket-only local cluster."""
    with private_cluster() as server, fresh_database(server) as url:
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(
            APP_ENV="test",
            DIRECT_DATABASE_URL=url.render_as_string(hide_password=False),
            DATABASE_URL=url.render_as_string(hide_password=False),
            TEST_DATABASE_URL="",
        )

        def run(*args: str) -> None:
            print("alembic", *args, flush=True)
            subprocess.run([sys.executable, "-m", "alembic", *args], env=env, check=True)

        run("heads")
        run("history")
        subprocess.run(
            [sys.executable, "-m", "app.db.preflight", "--expected-database", url.database],
            env=env,
            check=True,
        )
        run("upgrade", "head")
        run("current")
        run("check")
        run("downgrade", "base")
        engine = create_engine(url, poolclass=NullPool)
        assert not set(inspect(engine).get_table_names()) - {"alembic_version"}
        run("upgrade", "head")
        tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert len(tables) == 35
        with engine.connect() as connection:
            print(
                "PostgreSQL", connection.scalar(text("SHOW server_version")), len(tables), "tables"
            )
        run("check")
        for _ in range(2):
            subprocess.run([sys.executable, "-m", "app.db.seed"], env=env, check=True)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM categories WHERE is_default")) == 30
            assert connection.scalar(text("SELECT count(*) FROM users")) == 0


if __name__ == "__main__":
    verify_migrations()
