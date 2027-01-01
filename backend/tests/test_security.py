import json
import logging
from io import StringIO
from secrets import token_urlsafe
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from alembic import command
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.logging import RedactingJsonFormatter, exception_fields, logger
from app.core.rate_limit import RateLimiter
from app.core.security import digest
from app.db.dependencies import get_db
from app.models import RefreshToken
from app.services.email_service import Mailer
from tests import auth_helpers as h
from tests import postgres
from tests.conftest import alembic_config


def test_upgrade_preserves_existing_user_and_refresh_row(pg_server):
    with postgres.fresh_database(pg_server) as url:
        engine = create_engine(url, poolclass=NullPool)
        with engine.connect() as conn:
            config = alembic_config(conn)
            command.upgrade(config, "0001_fintrack")
            uid = conn.scalar(
                text(
                    "INSERT INTO users(full_name,email) "
                    "VALUES ('Test','user@example.com') RETURNING id"
                )
            )
            hashed = digest(token_urlsafe(48))
            token_id = conn.scalar(
                text(
                    "INSERT INTO refresh_tokens(user_id, token_hash, expires_at) "
                    "VALUES (:uid, :hashed, now() + interval '7 days') RETURNING id"
                ),
                {"uid": uid, "hashed": hashed},
            )
            conn.commit()
            command.upgrade(config, "head")
            with Session(conn) as db:
                token = db.get(RefreshToken, token_id)
                assert token.user_id == uid and token.token_hash == hashed
                assert (
                    token.session_id
                    and token.last_activity_at == token.session_started_at == token.created_at
                )
                assert token.rotated_at is token.revoked_at is None
            command.downgrade(config, "0001_fintrack")
            assert conn.scalar(text("SELECT token_hash FROM refresh_tokens")) == hashed
            conn.commit()
            command.upgrade(config, "head")
            command.check(config)


def test_mock_smtp_tls_and_multipart_mail(monkeypatch):
    transport = MagicMock()
    monkeypatch.setattr("app.services.email_service.smtplib.SMTP", transport)
    cfg = Settings(
        _env_file=None,
        app_env="development",
        smtp_host="smtp.example.com",
        smtp_from_email="sender@example.com",
        smtp_username="sender@example.com",
        smtp_password=token_urlsafe(32),
    )
    service = Mailer(cfg)
    for kind in ("verification", "reset", "welcome", "changed"):
        service.send(
            kind, h.EMAIL, token_urlsafe(48) if kind in ("verification", "reset") else None
        )
    smtp = transport.return_value.__enter__.return_value
    assert smtp.starttls.call_count == smtp.login.call_count == smtp.send_message.call_count == 4
    assert [call[0] for call in smtp.method_calls[:3]] == ["starttls", "login", "send_message"]
    for call in smtp.send_message.call_args_list:
        message = call.args[0]
        assert [part.get_content_type() for part in message.iter_parts()] == [
            "text/plain",
            "text/html",
        ]
        assert message["To"] == h.EMAIL


def test_mock_upstash_counter_ttl_and_redaction(monkeypatch):
    factory = MagicMock()
    monkeypatch.setattr("app.core.rate_limit.Redis", factory)
    cfg = Settings(
        _env_file=None,
        app_env="test",
        upstash_redis_rest_url="https://cache.example.com",
        upstash_redis_rest_token=token_urlsafe(32),
    )
    limiter = RateLimiter(cfg)
    evaluate = factory.return_value.eval
    evaluate.side_effect = [[1, 900], 0, [6, 85]]
    key = limiter.take("login", h.EMAIL, 5, 900)
    limiter.refund(key)
    with pytest.raises(HTTPException) as exc:
        limiter.take("login", h.EMAIL, 5, 900)
    assert exc.value.status_code == 429 and exc.value.headers == {"Retry-After": "85"}
    assert h.EMAIL not in key and key.startswith("fintrack-ai:test:v1:login:")
    assert evaluate.call_args_list[0].kwargs == {"keys": [key], "args": ["900"]}
    assert "DECR" in evaluate.call_args_list[1].args[0]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_session_logout_with_only_bearer(engine):
    app = h.test_app(engine)
    h.account(engine)
    async with h.client(app) as client:
        await h.login(client)
        client.cookies.clear()
        assert (await client.post("auth/logout")).status_code == 204
        assert (await client.get("auth/me")).status_code == 401


