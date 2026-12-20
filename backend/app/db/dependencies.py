from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import DatabaseUnavailable


def get_db(request: Request) -> Iterator[Session]:
    """Provide a request-scoped session. Write services own the commit boundary."""
    try:
        with request.app.state.database.session() as session:
            yield session
    except (DatabaseUnavailable, OperationalError):
        raise HTTPException(status_code=503, detail="Database unavailable") from None
