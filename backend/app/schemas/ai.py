from pydantic import BaseModel, ConfigDict, Field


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
    configured: bool
    provider: str
    model: str
    available: bool
    reason: str | None = None
