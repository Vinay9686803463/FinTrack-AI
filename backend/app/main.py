from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import SecretStr

from app import __version__
from app.api.v1.endpoints.health import health
from app.api.v1.router import router as v1_router
from app.core.config import Settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, logger
from app.core.rate_limit import RateLimiter
from app.db import Database
from app.db.local_cluster import LocalClusterError, ensure_cluster, resolve_development_urls
from app.middleware.request_log import log_request
from app.services.ai_service import AIService
from app.services.email_service import Mailer
from app.services.receipt_storage import LocalReceiptStorage


def configure_development_database(settings: Settings) -> bool:
    """Resolve canonical local URLs in development; never override explicit targets."""
    if settings.database_url or settings.direct_database_url:
        return False
    try:
        resolved = resolve_development_urls(settings, ensure_server=True)
    except LocalClusterError:
        logger.warning("db.local.unavailable")
        return False
    if resolved is None:
        return False
    app_url, owner_url = resolved
    settings.database_url = SecretStr(app_url.render_as_string(hide_password=False))
    settings.direct_database_url = SecretStr(owner_url.render_as_string(hide_password=False))
    return True


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info(
        "app.started",
        extra={
            "environment": app.state.settings.app_env,
            "database": "local" if app.state.local_database else "configured",
        },
    )
    try:
        yield
    finally:
        app.state.database.dispose()
        logger.info("app.stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(debug=settings.debug)
    local_database = configure_development_database(settings)
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="Personal finance management for FinTrack AI.",
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.state.settings = settings
    app.state.local_database = local_database

    def recover_local() -> bool:
        if not local_database:
            return False
        try:
            app_url, owner_url = ensure_cluster()
        except LocalClusterError:
            logger.warning("db.local.recovery_failed")
            return False
        settings.database_url = SecretStr(app_url.render_as_string(hide_password=False))
        settings.direct_database_url = SecretStr(owner_url.render_as_string(hide_password=False))
        app.state.database.dispose()
        logger.info("db.local.recovered")
        return True

    app.state.database = Database(settings, recovery=recover_local)
    app.state.limiter = RateLimiter(settings)
    app.state.mail = Mailer(settings)
    app.state.receipts = LocalReceiptStorage(settings.receipt_storage_dir)
    app.state.ai = AIService(settings)
    app.middleware("http")(log_request)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "PATCH", "PUT"],
        allow_headers=["Content-Type", "Authorization", "X-FinTrack-CSRF"],
        expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
    )
    register_exception_handlers(app)
    app.add_api_route("/", health, methods=["GET"], name="root", tags=["Health"])
    app.add_api_route("/api/health", health, methods=["GET"], tags=["Health"])
    app.include_router(v1_router, prefix="/api")
    return app


app = create_app()
