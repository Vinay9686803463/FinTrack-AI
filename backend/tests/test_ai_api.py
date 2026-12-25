import pytest
from httpx import ASGITransport, AsyncClient

from tests import auth_helpers as h

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine)
    yield app
    app.state.database.dispose()


async def test_ai_status_and_consent_endpoints(app, engine):
    h.account(engine)
    async with h.client(app) as c:
        await h.login(c)
        status = await c.get("ai/status")
        assert status.status_code == 200
        body = status.json()
        assert body["configured"] is False
        assert body["consent_granted"] is False

        consent = await c.post("ai/consent", json={"granted": True})
        assert consent.status_code == 200
        assert consent.json()["consent_granted"] is True

        revoked = await c.post("ai/consent", json={"granted": False})
        assert revoked.status_code == 200
        assert revoked.json()["consent_granted"] is False

        usage = await c.get("ai/usage")
        assert usage.status_code == 200
        assert usage.json()["request_count"] == 0
