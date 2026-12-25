"""Validation, readiness and canonical URLs for the private development cluster.

No DSN, hostname, socket path, username or driver error is logged or raised in
messages from this module. The cluster is never initialized, migrated or reset
here: it is only validated and started when it already exists.
"""

import os
import subprocess
import time
from pathlib import Path

from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.logging import logger

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND / ".local-pg"
DATA = ROOT / "data"
MARKER = ROOT / "fintrack-initialized"
DB_NAME = "fintrack_dev"
OWNER_ROLE = "fintrack_owner"
APP_ROLE = "fintrack_app"
EXPECTED_REVISION = "0011_receipt_hash_and_extraction"
LIBPQ_OVERRIDES = ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGSERVICEFILE")


class LocalClusterError(RuntimeError):
    """Redacted local cluster validation or readiness failure."""


def validate_private_cluster(root: Path = ROOT) -> Path:
    """Return the canonical socket directory only for an existing private cluster."""
    data = root / "data"
    marker = root / "fintrack-initialized"
    if root.is_symlink() or data.is_symlink() or len(os.fsencode(root)) > 90:
        raise LocalClusterError("Refusing an unsafe local cluster path")
    if not root.is_dir() or not (data / "PG_VERSION").is_file() or not marker.is_file():
        raise LocalClusterError("Local cluster is not initialized")
    if root.stat().st_mode & 0o077 or root.stat().st_uid != os.getuid():
        raise LocalClusterError("Refusing a non-private local cluster")
    return root


def cluster_urls(root: Path = ROOT) -> tuple[URL, URL]:
    """Build runtime and owner URLs with a programmatically encoded socket host."""
    socket = str(root)
    app_url = URL.create(
        "postgresql+psycopg",
        username=APP_ROLE,
        database=DB_NAME,
        query={"host": socket},
    )
    owner_url = URL.create(
        "postgresql+psycopg",
        username=OWNER_ROLE,
        database=DB_NAME,
        query={"host": socket},
    )
    return app_url, owner_url


