from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, AnyHttpUrl, Field, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    cors_origins: list[Origin] | None = None

    database_url: SecretStr | None = None
    direct_database_url: SecretStr | None = None
    test_database_url: SecretStr | None = None
    db_null_pool: bool = True
    db_echo: bool = False
    db_connect_timeout: int = Field(default=5, ge=2, le=60)
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: PositiveInt = 15
    refresh_token_expire_days: PositiveInt = 7
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    upstash_redis_rest_url: AnyHttpUrl | None = None
    upstash_redis_rest_token: SecretStr | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None

    @property
    def allowed_origins(self) -> list[str]:
        if self.cors_origins is not None:
            return [str(origin).rstrip("/") for origin in self.cors_origins]
        origins = [str(self.frontend_url).rstrip("/")]
        if self.app_env == "development":
            origins.append("http://127.0.0.1:5174")
        return origins
