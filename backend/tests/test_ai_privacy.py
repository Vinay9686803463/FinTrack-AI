"""Offline service checks. Only the PostgreSQL suite exercises row locking."""

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import AIUsageDaily, UserSettings
from app.services.ai_service import AIService, AIUnavailable, MockAIProvider


@pytest.fixture
def usage_db():
    engine = create_engine("sqlite://")
    try:
        for model in (UserSettings, AIUsageDaily):
            model.__table__.create(engine)
        with Session(engine, expire_on_commit=False) as session:
            yield session
    finally:
        engine.dispose()


def service(**options):
    return AIService(
        Settings(_env_file=None, app_env="test", ai_daily_request_limit=1),
        provider=MockAIProvider(**options),
    )


def send(ai, db, uid):
    return ai.generate_text(
        db=db, user_id=uid, prompt="private-question", system="test", consented=True
    )


def test_revoked_consent_beats_stale_session_and_caller_flag(usage_db):
    ai = service()
    owner = uuid4()
    ai.set_consent(usage_db, owner, granted=True)
    cached = usage_db.query(UserSettings).one()
    with Session(usage_db.get_bind()) as second:
        ai.set_consent(second, owner, granted=False)
    assert cached.ai_enabled
    with pytest.raises(AIUnavailable, match="consent"):
        send(ai, usage_db, owner)
    assert ai.usage_summary(usage_db, owner).request_count == 0


def test_midnight_response_credits_original_day(usage_db, monkeypatch):
    ai = service()
    uid = uuid4()
    ai.set_consent(usage_db, uid, granted=True)
    first, second = date(2026, 12, 31), date(2027, 1, 1)
    day = first
    monkeypatch.setattr(ai, "_today", lambda: day)
    generate = ai.provider.generate

    def cross_midnight(**kwargs):
        nonlocal day
        day = second
        return generate(**kwargs)

    monkeypatch.setattr(ai.provider, "generate", cross_midnight)
    send(ai, usage_db, uid)
    assert ai.usage_summary(usage_db, uid).request_count == 0
    original = usage_db.query(AIUsageDaily).one()
    assert original.usage_date == first
    assert (original.prompt_tokens, original.response_tokens) == (1, 1)
    send(ai, usage_db, uid)
    assert ai.usage_summary(usage_db, uid).request_count == 1


@pytest.mark.parametrize(
    "options",
    [
        {"fail": TimeoutError("private-provider-marker")},
        {"fail": AIUnavailable("private-provider-marker")},
        {"text": "   "},
    ],
)
def test_provider_errors_are_private_and_charge_only_caller(usage_db, caplog, options):
    ai = service(**options)
    owner, other = uuid4(), uuid4()
    ai.set_consent(usage_db, owner, granted=True)
    ai.set_consent(usage_db, other, granted=True)
    with pytest.raises(AIUnavailable) as failure:
        send(ai, usage_db, owner)
    for secret in ("private-provider-marker", "private-question"):
        assert secret not in str(failure.value)
        assert secret not in caplog.text
    assert ai.usage_summary(usage_db, owner).request_count == 1
    assert ai.usage_summary(usage_db, other).request_count == 0
    with pytest.raises(AIUnavailable, match="daily limit"):
        send(ai, usage_db, owner)


@pytest.mark.parametrize(("use_ai", "code"), [(False, 400), (True, 503)])
def test_non_test_api_never_uses_injected_sample_extractor(use_ai, code):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.api.v1.endpoints.receipts import extract_receipt
    from app.services.receipt_extraction import MockReceiptExtractionProvider

    state = SimpleNamespace(
        receipt_extractor=MockReceiptExtractionProvider(),
        settings=SimpleNamespace(app_env="production"),
    )
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    with pytest.raises(HTTPException) as rejected:
        extract_receipt(uuid4(), request, None, None, use_ai=use_ai)
    assert rejected.value.status_code == code
