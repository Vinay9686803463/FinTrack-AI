import unicodedata
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def validate_name(value: str) -> str:
    value = value.strip()
    if not any(c.isalpha() for c in value) or any(
        unicodedata.category(c) in ("Cc", "Cs") or c in "<>" for c in value
    ):
        raise ValueError("Invalid name")
    return value


FullName = Annotated[str, Field(min_length=1, max_length=150), AfterValidator(validate_name)]


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: FullName


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    full_name: str
    email: str
    role: Literal["USER", "ADMIN"]
    is_verified: bool
