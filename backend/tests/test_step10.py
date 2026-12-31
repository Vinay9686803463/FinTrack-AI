import importlib.util
import json
import logging
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe

import httpx
import pytest
from alembic import command
from PIL import Image
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.logging import RedactingJsonFormatter
from app.db.preflight import inspect_database
from app.db.seed import seed_categories
from app.db.session import DatabaseUnavailable, migration_url, normalize_url
from app.main import create_app
from app.models import Receipt, Transaction
from app.services.finance_service import local_date
from app.services.receipt_storage import InvalidReceipt, S3ReceiptStorage, validate_receipt
from tests import auth_helpers as auth
from tests import postgres
from tests.conftest import alembic_config

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def anyio_backend():
    return "asyncio"


def production_options(**overrides):
    password = token_urlsafe(18)
    options = dict(
        _env_file=None,
        app_env="production",
        debug=False,
        db_echo=False,
        database_url=(
            f"postgresql+psycopg://owner:{password}"
            "@ep-test-pooler.us-east-2.aws.neon.tech/fintrack?sslmode=require"
        ),
        direct_database_url=(
            f"postgresql+psycopg://owner:{password}"
            "@ep-test.us-east-2.aws.neon.tech/fintrack?sslmode=require"
        ),
        jwt_secret_key=token_urlsafe(48),
        backend_url="https://app.fintrack.dev",
        frontend_url="https://app.fintrack.dev",
        cors_origins=["https://app.fintrack.dev"],
        cookie_secure=True,
        upstash_redis_rest_url="https://redis.fintrack.dev",
        upstash_redis_rest_token=token_urlsafe(32),
        smtp_host="smtp.fintrack.dev",
        smtp_username="mailer@fintrack.dev",
        smtp_password=token_urlsafe(32),
        smtp_from_email="mailer@fintrack.dev",
        receipt_storage_backend="s3",
        receipt_s3_bucket="fintrack-private-receipts",
        receipt_s3_region="us-east-1",
        receipt_s3_endpoint_url="https://storage.fintrack.dev",
        receipt_s3_access_key_id=token_urlsafe(18),
        receipt_s3_secret_access_key=token_urlsafe(32),
        cron_secret=token_urlsafe(32),
    )
    return options | overrides


def test_production_configuration_accepts_complete_settings_and_rejects_risk():
    callback = "https://app.fintrack.dev/api/v1/auth/google/callback"
    settings = Settings(**production_options(google_redirect_uri=callback))
    assert settings.app_env == "production"
    assert settings.receipt_storage_backend == "s3"
    assert settings.google_callback == callback
    for changes in (
        dict(cron_secret=None),
        dict(receipt_storage_backend="local"),
        dict(debug=True),
        dict(cookie_secure=False),
        dict(frontend_url="http://app.fintrack.dev"),
        dict(direct_database_url=production_options()["database_url"]),
        dict(receipt_s3_secret_access_key=None),
        dict(receipt_s3_endpoint_url="http://storage.fintrack.dev"),
        dict(upstash_redis_rest_url="http://redis.fintrack.dev"),
        dict(jwt_secret_key="x" * 64),
        dict(upstash_redis_rest_token=SecretStr("replace-me-placeholder-token-0123456789")),
        dict(receipt_s3_secret_access_key=SecretStr("placeholder-secret-value-0123456789")),
        dict(backend_url="https://api.fintrack.dev"),
        dict(google_redirect_uri="https://api.fintrack.dev/api/v1/auth/google/callback"),
        dict(cors_origins=["https://other.fintrack.dev"]),
        dict(direct_database_url="postgresql+psycopg://owner:pw@localhost/db?sslmode=require"),
        dict(
            database_url="postgresql+psycopg://owner@ep-test-pooler.us-east-2.aws.neon.tech/db?sslmode=require"
        ),
    ):
        with pytest.raises(ValidationError):
            Settings(**production_options(**changes))


