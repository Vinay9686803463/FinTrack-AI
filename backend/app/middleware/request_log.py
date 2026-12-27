from time import perf_counter
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from app.core.exceptions import unexpected_error
from app.core.logging import logger

_PAYLOAD_TOO_LARGE = (
    b'{"error":{"code":"payload_too_large","message":"Request body is too large."}}'
)


class RequestBodyLimitMiddleware:
    """Reject oversized request bodies before routing or buffering.

    Valid Content-Length headers are checked immediately. Chunked or lengthless
    POST/PUT/PATCH bodies are buffered only up to the configured bound and then
    replayed to the application, closing the bypass gap in header-only checks.
    """

    def __init__(self, app, *, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(_PAYLOAD_TOO_LARGE)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": _PAYLOAD_TOO_LARGE})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                length = int(raw_length.decode("ascii"))
            except (UnicodeDecodeError, ValueError):
                length = None
            if length is not None and length > self.max_bytes:
                await self._reject(send)
                return
            if length is not None:
                await self.app(scope, receive, send)
                return
        method = scope.get("method", "GET").upper()
        if method not in {"POST", "PUT", "PATCH"} and b"transfer-encoding" not in headers:
            await self.app(scope, receive, send)
            return
        messages = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            total += len(body)
            if total > self.max_bytes:
                await self._reject(send)
                return
            messages.append(message)
            if not message.get("more_body", False):
                break
        iterator = iter(messages)

        async def replay():
            try:
                return next(iterator)
            except StopIteration:
                return {"type": "http.disconnect"}

        await self.app(scope, replay, send)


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
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        if request.app.state.settings.app_env in ("staging", "production"):
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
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
