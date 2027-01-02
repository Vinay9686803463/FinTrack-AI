from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.finance import Flow


class CategorySuggestionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_id: UUID
    category_id: UUID | None = None
    category_name: str | None = None
    confidence: str | None = None
    explanation: str | None = None
    source: str | None = None


class BulkCategorizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_ids: list[UUID] = Field(min_length=1)


class AcceptCategorizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_id: UUID


class ConfirmCategories(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: dict[UUID, UUID] = Field(min_length=1, max_length=100)


class MerchantPreferenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant: str = Field(min_length=1, max_length=200)
    category_id: UUID


class MerchantPreferenceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_key: str
    category_id: UUID
    category_name: str


class CategorizePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    transaction_type: Flow | None = None
