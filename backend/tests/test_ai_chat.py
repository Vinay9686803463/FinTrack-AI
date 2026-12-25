import pytest

from app.services.ai_service import AIService, AIUnavailable, MockAIProvider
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


async def test_ai_chat_conversation_is_owner_scoped(app, engine):
    h.account(engine)
    h.account(engine, email="other@example.com")
    async with h.client(app) as owner, h.client(app) as other:
        await h.login(owner)
        await h.login(other, email="other@example.com")
        await owner.post("ai/consent", json={"granted": True})
        chat = await owner.post("ai/chat", json={"message": "hello"})
        assert chat.status_code == 200
        convo_id = chat.json()["conversation"]["id"]
        forbidden = await other.get(f"ai/conversations/{convo_id}/messages")
        assert forbidden.status_code == 404
        deleted = await other.delete(f"ai/conversations/{convo_id}")
        assert deleted.status_code == 404


async def test_ai_chat_provider_failure_returns_503(engine):
    app = h.test_app(engine)
    app.state.ai = AIService(
        app.state.settings, provider=MockAIProvider(fail=AIUnavailable("down"))
    )
    try:
        h.account(engine, email="fail@example.com")
        async with h.client(app) as c:
            await h.login(c, email="fail@example.com")
            await c.post("ai/consent", json={"granted": True})
            chat = await c.post("ai/chat", json={"message": "hello"})
            assert chat.status_code == 503
            assert chat.json()["error"]["message"] == "down"
    finally:
        app.state.database.dispose()


async def test_ai_conversation_rename_and_get(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        convo = await c.post("ai/conversations", json={"title": "Budget chat"})
        assert convo.status_code == 201
        cid = convo.json()["id"]
        renamed = await c.patch(f"ai/conversations/{cid}", json={"title": "Renamed"})
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Renamed"
        got = await c.get(f"ai/conversations/{cid}")
        assert got.status_code == 200
        assert got.json()["title"] == "Renamed"
