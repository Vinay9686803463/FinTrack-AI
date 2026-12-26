import pytest
from sqlalchemy.orm import Session

from app.models import User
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
