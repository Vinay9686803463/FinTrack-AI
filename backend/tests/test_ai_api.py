import pytest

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


async def test_ai_consent_is_isolated_between_accounts(app, engine):
    h.account(engine, email="consent-owner@example.com")
    h.account(engine, email="consent-other@example.com")
    async with h.client(app) as owner, h.client(app) as other:
        await h.login(owner, email="consent-owner@example.com")
        await h.login(other, email="consent-other@example.com")

        granted = await owner.post("ai/consent", json={"granted": True})
        owner_status = await owner.get("ai/status")
        other_status = await other.get("ai/status")

        assert granted.status_code == 200
        assert owner_status.json()["consent_granted"] is True
        assert other_status.json()["consent_granted"] is False
