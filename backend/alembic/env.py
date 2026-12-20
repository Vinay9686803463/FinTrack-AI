from alembic import context
from alembic.util import CommandError
from sqlalchemy import create_engine, make_url, pool

from app.core.config import Settings
from app.db.base import Base


def run_migrations_offline() -> None:
    """Generate SQL with just a dialect, even if no database is configured."""
    context.configure(dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    database_url = Settings().database_url
    if database_url is None:
        raise CommandError("Online migrations require DATABASE_URL.")
    url = make_url(database_url.get_secret_value())
    if url.get_backend_name() != "postgresql":
        raise CommandError("DATABASE_URL must be a PostgreSQL URL.")
    engine = create_engine(url.set(drivername="postgresql+psycopg"), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
