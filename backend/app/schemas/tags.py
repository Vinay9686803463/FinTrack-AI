from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.schemas.finance import Color, Input, Response

TagName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^|\x00-\x1f]+$"
    ),
]


class TagCreate(Input):
    name: TagName
    color: Color | None = None


class TagUpdate(Input):
    name: TagName | None = None
    color: Color | None = None
    is_archived: bool | None = None

    @model_validator(mode="after")
    def has_change(self):
        return self.validate_patch("name", "is_archived")


class TagResponse(Response):
    id: UUID
    name: str
    color: str | None
    is_archived: bool
    usage_count: int = 0
    created_at: datetime


class TagAssign(Input):
    tag_ids: list[UUID] = Field(default_factory=list, max_length=20)


class Bulk(TagAssign):
    transaction_ids: list[UUID] = Field(min_length=1, max_length=100)
    action: Literal["add", "remove", "category", "void"]
    category_id: UUID | None = None
    request_key: UUID
    confirm: Literal[True]

    @model_validator(mode="after")
    def valid_selection(self):
        if len(set(self.transaction_ids)) != len(self.transaction_ids):
            raise ValueError("Select distinct entries")
        if (self.action == "category") != bool(self.category_id) or (
            self.action in ("add", "remove")
        ) != bool(self.tag_ids):
            raise ValueError("Choose the required tags or category")
        return self


class BulkResult(Response):
    count: int
    replay: bool
