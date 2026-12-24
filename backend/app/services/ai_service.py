"""Gemini-backed AI infrastructure.

No financial data is sent unless the caller has already obtained consent and
passed only the minimum owner-scoped context required. All provider errors are
sanitized before reaching API responses/logs.
"""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Protocol

from pydantic import BaseModel

from app.core.config import Settings
from app.core.logging import logger
from app.schemas.ai import AIResult, AIStatus, AIUsage


class AIUnavailable(RuntimeError):
    """Safe, user-displayable AI unavailability."""


class AIProvider(Protocol):
    name: str

    def generate(self, *, prompt: str, system: str, schema: type[BaseModel] | None) -> AIResult: ...


@dataclass
class MockAIProvider:
    name: str = "mock"
    model: str = "mock-model"
    text: str = "Mock AI response."
    fail: Exception | None = None

    def generate(self, *, prompt: str, system: str, schema: type[BaseModel] | None) -> AIResult:
        if self.fail:
            raise self.fail
        return AIResult(
            text=self.text,
            model=self.model,
            provider=self.name,
            latency_ms=1,
            usage=AIUsage(),
        )


class GeminiProvider:
    name = "gemini"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.gemini_model

    def generate(self, *, prompt: str, system: str, schema: type[BaseModel] | None) -> AIResult:
        if not self.settings.gemini_api_key:
            raise AIUnavailable("AI assistant is not configured.")
        try:
            from google import genai
            from google.genai import types
        except Exception as exc:  # pragma: no cover - dependency/import guard
            raise AIUnavailable("AI assistant is unavailable.") from exc

        client = genai.Client(api_key=self.settings.gemini_api_key.get_secret_value())
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.2,
            max_output_tokens=800,
            response_mime_type="application/json" if schema else "text/plain",
            response_schema=schema,
        )
        started = perf_counter()
        last_exc: Exception | None = None
        for attempt in range(self.settings.gemini_max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=config,
                )
                text = (response.text or "").strip()
                if not text:
                    raise AIUnavailable("AI assistant returned an empty response.")
                usage = getattr(response, "usage_metadata", None)
                return AIResult(
                    text=text,
                    model=self.model,
                    provider=self.name,
                    latency_ms=int((perf_counter() - started) * 1000),
                    usage=AIUsage(
                        prompt_tokens=getattr(usage, "prompt_token_count", None),
                        response_tokens=getattr(usage, "candidates_token_count", None),
                        total_tokens=getattr(usage, "total_token_count", None),
                    ),
                )
            except AIUnavailable:
                raise
            except Exception as exc:  # provider/transport errors are sanitized
                last_exc = exc
                if attempt >= self.settings.gemini_max_retries:
                    break
        logger.warning(
            "ai.provider_failure",
            extra={
                "provider": self.name,
                "exception_type": type(last_exc).__name__ if last_exc else "unknown",
            },
        )
        raise AIUnavailable("AI assistant is temporarily unavailable.")


class AIService:
    def __init__(self, settings: Settings, provider: AIProvider | None = None):
        self.settings = settings
        self.provider = provider or GeminiProvider(settings)
        self._requests: dict[str, list[float]] = {}

    def status(self) -> AIStatus:
        configured = bool(self.settings.gemini_api_key)
        return AIStatus(
            configured=configured,
            provider=self.provider.name,
            model=getattr(self.provider, "model", self.settings.gemini_model),
            available=configured,
            reason=None if configured else "Gemini is not configured.",
        )

    def _enforce_limit(self, user_id: str) -> None:
        from time import time

        now = time()
        window = [ts for ts in self._requests.get(user_id, []) if now - ts < 86400]
        if len(window) >= self.settings.ai_daily_request_limit:
            raise AIUnavailable("AI daily limit reached. Try again later.")
        window.append(now)
        self._requests[user_id] = window

    def generate_text(self, *, user_id: str, prompt: str, system: str) -> AIResult:
        if not prompt.strip():
            raise AIUnavailable("A question is required.")
        if len(prompt) > self.settings.ai_max_input_chars:
            raise AIUnavailable("The request is too large.")
        self._enforce_limit(user_id)
        result = self.provider.generate(prompt=prompt, system=system, schema=None)
        logger.info(
            "ai.request",
            extra={
                "provider": result.provider,
                "model": result.model,
                "latency_ms": result.latency_ms,
                "total_tokens": result.usage.total_tokens,
            },
        )
        return result
