import pytest

from app.services.ai_service import AIService, MockAIProvider
from tests import auth_helpers as h

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine)
    app.state.ai = AIService(
        app.state.settings,
        provider=MockAIProvider(text="You spent more on food. Suggestion: set a limit."),
    )
    yield app
    app.state.database.dispose()


async def test_ai_chat_requires_consent_then_works(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        r = await c.post("ai/chat", json={"message": "How much did I spend?"})
        assert r.status_code == 403
        ok = await c.post("ai/consent", json={"granted": True})
        assert ok.status_code == 200
        chat = await c.post("ai/chat", json={"message": "How much did I spend?"})
        assert chat.status_code == 200
        body = chat.json()
        assert body["assistant_message"]["role"] == "ASSISTANT"
        convo_id = body["conversation"]["id"]
        msgs = await c.get(f"ai/conversations/{convo_id}/messages")
        assert msgs.status_code == 200
        assert len(msgs.json()) == 2
