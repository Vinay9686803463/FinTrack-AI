from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from app.core.exceptions import unexpected_error
from app.core.logging import logger


async def log_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
    request.state.request_id = uuid4().hex
    start = perf_counter()
    status = 500
    try:
        try:
            if (
                request.method == "POST"
                and request.url.path.rstrip("/") == "/api/v1/imports/preview"
                and (
                    not request.headers.get("content-length", "").isdigit()
                    or int(request.headers["content-length"]) > 600 * 1024
                )
            ):
                response = JSONResponse(
                    {"error": {"message": "Use a CSV up to 512 KiB."}}, status_code=413
                )
            else:
                response = await call_next(request)
        except Exception as exc:
            response = unexpected_error(request, exc)
        status = response.status_code
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/v1/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        if request.app.state.settings.app_env in ("staging", "production"):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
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
