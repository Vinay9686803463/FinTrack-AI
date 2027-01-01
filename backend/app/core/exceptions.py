from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.logging import exception_fields, logger, route_template
from app.repositories.finance_repository import FinanceError
from app.repositories.ownership import ResourceNotFound
from app.services.token_service import clear_cookie, current_cookie


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        response = JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": "http_error", "message": exc.detail}},
            headers=exc.headers,
        )
        if exc.status_code == 401 and request.url.path == "/api/v1/auth/refresh":
            if name := current_cookie(request):
                clear_cookie(response, request.app.state.settings, name)
        return response

    @app.exception_handler(ResourceNotFound)
    async def not_found(_: Request, exc: ResourceNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": str(exc) or "Resource not found"}},
        )

    @app.exception_handler(FinanceError)
    async def finance_error(_: Request, exc: FinanceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": str(exc)}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Input values can include passwords or financial information.
        fields = [
            {
                "location": e["loc"][:2] if e["type"] != "extra_forbidden" else ["body"],
                "type": e["type"],
            }
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed",
                    "fields": fields,
                }
            },
        )


def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Handle errors inside the request middleware so the server doesn't log a
    # full exception containing database or provider response details.
    logger.error(
        "http.unexpected_error",
        extra={
            "request_id": request.state.request_id,
            "route": route_template(request.scope),
            **exception_fields(exc),
        },
    )
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "internal_error", "message": "Internal server error"}},
    )
