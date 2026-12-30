import logging
import re
import sys

from pythonjsonlogger.json import JsonFormatter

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