def test_config_check_cli_reports_safe_status_without_values():
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
    env.update(PYTHONPATH=str(BACKEND), APP_ENV="production")
    marker = "super-secret-placeholder-value-0123456789"
    env["JWT_SECRET_KEY"] = marker
    result = subprocess.run(
        [sys.executable, "-m", "app.core.config_check", "--no-env-file"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert marker not in result.stdout + result.stderr
    assert "JWT" in result.stdout or "settings" in result.stdout

    dev_env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
    dev_env.update(PYTHONPATH=str(BACKEND), APP_ENV="development")
    valid = subprocess.run(
        [sys.executable, "-m", "app.core.config_check", "--no-env-file"],
        cwd=BACKEND,
        env=dev_env,
        capture_output=True,
        text=True,
    )
    assert valid.returncode == 0
    assert "Configuration valid" in valid.stdout

    prod_env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
    prod_env.update(PYTHONPATH=str(BACKEND))
    options = production_options()
    for key, value in options.items():
        if key == "_env_file":
            continue
        env_key = key.upper()
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        elif isinstance(value, list):
            value = json.dumps(value)
        prod_env[env_key] = str(value)
    prod = subprocess.run(
        [sys.executable, "-m", "app.core.config_check", "--no-env-file"],
        cwd=BACKEND,
        env=prod_env,
        capture_output=True,
        text=True,
    )
    assert prod.returncode == 0, prod.stdout + prod.stderr
    assert options["cron_secret"] not in prod.stdout + prod.stderr
    assert "app_env=production" in prod.stdout

    missing_env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
    missing_env.update(
        PYTHONPATH=str(BACKEND),
        APP_ENV="production",
        JWT_SECRET_KEY=token_urlsafe(48),
        DEBUG="true",
    )
    missing = subprocess.run(
        [sys.executable, "-m", "app.core.config_check", "--no-env-file"],
        cwd=BACKEND,
        env=missing_env,
        capture_output=True,
        text=True,
    )
    assert missing.returncode != 0
    output = missing.stdout + missing.stderr
    for field in ("DATABASE_URL", "DIRECT_DATABASE_URL", "CRON_SECRET", "DEBUG=false"):
        assert field in output
    assert missing_env["JWT_SECRET_KEY"] not in output

    template = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.core.config_check",
            "--env-file",
            str(BACKEND / ".env.production.example"),
        ],
        cwd=BACKEND,
        env={key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
        | {"PYTHONPATH": str(BACKEND)},
        capture_output=True,
        text=True,
    )
    assert template.returncode != 0
    template_output = template.stdout + template.stderr
    assert "Configuration invalid" in template_output
    for field in (
        "DATABASE_URL",
        "DIRECT_DATABASE_URL",
        "JWT_SECRET_KEY",
        "CRON_SECRET",
        "RECEIPT_S3_BUCKET",
        "SMTP_HOST/SMTP_USERNAME/SMTP_PASSWORD",
        "UPSTASH_REDIS_REST_URL/UPSTASH_REDIS_REST_TOKEN",
    ):
        assert field in template_output
    assert "REPLACE_ME" not in template_output and "app.example.com" not in template_output


def test_redacting_json_formatter_hides_secrets_and_keeps_request_id():
    formatter = RedactingJsonFormatter("%(message)s %(request_id)s %(password)s %(total_tokens)s")
    secret = token_urlsafe(24)
    record = logging.LogRecord(
        "fintrack",
        logging.WARNING,
        __file__,
        1,
        "failed for %s Bearer %s",
        ("owner@example.com", secret),
        None,
    )
    record.request_id = "req-10a"
    record.password = secret
    record.total_tokens = 12
    output = formatter.format(record)
    parsed = json.loads(output)
    assert parsed["request_id"] == "req-10a"
    assert parsed["password"] == "[REDACTED]"
    assert parsed["total_tokens"] == 12
    assert secret not in output and "owner@example.com" not in output


class FakeClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.fail_get = None
        self.fail_put = None

    def put_object(self, **kwargs):
        if self.fail_put:
            raise OSError("private endpoint credentials-marker")
        self.objects[kwargs["Key"]] = kwargs["Body"]

    def get_object(self, **kwargs):
        if self.fail_get:
            raise self.fail_get
        if kwargs["Key"] not in self.objects:
            raise FakeClientError("NoSuchKey")
        body = self.objects[kwargs["Key"]]

        class Body:
            def read(self):
                return body

        return {"Body": Body()}

    def delete_object(self, **kwargs):
        self.objects.pop(kwargs["Key"], None)


def s3_settings():
    return Settings(
        _env_file=None,
        app_env="test",
        receipt_storage_backend="s3",
        receipt_s3_bucket="fintrack-private-receipts",
        receipt_s3_region="us-east-1",
        receipt_s3_endpoint_url="https://storage.fintrack.dev",
        receipt_s3_access_key_id=SecretStr(token_urlsafe(18)),
        receipt_s3_secret_access_key=SecretStr(token_urlsafe(32)),
        receipt_s3_prefix="private/receipts",
    )


def png_bytes():
    stream = BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(stream, format="PNG")
    return stream.getvalue()


def test_s3_receipt_storage_uses_private_prefix_and_redacts_errors():
    fake = FakeS3()
    storage = S3ReceiptStorage(s3_settings(), client=fake)
    key = "owner/transaction/file.png"
    data = png_bytes()
    storage.save(key, data)
    assert list(fake.objects) == [f"private/receipts/{key}"]
    assert storage.read(key) == data
    with pytest.raises(FileNotFoundError):
        storage.read("owner/transaction/missing.png")
    fake.fail_get = FakeClientError("AccessDenied")
    with pytest.raises(OSError, match="Receipt storage unavailable") as exc:
        storage.read(key)
    assert "credentials" not in str(exc.value)
    fake.fail_put = True
    with pytest.raises(OSError, match="Receipt storage unavailable") as exc:
        storage.save("owner/transaction/other.png", data)
    assert "credentials" not in str(exc.value)
    fake.fail_put = None
    storage.delete(key)
    assert fake.objects == {}
    for bad in ("../escape", "/absolute", "", "a//b", "a\\b"):
        with pytest.raises(InvalidReceipt):
            storage.save(bad, data)


@pytest.mark.anyio
async def test_s3_receipts_integration_owner_isolation_and_download(engine):
    auth.account(engine)
    app = auth.test_app(engine)
    fake = FakeS3()
    app.state.receipts = S3ReceiptStorage(s3_settings(), client=fake)
    async with auth.client(app) as client:
        await auth.login(client)
        data = png_bytes()
        created = await client.post(
            "receipts/upload", files={"file": ("receipt.png", data, "image/png")}
        )
        assert created.status_code == 201
        receipt_id = created.json()["id"]
        assert len(fake.objects) == 1
        object_key = next(iter(fake.objects))
        assert object_key.startswith("private/receipts/")
        download = await client.get(f"receipts/{receipt_id}/download")
        assert download.status_code == 200 and download.content == data
        auth.account(engine, email="other@example.com", full_name="Other")
        await auth.login(client, email="other@example.com")
        assert (await client.get(f"receipts/{receipt_id}/download")).status_code == 404
        assert (await client.delete(f"receipts/{receipt_id}")).status_code == 404
        assert len(fake.objects) == 1
        await auth.login(client)
        assert (await client.delete(f"receipts/{receipt_id}")).status_code == 204
        assert fake.objects == {}


@pytest.mark.anyio
async def test_s3_upload_failure_rolls_back_metadata_without_leaking_provider_details(engine):
    auth.account(engine)
    app = auth.test_app(engine)
    fake = FakeS3()
    fake.fail_put = True
    app.state.receipts = S3ReceiptStorage(s3_settings(), client=fake)
    async with auth.client(app) as client:
        await auth.login(client)
        response = await client.post(
            "receipts/upload", files={"file": ("receipt.png", png_bytes(), "image/png")}
        )
        assert response.status_code == 400
        assert response.json()["error"]["message"] == "Receipt could not be stored"
        assert "credentials-marker" not in response.text
        assert (await client.get("receipts")).json() == []
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Receipt)) == 0


