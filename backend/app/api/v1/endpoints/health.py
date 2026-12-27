from fastapi import APIRouter, Request, Response

from app.db.health import is_connected
from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health(request: Request) -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse(service=request.app.title, version=request.app.version)


@router.get("/health/ready", responses={503: {"description": "Service not ready"}})
def readiness(request: Request, response: Response) -> dict[str, object]:
    """Minimal readiness probe: liveness plus database reachability only."""
    connected = is_connected(request.app.state.database)
    response.status_code = 200 if connected else 503
    return {
        "status": "ready" if connected else "not_ready",
        "checks": {"database": "up" if connected else "down"},
    }


@router.get("/health/database", responses={503: {"description": "Database unavailable"}})
def database_health(request: Request, response: Response) -> dict[str, str]:
    if is_connected(request.app.state.database):
        return {"status": "healthy", "database": "connected"}
    response.status_code = 503
    return {"status": "unhealthy", "database": "disconnected"}
