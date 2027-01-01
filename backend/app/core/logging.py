import logging
import re
import sys

from psycopg import Error as PsycopgError
from pythonjsonlogger.json import JsonFormatter
from sqlalchemy.exc import StatementError
from starlette.types import Scope

logger = logging.getLogger("fintrack")

_SENSITIVE_KEY_MARKERS = (
    "password",
    "passwd",
    "secret",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "x-fintrack-tab",
    "tab_key",
    "credential",
    "signature",
    "private_key",
    "database_url",
    "dsn",
    "email",
)
_TOKEN_COUNT_KEYS = {"prompt_tokens", "response_tokens", "total_tokens"}
_BEARER = re.compile(r"(?i)\bBearer\s+\S+")
_URL_CREDENTIALS = re.compile(r"([a-z][a-z0-9+.-]*://)([^/\s:@]+):([^/\s@]+)@", re.I)
_QUERY_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|code|state|signature)=([^&\s]+)"
)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_AUTH_RELATIONS = ("users", "user_settings", "refresh_tokens", "audit_logs", "system_settings")


def route_template(scope: Scope) -> str | None:
    # Included FastAPI routers keep the prefixed template separate from the leaf route.
    effective = scope.get("fastapi", {}).get("effective_route_context")
    return getattr(effective, "path", None) or getattr(scope.get("route"), "path", None)


def _missing_relation(driver: object) -> str | None:
    """Return only a constant from the auth schema, never driver-provided text."""
    diag = getattr(driver, "diag", None)
    table = getattr(diag, "table_name", None)
    if table is not None:
        if not isinstance(table, str):
            return None
        return next((name for name in _AUTH_RELATIONS if table == name), None)

    # PostgreSQL often omits table_name for 42P01 at parse time. Match the
    # complete primary diagnostic; never format the exception or inspect SQL.
    primary = getattr(diag, "message_primary", None)
    if not isinstance(primary, str):
        return None
    for name in _AUTH_RELATIONS:
        if primary in (
            f'relation "{name}" does not exist',
            f'relation "public.{name}" does not exist',
        ):
            return name
    return None


def exception_fields(exc: Exception) -> dict[str, str]:
    """Allowlist diagnostics without formatting exceptions, SQL or bound parameters."""
    fields = {"exception_type": type(exc).__name__}
    if isinstance(exc, StatementError):
        driver = exc.orig
    elif isinstance(exc, PsycopgError):
        driver = exc
    else:
        return fields
    state = getattr(driver, "sqlstate", None)
    if state is None:
        state = getattr(driver, "pgcode", None)
    if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state):
        fields["sqlstate"] = state
        if state == "42P01" and (relation := _missing_relation(driver)):
            fields["relation"] = relation
    return fields


def _scrub_text(value: str) -> str:
    value = _BEARER.sub("Bearer [REDACTED]", value)
    value = _URL_CREDENTIALS.sub(r"\1[REDACTED]@", value)
    value = _QUERY_SECRET.sub(r"\1=[REDACTED]", value)
    return _EMAIL.sub("[REDACTED_EMAIL]", value)


def _sanitize(key: str, value):
    lowered = key.casefold()
    if lowered not in _TOKEN_COUNT_KEYS and (
        any(marker in lowered for marker in _SENSITIVE_KEY_MARKERS) or lowered == "token"
    ):
        return "[REDACTED]"
    if isinstance(value, str):
        return _scrub_text(value)
    if isinstance(value, dict):
        return {str(k): _sanitize(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(key, item) for item in value]
    return value


class RedactingJsonFormatter(JsonFormatter):
    """Structured one-line JSON logs with defense-in-depth secret scrubbing."""

    def add_fields(self, log_record, record, message_dict):
        super().add_fields(log_record, record, message_dict)
        for key in list(log_record):
            log_record[key] = _sanitize(str(key), log_record[key])


def configure_logging(*, debug: bool) -> None:
    # Uvicorn access logs and HTTP client debug traces may contain callback queries.
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("httpx", "httpcore", "upstash_redis", "boto3", "botocore", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            RedactingJsonFormatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        logger.addHandler(handler)