@pytest.mark.anyio
async def test_request_body_limit_handles_chunked_replay_and_rejection():
    from starlette.requests import Request

    from app.middleware.request_log import RequestBodyLimitMiddleware

    seen = []

    async def echo(scope, receive, send):
        request = Request(scope, receive)
        body = await request.body()
        seen.append(body)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": body})

    middleware = RequestBodyLimitMiddleware(echo, max_bytes=1000)

    async def invoke(chunks, *, headers=()):
        messages = [
            {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
            for i, chunk in enumerate(chunks)
        ]
        sent = []

        async def receive():
            return messages.pop(0) if messages else {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "method": "POST", "headers": list(headers)}
        await middleware(scope, receive, send)
        return sent

    allowed = await invoke([b"a" * 600, b"b" * 400])
    assert allowed[0]["status"] == 200 and allowed[1]["body"] == b"a" * 600 + b"b" * 400
    rejected = await invoke([b"a" * 600, b"b" * 401])
    assert rejected[0]["status"] == 413
    assert b"payload_too_large" in rejected[1]["body"]
    assert len(seen) == 1
    declared = await invoke([b"x"], headers=[(b"content-length", b"1001")])
    assert declared[0]["status"] == 413


@pytest.mark.anyio
async def test_authenticated_tasks_endpoint_is_idempotent_and_safe(engine):

    with Session(engine) as db, db.begin():
        seed_categories(db)
    auth.account(engine)
    secret = token_urlsafe(32)
    app = auth.test_app(engine, cron_secret=SecretStr(secret))
    today = local_date("Asia/Kolkata")
    async with auth.client(app) as client:
        await auth.login(client)
        categories = {row["name"]: row["id"] for row in (await client.get("categories")).json()}
        bank = (
            await client.post(
                "accounts",
                json=dict(name="Bank", account_type="BANK", opening_balance="1000"),
            )
        ).json()["id"]
        created = await client.post(
            "recurring",
            json=dict(
                title="Salary",
                transaction_type="INCOME",
                account_id=bank,
                category_id=categories["Salary"],
                amount="100",
                start_date=str(today),
                frequency="DAILY",
                mode="AUTOMATIC",
            ),
        )
        assert created.status_code == 201, created.text
        assert (await client.post("tasks/run")).status_code == 401
        assert (
            await client.post("tasks/run", headers={"Authorization": "Bearer wrong"})
        ).status_code == 401
        headers = {"Authorization": f"Bearer {secret}"}
        first = await client.post("tasks/run", headers=headers)
        assert first.status_code == 200, first.text
        assert first.json()["processed"] == 1
        second = await client.post("tasks/run", headers=headers)
        assert second.status_code == 200
        assert second.json()["processed"] == 0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Transaction)) == 1
    unconfigured = auth.test_app(engine)
    async with auth.client(unconfigured) as client:
        assert (
            await client.post("tasks/run", headers={"Authorization": "Bearer anything"})
        ).status_code == 503


