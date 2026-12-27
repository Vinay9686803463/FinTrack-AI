import re
import secrets
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AnyHttpUrl,
    EmailStr,
    Field,
    PositiveInt,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

PLACEHOLDER_SECRET_MARKERS = (
    "changeme",
    "change-me",
    "change_me",
    "replace-me",
    "replace_me",
    "your-secret",
    "your_secret",
    "example-secret",
    "example_secret",
    "placeholder",
    "dummy-secret",
    "test-secret",
    "todo",
)


def validate_origin(url: AnyHttpUrl) -> AnyHttpUrl:
    if (
        url.path != "/"
        or url.query is not None
        or url.fragment is not None
        or url.username
        or url.password
        or "*" in str(url)
    ):
        raise ValueError("Use an explicit HTTP(S) origin without paths or credentials")
    return url


Origin = Annotated[AnyHttpUrl, AfterValidator(validate_origin)]


def _secret_placeholder(label: str, secret: SecretStr | None, *, min_length: int = 0) -> None:
    if secret is None:
        return
    value = secret.get_secret_value()
    if min_length and len(value) < min_length:
        raise ValueError(f"{label} must be at least {min_length} characters")
    folded = value.casefold()
    if any(marker in folded for marker in PLACEHOLDER_SECRET_MARKERS):
        raise ValueError(f"{label} uses a placeholder value")
    if value and len(set(value)) < 4:
        raise ValueError(f"{label} is not sufficiently random")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_name: str = "FinTrack AI API"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    frontend_url: Origin = AnyHttpUrl("http://localhost:5174")
    backend_url: Origin = AnyHttpUrl("http://localhost:8001")
    cors_origins: list[Origin] | None = None
    trusted_proxies: list[IPv4Address | IPv6Address] = []

    database_url: SecretStr | None = None
    direct_database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    db_null_pool: bool = True
    db_echo: bool = False
    db_connect_timeout: int = Field(default=5, ge=2, le=60)
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = Field(default="fintrack-ai", min_length=1)
    jwt_audience: str = Field(default="fintrack-web", min_length=1)
    access_token_expire_minutes: PositiveInt = 15
    refresh_token_expire_days: PositiveInt = 7
    remember_me_expire_days: PositiveInt = 30
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: AnyHttpUrl | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str = Field(default="gemini-2.0-flash", min_length=1)
    gemini_timeout_seconds: int = Field(default=20, ge=5, le=120)
    gemini_max_retries: int = Field(default=2, ge=0, le=5)
    ai_daily_request_limit: PositiveInt = 50
    ai_max_input_chars: int = Field(default=12000, ge=500, le=50000)
    upstash_redis_rest_url: Origin | None = None
    upstash_redis_rest_token: SecretStr | None = None
    login_limit: PositiveInt = 5
    login_ip_limit: PositiveInt = 30
    register_ip_limit: PositiveInt = 5
    verify_ip_limit: PositiveInt = 30
    reset_ip_limit: PositiveInt = 30
    google_ip_limit: PositiveInt = 30
    recovery_limit: PositiveInt = 3
    recovery_ip_limit: PositiveInt = 15
    refresh_limit: PositiveInt = 30
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: EmailStr | None = None
    smtp_from_name: str = "FinTrack AI"
    receipt_storage_backend: Literal["local", "s3"] = "local"
    receipt_storage_dir: Path = Field(default=Path(__file__).resolve().parents[2] / ".receipts")
    receipt_s3_bucket: str | None = None
    receipt_s3_region: str = Field(default="auto", min_length=1)
    receipt_s3_endpoint_url: AnyHttpUrl | None = None
    receipt_s3_access_key_id: SecretStr | None = None
    receipt_s3_secret_access_key: SecretStr | None = None
    receipt_s3_prefix: str = "receipts/"
    receipt_s3_force_path_style: bool = True
    receipt_s3_connect_timeout: int = Field(default=5, ge=1, le=60)
    receipt_s3_read_timeout: int = Field(default=20, ge=2, le=120)
    cron_secret: SecretStr | None = None
    request_max_body_bytes: int = Field(default=6 * 1024 * 1024, ge=1024, le=12 * 1024 * 1024)

    @field_validator("receipt_s3_bucket")
    @classmethod
    def valid_bucket(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,62}", value):
            raise ValueError("Invalid receipt bucket name")
        return value

    @field_validator("receipt_s3_prefix")
    @classmethod
    def valid_prefix(cls, value: str) -> str:
        cleaned = value.strip("/")
        if (
            not cleaned
            or len(cleaned) > 200
            or ".." in cleaned
            or not all(c.isascii() and (c.isalnum() or c in "/._-") for c in cleaned)
        ):
            raise ValueError("Invalid receipt object prefix")
        return cleaned + "/"

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_callback(self) -> str:
        return f"{self.backend_url}api/v1/auth/google/callback"

    @property
    def signing_key(self) -> str:
        if not self.jwt_secret_key:
            raise ValueError("Signing key required")
        return self.jwt_secret_key.get_secret_value()

    def _check_database(self, secret: SecretStr, label: str, *, direct: bool) -> None:
        try:
            url = make_url(secret.get_secret_value())
        except Exception:
            raise ValueError(f"Invalid {label}") from None
        if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.database:
            raise ValueError(f"Invalid {label}")
        host = url.host or str(url.query.get("host") or "")
        if not host or host in {"localhost", "127.0.0.1", "::1"} or host.startswith("/"):
            raise ValueError(f"{label} must use a managed PostgreSQL host")
        if url.query.get("sslmode") == "disable":
            raise ValueError(f"{label} must require TLS")
        if direct and "-pooler." in host.lower():
            raise ValueError("Direct migration URL must not use a pooled host")
        if url.password:
            _secret_placeholder(f"{label} password", SecretStr(url.password))

    @model_validator(mode="after")
    def secure_configuration(self) -> Self:
        deployed = self.app_env in ("staging", "production")
        if not self.jwt_secret_key and not deployed:
            # A clean checkout can serve health probes before dev_secret is run.
            self.jwt_secret_key = SecretStr(secrets.token_urlsafe(64))
        jwt = self.signing_key
        if (
            len(jwt.encode()) < 32
            or len(set(jwt)) < 12
            or any(
                marker in jwt.casefold()
                for marker in (
                    *PLACEHOLDER_SECRET_MARKERS,
                    "your-secret",
                )
            )
        ):
            raise ValueError("Configure a strong random signing key")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("SameSite=None requires Secure")
        if self.google_redirect_uri and str(self.google_redirect_uri) != self.google_callback:
            raise ValueError("Google redirect must match the configured backend callback")
        if bool(self.upstash_redis_rest_url) != bool(self.upstash_redis_rest_token):
            raise ValueError("Both Upstash settings are required")
        if self.upstash_redis_rest_url and self.upstash_redis_rest_url.scheme != "https":
            raise ValueError("Upstash requires HTTPS")
        if self.smtp_host and (
            not self.smtp_from_email or bool(self.smtp_username) != bool(self.smtp_password)
        ):
            raise ValueError("Incomplete SMTP configuration")
        s3_fields = (
            self.receipt_s3_bucket,
            self.receipt_s3_access_key_id,
            self.receipt_s3_secret_access_key,
        )
        if self.receipt_storage_backend == "s3" and not all(s3_fields):
            raise ValueError("Receipt S3 storage requires bucket and credentials")
        if (
            self.receipt_storage_backend == "s3"
            and self.receipt_s3_endpoint_url
            and self.receipt_s3_endpoint_url.scheme != "https"
            and deployed
        ):
            raise ValueError("Receipt S3 endpoint requires HTTPS")
        if deployed:
            _secret_placeholder("JWT secret", self.jwt_secret_key)
            _secret_placeholder("Upstash token", self.upstash_redis_rest_token)
            _secret_placeholder("SMTP password", self.smtp_password)
            _secret_placeholder("Google client secret", self.google_client_secret)
            _secret_placeholder("Gemini API key", self.gemini_api_key)
            _secret_placeholder("Receipt storage access key", self.receipt_s3_access_key_id)
            _secret_placeholder("Receipt storage secret key", self.receipt_s3_secret_access_key)
            _secret_placeholder("Cron secret", self.cron_secret, min_length=32)
            if self.database_url:
                self._check_database(self.database_url, "DATABASE_URL", direct=False)
            if self.direct_database_url:
                self._check_database(self.direct_database_url, "DIRECT_DATABASE_URL", direct=True)
        if deployed and (
            self.debug
            or self.db_echo
            or not self.database_url
            or not self.direct_database_url
            or not self.cookie_secure
            or not self.upstash_redis_rest_token
            or not self.smtp_host
            or not self.smtp_username
            or not self.cron_secret
            or self.receipt_storage_backend != "s3"
            or self.backend_url.scheme != "https"
            or self.frontend_url.scheme != "https"
            or str(self.frontend_url).rstrip("/") not in self.allowed_origins
            or any(not origin.startswith("https://") for origin in self.allowed_origins)
            or self.access_token_expire_minutes > 15
            or self.refresh_token_expire_days > 7
            or self.remember_me_expire_days > 30
        ):
            raise ValueError("Unsafe deployment settings: check HTTPS, database, mail, Redis, storage and cron")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        if self.cors_origins is not None:
            return [str(origin).rstrip("/") for origin in self.cors_origins]
        origins = [str(self.frontend_url).rstrip("/")]
        if self.app_env == "development":
            origins.append("http://127.0.0.1:5174")
        return origins
