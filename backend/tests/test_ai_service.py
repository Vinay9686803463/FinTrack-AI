import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.services.ai_service import AIService, AIUnavailable, MockAIProvider


def test_ai_status_unconfigured():
    svc = AIService(Settings(_env_file=None, app_env="test"))
    status = svc.status()
    assert status.configured is False
    assert status.available is False


def test_ai_generate_uses_mock_provider():
    svc = AIService(
        Settings(_env_file=None, app_env="test", gemini_api_key=SecretStr("test-key")),
        provider=MockAIProvider(text="hello"),
    )
    result = svc.generate_text(user_id="u1", prompt="Summarize", system="system")
    assert result.text == "hello"
    assert result.provider == "mock"


def test_ai_rejects_empty_and_large_input():
    svc = AIService(Settings(_env_file=None, app_env="test"), provider=MockAIProvider())
    with pytest.raises(AIUnavailable):
        svc.generate_text(user_id="u1", prompt="   ", system="s")
    with pytest.raises(AIUnavailable):
        svc.generate_text(user_id="u1", prompt="x" * 20000, system="s")


def test_ai_daily_limit_enforced():
    svc = AIService(
        Settings(_env_file=None, app_env="test", ai_daily_request_limit=1),
        provider=MockAIProvider(),
    )
    svc.generate_text(user_id="u1", prompt="ok", system="s")
    with pytest.raises(AIUnavailable):
        svc.generate_text(user_id="u1", prompt="again", system="s")
