from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response
from starlette.middleware.base import RequestResponseEndpoint

from app.core.logging import logger


async def log_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
    request.state.request_id = uuid4().hex
    start = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request.state.request_id
        return response
    finally:
        # Record the route template, never query strings, identifiers, headers or bodies.
        logger.info(
            "http.request",
            extra={
                "request_id": request.state.request_id,
                "method": request.method,
                "route": getattr(request.scope.get("route"), "path", None),
                "status": status,
                "duration_ms": round((perf_counter() - start) * 1000, 2),
            },
        )