def _pg_ctl(data: Path) -> str:
    try:
        bindir = subprocess.check_output(["pg_config", "--bindir"], text=True, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        raise LocalClusterError("PostgreSQL server tools are unavailable") from None
    return str(Path(bindir) / "pg_ctl")


def is_running(data: Path = DATA) -> bool:
    try:
        result = subprocess.run(
            [_pg_ctl(data), "-D", str(data), "status"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        raise LocalClusterError("Unable to determine local cluster status") from None
    if result.returncode == 0:
        return True
    if result.returncode == 3:
        return False
    raise LocalClusterError("Unable to determine local cluster status")


def _start_server(root: Path, data: Path) -> None:
    try:
        bindir = subprocess.check_output(["pg_config", "--bindir"], text=True, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        raise LocalClusterError("PostgreSQL server tools are unavailable") from None
    log = root / "postgres.log"
    options = [
        "-D",
        str(data),
        "-k",
        str(root),
        "-c",
        "listen_addresses=",
        "-c",
        "timezone=UTC",
        "-c",
        "log_min_error_statement=panic",
        "-c",
        "log_error_verbosity=terse",
    ]
    # Pass argv directly: pg_ctl -o splits on whitespace and breaks paths with spaces.
    with log.open("ab") as output:
        subprocess.Popen(
            [str(Path(bindir) / "postgres"), *options],
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )


def _check_identity(app_url: URL, owner_url: URL, root: Path) -> None:
    owner = create_engine(owner_url, poolclass=NullPool, connect_args={"connect_timeout": 1})
    try:
        with owner.connect() as conn:
            if conn.scalar(text("SELECT current_database()")) != DB_NAME:
                raise LocalClusterError("Unexpected local database")
            if conn.scalar(text("SELECT current_user")) != OWNER_ROLE:
                raise LocalClusterError("Unexpected local owner role")
            if conn.scalar(text("SHOW listen_addresses")):
                raise LocalClusterError("Local cluster must not listen on TCP")
            sockets = conn.scalar(text("SHOW unix_socket_directories")) or ""
            if str(root) not in sockets.split(","):
                raise LocalClusterError("Unexpected local socket directory")
            revision = (
                conn.scalar(text("SELECT version_num FROM public.alembic_version"))
                if conn.scalar(text("SELECT to_regclass('public.alembic_version')"))
                else None
            )
            if revision != EXPECTED_REVISION:
                raise LocalClusterError("Local schema revision does not match")
    except SQLAlchemyError:
        raise LocalClusterError("Local cluster is not ready") from None
    finally:
        owner.dispose()

    runtime = create_engine(app_url, poolclass=NullPool, connect_args={"connect_timeout": 1})
    try:
        with runtime.connect() as conn:
            if conn.scalar(text("SELECT 1")) != 1:
                raise LocalClusterError("Local cluster is not ready")
            if conn.scalar(text("SELECT current_user")) != APP_ROLE:
                raise LocalClusterError("Unexpected local runtime role")
    except SQLAlchemyError:
        raise LocalClusterError("Local cluster is not ready") from None
    finally:
        runtime.dispose()


def ensure_cluster(root: Path = ROOT, timeout: float = 15.0) -> tuple[URL, URL]:
    """Start or reuse the verified private cluster and return (app_url, owner_url)."""
    if any(os.getenv(key) for key in LIBPQ_OVERRIDES):
        raise LocalClusterError("Remove libpq connection overrides first")
    root = validate_private_cluster(root)
    data = root / "data"
    app_url, owner_url = cluster_urls(root)
    running = is_running(data)
    if not running:
        _start_server(root, data)
        logger.info("db.local.started")
    else:
        logger.info("db.local.reused")
    deadline = time.monotonic() + timeout
    while True:
        try:
            _check_identity(app_url, owner_url, root)
            return app_url, owner_url
        except LocalClusterError:
            if not running and time.monotonic() < deadline:
                time.sleep(0.2)
                continue
            raise


def initialize_new_cluster(root: Path = ROOT) -> tuple[URL, URL]:
    """Create and migrate a brand-new private cluster. Refuses to touch an existing one."""
    if root.exists():
        raise LocalClusterError("An existing local cluster is never re-initialized")
    data = root / "data"
    marker = root / "fintrack-initialized"
    if root.is_symlink() or len(os.fsencode(root)) > 90:
        raise LocalClusterError("Refusing an unsafe local cluster path")
    try:
        bindir = subprocess.check_output(["pg_config", "--bindir"], text=True, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        raise LocalClusterError("PostgreSQL server tools are unavailable") from None
    root.mkdir(mode=0o700, parents=True)
    try:
        subprocess.run(
            [
                str(Path(bindir) / "initdb"),
                "-D",
                str(data),
                "--encoding=UTF8",
                "--locale=C",
                "--auth-local=trust",
                "--auth-host=reject",
                "-U",
                OWNER_ROLE,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        marker.touch(mode=0o600)
        app_url, owner_url = cluster_urls(root)
        _start_server(root, data)
        bootstrap = create_engine(
            owner_url.set(database="postgres"),
            poolclass=NullPool,
            connect_args={"connect_timeout": 1},
        )
        try:
            deadline = time.monotonic() + 15.0
            while True:
                try:
                    with bootstrap.connect() as conn:
                        conn.scalar(text("SELECT 1"))
                    break
                except SQLAlchemyError:
                    if time.monotonic() >= deadline:
                        raise LocalClusterError("Local cluster did not become ready") from None
                    time.sleep(0.2)
        finally:
            bootstrap.dispose()
        from alembic import command
        from alembic.config import Config
        from sqlalchemy.orm import Session

        from app.db.seed import seed_categories

        server = create_engine(owner_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
        try:
            with server.connect() as conn:
                conn.exec_driver_sql(f"CREATE DATABASE {DB_NAME}")
                conn.exec_driver_sql(f"CREATE ROLE {APP_ROLE} LOGIN")
        finally:
            server.dispose()

        engine = create_engine(owner_url, hide_parameters=True)
        try:
            with engine.begin() as conn:
                config = Config(str(BACKEND / "alembic.ini"))
                config.attributes["connection"] = conn
                command.upgrade(config, "head")
                with Session(conn) as db, db.begin():
                    seed_categories(db)
                conn.exec_driver_sql(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public "
                    f"TO {APP_ROLE}"
                )
                conn.exec_driver_sql(
                    f"REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {APP_ROLE}"
                )
        finally:
            engine.dispose()
        _check_identity(app_url, owner_url, root)
        logger.info("db.local.initialized")
        return app_url, owner_url
    except Exception:
        raise LocalClusterError("Local cluster initialization failed") from None


def resolve_development_urls(
    settings: Settings, *, ensure_server: bool = False
) -> tuple[URL, URL] | None:
    """Resolve canonical local URLs only for development with blank DB settings.

    Returns None for clean checkouts and any non-development environment; explicit
    database settings are never overridden or silently replaced.
    """
    if (
        settings.app_env != "development"
        or settings.database_url
        or settings.direct_database_url
        or not ROOT.exists()
    ):
        return None
    if ensure_server:
        return ensure_cluster(ROOT)
    validate_private_cluster(ROOT)
    return cluster_urls(ROOT)
