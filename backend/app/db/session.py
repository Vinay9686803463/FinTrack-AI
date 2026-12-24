from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Lock

from pydantic import SecretStr
from sqlalchemy import URL, Engine, create_engine, event, make_url
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.logging import logger
from app.db.local_cluster import LocalClusterError, resolve_development_urls


class DatabaseUnavailable(Exception):
    """A deliberately redacted configuration or connectivity failure."""


def normalize_url(secret: SecretStr | None) -> URL:
    if not secret:
        raise DatabaseUnavailable("Missing database configuration")
    try:
        url = make_url(secret.get_secret_value())
    except (SQLAlchemyError, ValueError, TypeError):
        raise DatabaseUnavailable("Invalid database configuration") from None
    if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.database:
        raise DatabaseUnavailable("Expected a PostgreSQL database")
    # Work on the parsed URL: no interpolation or double decoding of passwords.
    url = url.set(drivername="postgresql+psycopg")
    host_override = url.query.get("host") or ""
    is_unix_socket = host_override.startswith("/")
    if not is_unix_socket and (
        url.host not in {"localhost", "127.0.0.1", "::1", None} or "host" in url.query
    ):
        if url.query.get("sslmode") not in ("require", "verify-ca", "verify-full"):
            url = url.update_query_dict({"sslmode": "require"})
    return url


def runtime_url(settings: Settings) -> URL:
    url = settings.database_url
    if not url:
        try:
            resolved = resolve_development_urls(settings)
        except LocalClusterError:
            resolved = None
        if resolved is not None:
            url = SecretStr(resolved[0].render_as_string(hide_password=False))
    return normalize_url(url)


def migration_url(settings: Settings) -> URL:
    direct = settings.direct_database_url
    if not direct:
        try:
            resolved = resolve_development_urls(settings)
        except LocalClusterError:
            resolved = None
        if resolved is not None:
            direct = SecretStr(resolved[1].render_as_string(hide_password=False))
    url = normalize_url(direct or settings.database_url)
    if "-pooler." in (url.host or "").lower():
        raise DatabaseUnavailable("Configure a direct migration connection")
    return url


def build_engine(url: URL, settings: Settings, *, direct: bool = False) -> Engine:
    options = (
        {"poolclass": NullPool}
        if direct or settings.db_null_pool
        else {"pool_pre_ping": True, "pool_timeout": settings.db_connect_timeout}
    )
    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"connect_timeout": settings.db_connect_timeout, "prepare_threshold": None},
        **options,
    )
    if settings.db_echo:
        # SQLAlchemy echo can expose SQL literals; log only the kind of operation.
        @event.listens_for(engine, "after_cursor_execute")
        def log_operation(conn, cursor, statement, parameters, context, executemany):
            verb = statement.strip().split(maxsplit=1)[0].upper() if statement.strip() else ""
            operation = verb if verb in {"SELECT", "INSERT", "UPDATE", "DELETE"} else "OTHER"
            logger.info("db.statement", extra={"operation": operation})

    return engine


class Database:
    """One lazy engine and session factory per application, not per request."""

    def __init__(self, settings: Settings, *, recovery: Callable[[], bool] | None = None):
        self.settings = settings
        self.recovery = recovery
        self._lock = Lock()
        self._engine: Engine | None = None
        self._factory: sessionmaker[Session] | None = None

    @property
    def session_factory(self) -> sessionmaker[Session]:
        with self._lock:
            if self._factory is None:
                url = normalize_url(self.settings.database_url)
                self._engine = build_engine(url, self.settings)
                self._factory = sessionmaker(self._engine, expire_on_commit=False)
            return self._factory

    def _probe(self) -> None:
        """Verify the engine can reach PostgreSQL without touching the caller's Session."""
        with self.session_factory() as probe:
            with probe.bind.connect() as conn:
                conn.exec_driver_sql("SELECT 1")

    def _open(self) -> Session:
        """Check availability before handing a clean session to application code."""
        try:
            self._probe()
        except (DatabaseUnavailable, OperationalError):
            if not (self.recovery and self.recovery()):
                raise
            self._probe()
        return self.session_factory()

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self._open() as session:
            try:
                yield session
            except Exception:
                session.rollback()
                raise

    def dispose(self) -> None:
        with self._lock:
            if self._engine is not None:
                self._engine.dispose()
                self._engine = self._factory = None