@pytest.mark.anyio
async def test_request_size_limit_health_readiness_and_security_headers(engine):
    app = auth.test_app(engine, request_max_body_bytes=1024)
    async with auth.client(app) as client:
        response = await client.post(
            "auth/login", content=b"x" * 2048, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "payload_too_large"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-request-id"]
        health = await client.get("health")
        assert health.status_code == 200
        assert health.headers["cache-control"] == "no-store"
        assert "default-src 'none'" in health.headers["content-security-policy"]
        ready = await client.get("health/ready")
        assert ready.status_code == 200 and ready.json() == {
            "status": "ready",
            "checks": {"database": "up"},
        }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://localhost:8001",
        headers=auth.HEADERS,
    ) as root:
        root_health = await root.get("/api/health")
        assert root_health.status_code == 200 and root_health.headers["cache-control"] == "no-store"
        root_ready = await root.get("/api/health/ready")
        assert root_ready.status_code == 200
        assert root_ready.json() == {"status": "ready", "checks": {"database": "up"}}

    broken = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url="postgresql+psycopg://reader:private-marker@127.0.0.1:1/db",
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=broken),
        base_url="http://localhost:8001",
        headers=auth.HEADERS,
    ) as client:
        assert (await client.get("/api/health")).status_code == 200
        readiness = await client.get("/api/health/ready")
        assert readiness.status_code == 503
        assert readiness.json() == {
            "status": "not_ready",
            "checks": {"database": "down"},
        }
        assert "private-marker" not in readiness.text
        v1_ready = await client.get("/api/v1/health/ready")
        assert v1_ready.status_code == 503
    broken.state.database.dispose()


