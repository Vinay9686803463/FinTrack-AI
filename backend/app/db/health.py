from sqlalchemy import text

from app.core.logging import logger
from app.db.session import Database


def is_connected(database: Database) -> bool:
    try:
        with database.session() as session:
            return session.scalar(text("SELECT 1")) == 1
    except Exception as exc:
        # Driver and URL parser errors may contain hostnames or credentials.
        logger.warning("db.unavailable", extra={"exception_type": type(exc).__name__})
        return False
