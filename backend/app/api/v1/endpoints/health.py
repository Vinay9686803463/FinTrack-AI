from fastapi import APIRouter, Request

from app.schemas.health import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health(request: Request) -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse(service=request.app.title, version=request.app.version)
