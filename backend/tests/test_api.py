from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio
ORIGIN = "http://localhost:5174"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    settings = Settings(
        _env_file=None, app_env="test", app_name="FinTrack AI API", cors_origins=[ORIGIN]
    )
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.mark.parametrize("path", ["/", "/api/health", "/api/v1/health"])
async def test_health(client: AsyncClient, path: str) -> None:
    response = await client.get(path)
    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "service": "FinTrack AI API",
        "version": "1.0.0",
    }
    assert response.headers["x-request-id"]


async def test_cors_allows_only_configured_origins(client: AsyncClient) -> None:
    allowed = await client.get("/api/v1/health", headers={"Origin": ORIGIN})
    denied = await client.get("/api/v1/health", headers={"Origin": "https://other.example"})
    assert allowed.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-origin" not in denied.headers


async def test_method_error_preserves_allow_header(client: AsyncClient) -> None:
    response = await client.post("/api/v1/health")
    assert response.status_code == 405
    assert "GET" in response.headers["allow"]
    assert response.json()["error"]["code"] == "http_error"
