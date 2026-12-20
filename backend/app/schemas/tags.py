from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.schemas.finance import Color, Input, Response

TagName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class TagCreate(Input):
    name: TagName
    color: Color | None = None


class TagUpdate(Input):
    name: TagName | None = None
    color: Color | None = None
    is_archived: bool | None = None

    @model_validator(mode="after")
    def has_change(self):
        return self.validate_patch("name")


class TagResponse(Response):
    id: UUID
    name: str
    color: str | None
    is_archived: bool
    usage_count: int = 0
    created_at: datetime


class TagAssign(Input):
    tag_ids: list[UUID] = Field(default_factory=list, max_length=20)