@pytest.mark.anyio
async def test_internal_failures_are_redacted(engine, monkeypatch):
    app = h.test_app(engine)
    marker = token_urlsafe(32)

    def fail(*args):
        raise RuntimeError(marker)

    monkeypatch.setattr(app.state.limiter, "take", fail)
    record = MagicMock()
    monkeypatch.setattr("app.core.exceptions.logger.error", record)
    async with h.client(app) as client:
        response = await client.post("auth/login", json={"email": h.EMAIL, "password": marker})
        assert response.status_code == 500
        record.assert_called_once_with(
            "http.unexpected_error",
            extra={
                "request_id": response.headers["x-request-id"],
                "route": "/api/v1/auth/login",
                "exception_type": "RuntimeError",
            },
        )
        assert marker not in response.text and response.headers["cache-control"] == "no-store"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "state,expected",
    [
        ("42P01", {"sqlstate": "42P01", "relation": "users"}),
        ("42703", {"sqlstate": "42703"}),
        (None, {}),
        ("42P01\nprivate", {}),
        ("42p01", {}),
        (42501, {}),
    ],
)
async def test_database_error_logs_only_safe_fields(rollback_engine, monkeypatch, state, expected):
    app = h.test_app(rollback_engine)
    marker = token_urlsafe(24)
    driver = RuntimeError(f"private driver detail postgresql://user:{marker}@host/database")
    driver.diag = SimpleNamespace(table_name="users", message_primary=marker)
    if state is not None:
        driver.sqlstate = state

    def fail():
        raise ProgrammingError("SELECT private_sql", {"password": marker, "email": h.EMAIL}, driver)

    app.dependency_overrides[get_db] = fail
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(RedactingJsonFormatter("%(message)s"))
    monkeypatch.setattr(logger, "handlers", [handler])
    session_id = str(uuid4())
    async with h.client(app) as client:
        response = await client.delete(f"auth/sessions/{session_id}", params={"token": marker})

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Internal server error"}
    }
    logs = stream.getvalue()
    assert marker not in logs and session_id not in logs
    error, request = map(json.loads, logs.splitlines())
    common = {
        "request_id": response.headers["x-request-id"],
        "route": "/api/v1/auth/sessions/{session_id}",
    }
    assert error == {
        "message": "http.unexpected_error",
        "exception_type": "ProgrammingError",
        **common,
        **expected,
    }
    assert request["message"] == "http.request" and common.items() <= request.items()


@pytest.mark.parametrize(
    "table,primary,expected",
    [
        (None, 'relation "public.refresh_tokens" does not exist', {"relation": "refresh_tokens"}),
        ("audit_logs", "private details", {"relation": "audit_logs"}),
        (None, None, {}),
        (["users"], None, {}),
        (None, 42, {}),
        ("users\nprivate", 'relation "users" does not exist', {}),
        (None, 'relation "private_identifier" does not exist', {}),
        (None, 'relation "private.users" does not exist', {}),
        (None, 'relation "users" does not exist\nprivate details', {}),
        (None, 'missing FROM-clause entry for table "users"', {}),
    ],
)
def test_missing_relation_requires_an_allowlisted_diagnostic(table, primary, expected):
    driver = RuntimeError("private driver text")
    driver.sqlstate = "42P01"
    driver.diag = SimpleNamespace(table_name=table, message_primary=primary)
    error = ProgrammingError("SELECT * FROM users", {"password": token_urlsafe(32)}, driver)
    assert exception_fields(error) == {
        "exception_type": "ProgrammingError",
        "sqlstate": "42P01",
        **expected,
    }


@pytest.mark.anyio
async def test_concurrent_link_consumption(engine):
    import asyncio

    app = h.test_app(engine)
    async with h.client(app) as client:
        await client.post("auth/register", json=h.REGISTRATION)
        payload = {"token": h.link(app)}
        responses = await asyncio.gather(
            *(client.post("auth/verify-email", json=payload) for _ in range(2))
        )
        assert sorted(r.status_code for r in responses) == [204, 400]
        assert len(app.state.mail.outbox) == 2
