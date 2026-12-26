"""Gemini-backed AI infrastructure.

No financial data is sent unless the caller has already obtained consent and
passed only the minimum owner-scoped context required. All provider errors are
sanitized before reaching API responses/logs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from time import perf_counter
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import logger
from app.models import AIUsageDaily, UserSettings
from app.schemas.ai import AIResult, AIStatus, AIUsage, AIUsageSummary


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
            usage=AIUsage(prompt_tokens=1, response_tokens=1, total_tokens=2),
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

        try:
            client = genai.Client(
                api_key=self.settings.gemini_api_key.get_secret_value(),
                http_options={"timeout": self.settings.gemini_timeout_seconds * 1000},
            )
        except Exception:
            raise AIUnavailable("AI provider is unavailable.") from None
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
                result = AIResult(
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
                if schema is not None:
                    schema.model_validate_json(result.text)
                return result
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


def _settings(db: Session, user_id: UUID) -> UserSettings:
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user_id))
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        db.flush()
    return settings


class AIService:
    def __init__(self, settings: Settings, provider: AIProvider | None = None):
        self.settings = settings
        self.provider = provider or GeminiProvider(settings)

    def _today(self) -> date:
        return datetime.now(UTC).date()

    def _usage_row(self, db: Session, user_id: UUID, day: date) -> AIUsageDaily | None:
        return db.scalar(
            select(AIUsageDaily).where(
                AIUsageDaily.user_id == user_id, AIUsageDaily.usage_date == day
            )
        )

    def status(self, db: Session, user_id: UUID) -> AIStatus:
        configured = bool(self.settings.gemini_api_key)
        prefs = _settings(db, user_id)
        used = self._usage_row(db, user_id, self._today())
        used_today = used.request_count if used else 0
        limit = self.settings.ai_daily_request_limit
        return AIStatus(
            configured=configured,
            receipt_demo=self.settings.app_env == "test" and self.provider.name == "mock",
            provider=self.provider.name,
            model=getattr(self.provider, "model", self.settings.gemini_model),
            available=configured,
            reason=None if configured else "Gemini is not configured.",
            consent_required=True,
            consent_granted=bool(prefs.ai_enabled and prefs.ai_data_consent_at),
            consented_at=prefs.ai_data_consent_at,
            daily_limit=limit,
            used_today=used_today,
            remaining_today=max(limit - used_today, 0),
        )

    def set_consent(self, db: Session, user_id: UUID, *, granted: bool) -> AIStatus:
        prefs = _settings(db, user_id)
        prefs.ai_enabled = granted
        prefs.ai_data_consent_at = datetime.now(UTC) if granted else None
        db.commit()
        db.refresh(prefs)
        return self.status(db, user_id)

    def reserve_quota(self, db: Session, user_id: UUID) -> date:
        # Re-read the persisted flags, even if a prior status read populated the
        # identity map. Serialize admission with revocation, never network I/O.
        allowed = db.scalar(
            select(UserSettings.ai_enabled)
            .where(UserSettings.user_id == user_id, UserSettings.ai_data_consent_at.is_not(None))
            .with_for_update()
        )
        if not allowed:
            raise AIUnavailable("AI data consent is required.")
        limit = self.settings.ai_daily_request_limit
        usage_date = self._today()
        stmt = (
            insert(AIUsageDaily)
            .values(
                user_id=user_id,
                usage_date=usage_date,
                request_count=1,
                prompt_tokens=0,
                response_tokens=0,
            )
            .on_conflict_do_update(
                index_elements=[AIUsageDaily.user_id, AIUsageDaily.usage_date],
                set_={"request_count": AIUsageDaily.request_count + 1},
                where=AIUsageDaily.request_count < limit,
            )
            .returning(AIUsageDaily.request_count)
        )
        count = db.scalar(stmt)
        if count is None:
            db.rollback()
            raise AIUnavailable("AI daily limit reached. Try again later.")
        return usage_date

    def record_usage(
        self, db: Session, user_id: UUID, usage: AIUsage, *, usage_date: date | None = None
    ) -> None:
        db.execute(
            update(AIUsageDaily)
            .where(
                AIUsageDaily.user_id == user_id,
                AIUsageDaily.usage_date == (usage_date or self._today()),
            )
            .values(
                prompt_tokens=AIUsageDaily.prompt_tokens + (usage.prompt_tokens or 0),
                response_tokens=AIUsageDaily.response_tokens + (usage.response_tokens or 0),
            )
        )
        db.commit()

    def usage_summary(self, db: Session, user_id: UUID) -> AIUsageSummary:
        day = self._today()
        row = self._usage_row(db, user_id, day)
        today = day.isoformat()
        if row is None:
            return AIUsageSummary(
                usage_date=today, request_count=0, prompt_tokens=0, response_tokens=0
            )
        return AIUsageSummary(
            usage_date=today,
            request_count=row.request_count,
            prompt_tokens=row.prompt_tokens,
            response_tokens=row.response_tokens,
        )

    def generate_text(
        self, *, db: Session, user_id: UUID, prompt: str, system: str, consented: bool
    ) -> AIResult:
        if not consented:
            raise AIUnavailable("AI data consent is required before using the assistant.")
        if not prompt.strip():
            raise AIUnavailable("A question is required.")
        if len(prompt) > self.settings.ai_max_input_chars:
            raise AIUnavailable("The request is too large.")
        if isinstance(self.provider, GeminiProvider) and not self.settings.gemini_api_key:
            raise AIUnavailable("AI provider is unavailable.")
        usage_date = self.reserve_quota(db, user_id)
        db.commit()  # persist quota reservation before external call
        try:
            result = self.provider.generate(prompt=prompt, system=system, schema=None)
        except Exception:
            # Adapter exceptions can contain request or response bodies.
            raise AIUnavailable("AI assistant is temporarily unavailable.") from None
        if not result.text.strip():
            raise AIUnavailable("AI assistant returned an empty response.")
        self.record_usage(db, user_id, result.usage, usage_date=usage_date)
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
