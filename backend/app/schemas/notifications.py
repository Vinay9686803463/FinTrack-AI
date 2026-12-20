from datetime import datetime
from uuid import UUID

from app.schemas.finance import Response


class NotificationResponse(Response):
    id: UUID
    title: str
    message: str
    notification_type: str
    is_read: bool
    read_at: datetime | None
    action_url: str | None = None
    entity_type: str | None = None
    entity_id: UUID | None = None
    created_at: datetime


class NotificationList(Response):
    items: list[NotificationResponse]
    unread_count: int
    total: int
    page: int
    page_size: int
