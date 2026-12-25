import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import Settings
from app.models import AIUsageDaily, User, UserSettings
from app.services.ai_service import AIService, AIUnavailable, MockAIProvider


def mk_user(db, email="ai@example.com"):
    user = User(email=email, full_name="AI User", is_active=True, is_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_ai_status_unconfigured(db):
    user = mk_user(db)
    svc = AIService(Settings(_env_file=None, app_env="test"))
    status = svc.status(db, user.id)
    assert status.configured is False
    assert status.available is False
    assert status.consent_granted is False


def test_ai_generate_uses_mock_provider_and_records_usage(db):
    user = mk_user(db)
    svc = AIService(
        Settings(_env_file=None, app_env="test", gemini_api_key=SecretStr("test-key")),
        provider=MockAIProvider(text="hello"),
    )
    svc.set_consent(db, user.id, granted=True)
    result = svc.generate_text(
        db=db, user_id=user.id, prompt="Summarize", system="system", consented=True
    )
    assert result.text == "hello"
    row = db.scalar(select(AIUsageDaily).where(AIUsageDaily.user_id == user.id))
    assert row is not None and row.request_count == 1


def test_ai_requires_consent(db):
    user = mk_user(db, "noconsent@example.com")
    svc = AIService(Settings(_env_file=None, app_env="test"), provider=MockAIProvider())
    with pytest.raises(AIUnavailable):
        svc.generate_text(db=db, user_id=user.id, prompt="hi", system="s", consented=False)


def test_ai_rejects_empty_and_large_input(db):
    user = mk_user(db, "size@example.com")
    svc = AIService(Settings(_env_file=None, app_env="test"), provider=MockAIProvider())
    with pytest.raises(AIUnavailable):
        svc.generate_text(db=db, user_id=user.id, prompt="   ", system="s", consented=True)
    with pytest.raises(AIUnavailable):
        svc.generate_text(
            db=db, user_id=user.id, prompt="x" * 20000, system="s", consented=True
        )


def test_ai_daily_limit_enforced_atomically(db):
    user = mk_user(db, "limit@example.com")
    svc = AIService(
        Settings(_env_file=None, app_env="test", ai_daily_request_limit=1),
        provider=MockAIProvider(),
    )
    svc.generate_text(db=db, user_id=user.id, prompt="ok", system="s", consented=True)
    with pytest.raises(AIUnavailable):
        svc.generate_text(db=db, user_id=user.id, prompt="again", system="s", consented=True)


def test_ai_consent_revocation(db):
    user = mk_user(db, "revoke@example.com")
    svc = AIService(Settings(_env_file=None, app_env="test"), provider=MockAIProvider())
    svc.set_consent(db, user.id, granted=True)
    svc.set_consent(db, user.id, granted=False)
    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == user.id))
    assert settings.ai_enabled is False
    assert settings.ai_data_consent_at is None
