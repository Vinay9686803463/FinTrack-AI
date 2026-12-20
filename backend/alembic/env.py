from alembic import context
from alembic.util import CommandError
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from app import models  # noqa: F401 -- register every mapper with Base
from app.core.config import Settings
from app.db.base import Base, Money, UTCDateTime
from app.db.session import DatabaseUnavailable, build_engine, migration_url


def render_item(kind, obj, autogen_context):
    # Revisions must be self-contained, independent of future Python validators.
    if kind == "type" and isinstance(obj, (Money, UTCDateTime)):
        return f"sa.{obj.impl!r}"
    return False


def run_migrations_offline() -> None:
    """Generate SQL with just a dialect, even if no database is configured."""
    context.configure(dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def migrate(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_type=True,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Test callers supply a connection to a database they created themselves.
    connection = context.config.attributes.get("connection")
    if connection is not None:
        migrate(connection)
        return
    settings = Settings()
    try:
        engine = build_engine(migration_url(settings), settings, direct=True)
        try:
            with engine.connect() as conn:
                migrate(conn)
        finally:
            engine.dispose()
    except (DatabaseUnavailable, SQLAlchemyError, ValueError) as exc:
        raise CommandError(
            f"Migration failed ({type(exc).__name__}). Check direct connection and schema."
        ) from None


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
