"""All private lookups require the acting user's ID; no role grants an override."""

from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.db.base import Owned


class ResourceNotFound(LookupError):
    """Missing and foreign resources are intentionally indistinguishable."""


def owned[T: Owned](model: type[T], user_id: UUID) -> Select[tuple[T]]:
    if not isinstance(user_id, UUID):
        raise ResourceNotFound("Owner required")
    return select(model).where(model.user_id == user_id)


def require_owned[T: Owned](
    session: Session, model: type[T], user_id: UUID, resource_id: UUID, *, lock: bool = False
) -> T:
    query = owned(model, user_id).where(model.id == resource_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    result = session.scalar(query)
    if result is None:
        raise ResourceNotFound("Resource not found")
    return result
