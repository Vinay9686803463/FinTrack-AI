from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class AIUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt_tokens: int | None = None
    response_tokens: int | None = None
    total_tokens: int | None = None


class AIResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    model: str
    provider: str
    latency_ms: int
    usage: AIUsage = Field(default_factory=AIUsage)


class AIStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt_demo: bool = False
    configured: bool
    provider: str
    model: str
    available: bool
    reason: str | None = None
    consent_required: bool = True
    consent_granted: bool = False
    consented_at: datetime | None = None
    daily_limit: int = 0
    used_today: int = 0
    remaining_today: int = 0


class AIConsentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    granted: StrictBool


class AIUsageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usage_date: str
    request_count: int
    prompt_tokens: int
    response_tokens: int
