import os

import pytest

from app.core.config import Settings


def _base(**overrides):
    data = dict(
        app_env="production",
        debug=False,
        db_echo=False,
        frontend_url="https://preview.example.com",
        backend_url="https://preview.example.com",
        cors_origins=["https://preview.example.com"],
        cookie_secure=True,
        database_url="postgresql+psycopg://user:StrongRandomPass_1234567890abcdef@db.example.com:5432/fintrack_preview?sslmode=require",
        direct_database_url="postgresql+psycopg://user:StrongRandomPass_1234567890abcdef@db.example.com:5432/fintrack_preview?sslmode=require",
        jwt_secret_key="A" * 32 + "bcdefghijklmnopqrstuvwxyz1234567890",
        preview_safe_mode=True,
    )
    data.update(overrides)
    return data


def test_preview_safe_mode_requires_vercel_preview(monkeypatch):
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    with pytest.raises(ValueError, match="PREVIEW_SAFE_MODE requires Vercel preview environment"):
        Settings(**_base())


def test_preview_safe_mode_disables_production_integrations(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    s = Settings(
        **_base(
            upstash_redis_rest_url="https://redis.example.com",
            upstash_redis_rest_token="token",
            smtp_host="smtp.example.com",
            smtp_username="u",
            smtp_password="p",
            smtp_from_email="noreply@example.com",
            google_client_id="id",
            google_client_secret="secret",
            google_redirect_uri="https://preview.example.com/api/v1/auth/google/callback",
            gemini_api_key="gem",
            cron_secret="x" * 32,
            receipt_storage_backend="s3",
            receipt_s3_bucket="bucket",
            receipt_s3_access_key_id="ak",
            receipt_s3_secret_access_key="sk",
        )
    )
    assert s.preview_safe_mode is True
    assert s.upstash_redis_rest_url is None
    assert s.upstash_redis_rest_token is None
    assert s.smtp_host is None
    assert s.google_client_id is None
    assert s.google_client_secret is None
    assert s.gemini_api_key is None
    assert s.cron_secret is None
    assert s.receipt_storage_backend == "local"
    assert s.receipt_s3_bucket is None


def test_production_mode_still_requires_integrations(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(ValueError, match="Unsafe deployment settings"):
        Settings(**_base(preview_safe_mode=False))
