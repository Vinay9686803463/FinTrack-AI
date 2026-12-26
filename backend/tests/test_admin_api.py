import pytest
from sqlalchemy.orm import Session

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


async def test_admin_overview_requires_admin_role(app, engine):
    h.account(engine)
    async with h.client(app) as client:
        await h.login(client)
        denied = await client.get("admin/overview")
        assert denied.status_code == 403

    with Session(engine) as db, db.begin():
        user = h.get_user(db)
        user.role = "ADMIN"

    async with h.client(app) as client:
        await h.login(client)
        ok = await client.get("admin/overview")
        assert ok.status_code == 200
        body = ok.json()
        assert body["users"]["total"] >= 1
        assert body["privacy"].startswith("Aggregates only")
        assert "transactions" not in str(body).lower()


async def test_publish_preferences_and_audit(app, engine):
    from uuid import uuid4

    h.account(engine, role="ADMIN")
    h.account(engine, email="reader2@example.com")
    h.account(engine, email="quiet@example.com")
    path = f"admin/announcements/{uuid4()}"
    message = {"title": "Update", "message": "Service window on Saturday."}
    async with h.client(app) as admin, h.client(app) as reader, h.client(app) as quiet:
        await h.login(admin)
        await h.login(reader, email="reader2@example.com")
        await h.login(quiet, email="quiet@example.com")
        assert (
            await quiet.put("notifications/preferences", json={"in_app_enabled": False})
        ).is_success
        assert (await reader.post(path, json=message)).status_code == 403
        assert (await reader.put("admin/registration", json={"enabled": False})).status_code == 403
        assert (await admin.post(path, json=dict(message, title=" "))).status_code == 422
        created = await admin.post(path, json=message)
        assert created.status_code == 201, created.text
        assert (await admin.post(path, json=message)).json()["replayed"]
        assert (await admin.post(path, json=dict(message, title="Changed"))).status_code == 409
        assert (await quiet.get("notifications")).json()["total"] == 0
        inbox = (await reader.get("notifications?kind=SYSTEM")).json()
        assert inbox["unread_count"] == 1 and inbox["items"][0]["title"] == "Update"
        assert (await reader.post(path + "/withdraw")).status_code == 403
        assert (await admin.post(path + "/withdraw")).is_success
        assert (await reader.get("notifications")).json()["total"] == 0
        result = (await admin.get("admin/overview")).json()
        assert len(result["registrations"]) == 7 and result["users"]["total"] == 3
        assert "reader2@example.com" not in str(result)
        assert [a["action"] for a in result["audit"]] == ["ARCHIVE", "CREATE"]
        assert not result["announcements"][0]["is_active"]
        assert not app.state.mail.outbox


async def test_registration_policy_and_existing_sessions(app, engine):
    h.account(engine, role="ADMIN")
    async with h.client(app) as admin, h.client(app) as guest:
        await h.login(admin)
        assert (await admin.put("admin/registration", json={"enabled": "true"})).status_code == 422
        assert (await admin.put("admin/registration", json={"enabled": False})).is_success
        payload = h.REGISTRATION | {"email": "newmember@example.com"}
        assert (await guest.post("auth/register", json=payload)).status_code == 403
        assert not app.state.mail.outbox
        assert (await admin.put("admin/registration", json={"enabled": True})).is_success
        assert (await guest.post("auth/register", json=payload)).status_code == 202
        assert len(app.state.mail.outbox) == 1
        assert "email" in app.state.mail.outbox[0]["Subject"].lower()