def test_database_url_rules_ssl_socket_and_preflight(pg_server):
    neon = normalize_url(
        SecretStr("postgresql+psycopg://user:pass@ep-test-pooler.us-east-2.aws.neon.tech/db")
    )
    assert neon.query["sslmode"] == "require"
    assert neon.drivername == "postgresql+psycopg"
    socket_url = normalize_url(
        SecretStr("postgresql+psycopg://owner@/fintrack?host=/tmp/private%20socket")
    )
    assert "sslmode" not in socket_url.query
    assert socket_url.query["host"] == "/tmp/private socket"
    pooled = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+psycopg://u:p@ep-test.aws.neon.tech/db",
        direct_database_url="postgresql+psycopg://u:p@ep-test-pooler.aws.neon.tech/db",
    )
    with pytest.raises(DatabaseUnavailable):
        migration_url(pooled)

    with postgres.fresh_database(pg_server) as url:
        engine = create_engine(url, poolclass=NullPool)
        try:
            with engine.connect() as connection:
                command.upgrade(alembic_config(connection), "head")
                assert connection.scalar(text("SELECT version_num FROM alembic_version")) == (
                    "0011_receipt_hash_and_extraction"
                )
                assert len(inspect(connection).get_table_names()) == 36
                revision = inspect_database(
                    url,
                    url.database,
                    Settings(_env_file=None, app_env="test"),
                )
                assert revision[2] == "0011_receipt_hash_and_extraction"
                assert revision[1] == 36
        finally:
            engine.dispose()


def test_receipt_validator_rejects_tiff_even_when_declared_as_supported_image():
    stream = BytesIO()
    Image.new("I", (2, 2)).save(stream, format="TIFF")
    data = stream.getvalue()
    with pytest.raises(InvalidReceipt, match="does not match its type"):
        validate_receipt("image/png", data)
    with pytest.raises(InvalidReceipt, match="Use a PDF, JPEG, PNG or WebP receipt"):
        validate_receipt("image/tiff", data)


def test_root_asgi_entrypoint_exports_shared_app():
    import app.main as app_main

    spec = importlib.util.spec_from_file_location("fintrack_vercel_entry", BACKEND / "main.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.app is app_main.app
    assert module.__all__ == ["app"]


@pytest.mark.anyio
async def test_production_app_hides_docs_and_does_not_connect_or_migrate_at_startup():
    app = create_app(Settings(**production_options()))
    assert app.docs_url is None and app.openapi_url is None
    assert app.state.local_database is False
    assert app.state.database._engine is None
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://app.fintrack.dev",
        headers=auth.HEADERS,
    ) as client:
        live = await client.get("/api/health")
        assert live.status_code == 200
        assert live.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"
        assert live.headers["cache-control"] == "no-store"
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
