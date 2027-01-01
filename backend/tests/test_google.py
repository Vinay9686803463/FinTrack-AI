from secrets import token_urlsafe
from time import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import event, select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.dependencies import get_db
from app.models import AuditLog, RefreshToken, User
from app.services import google_auth_service as google
from app.services.token_service import COOKIE, TAB_HEADER, tab_cookie
from tests import auth_helpers as h

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine, google_client_id="test-client", google_client_secret=token_urlsafe(32))
    yield app
    app.state.database.dispose()


@pytest.fixture
async def c(app):
    async with h.client(app) as c:
        yield c


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def denial_log(monkeypatch):
    record = Mock()
    monkeypatch.setattr("app.api.v1.endpoints.auth.logger.warning", record)
    return record


@pytest.fixture
def callback_db(app, engine):
    # Keep the request session open so dependency cleanup cannot hide a missed rollback.
    with Session(engine) as db:
        app.dependency_overrides[get_db] = lambda: db
        yield db


def assert_denied(response, record, reason, **diagnostics):
    assert response.status_code == 303
    expected_base = h.ORIGIN + "/auth/google/callback?error=denied"
    assert response.headers["location"] == f"{expected_base}&reason={reason}"
    assert response.headers["cache-control"] == "no-store"
    assert TAB_HEADER not in response.headers
    assert not any(name.startswith(COOKIE) for name in response.cookies)
    record.assert_called_once_with(
        "auth.google_denied",
        extra={"request_id": response.headers["x-request-id"], "reason": reason, **diagnostics},
    )


async def callback(
    c,
    monkeypatch,
    key,
    *,
    url=None,
    changes=None,
    invalid_state=False,
    invalid_signature=False,
    fail_at=None,
    failure=None,
):
    if not url:
        start = await c.get("auth/google")
        url = start.headers["location"]
        c.headers[TAB_HEADER] = start.headers[TAB_HEADER]
    query = parse_qs(urlsplit(url).query)
    assert query["code_challenge_method"] == ["S256"]
    now = int(time())
    claims = dict(
        iss="https://accounts.google.com",
        aud="test-client",
        sub="test-subject",
        nonce=query["nonce"][0],
        email=h.EMAIL,
        email_verified=True,
        name="Test Reader",
        iat=now,
        exp=now + 300,
    ) | (changes or {})
    signing = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048) if invalid_signature else key
    )
    encoded = jwt.encode(claims, signing, algorithm="RS256", headers={"kid": "test"})
    public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True) | {"kid": "test"}
    calls = []

    def provider(request):
        calls.append(str(request.url))
        if str(request.url) == google.GOOGLE_TOKEN:
            data = parse_qs(request.content.decode())
            assert (
                create_s256_code_challenge(data["code_verifier"][0]) == query["code_challenge"][0]
            )
            assert data["redirect_uri"] == query["redirect_uri"]
            response = httpx.Response(200, json={"id_token": encoded})
        else:
            assert str(request.url) == google.GOOGLE_KEYS
            response = httpx.Response(200, json={"keys": [public]})
        if str(request.url) == fail_at:
            if isinstance(failure, Exception):
                raise failure
            return failure
        return response

    client = httpx.Client
    with monkeypatch.context() as m:
        m.setattr(
            google.httpx,
            "Client",
            lambda **kw: client(transport=httpx.MockTransport(provider), **kw),
        )
        state = "invalid" if invalid_state else query["state"][0]
        response = await c.get(
            "auth/google/callback",
            params={"code": "mock-code", "state": state, "next": "https://untrusted.example"},
        )
    expected = [google.GOOGLE_TOKEN]
    if fail_at != google.GOOGLE_TOKEN:
        expected.append(google.GOOGLE_KEYS)
    assert calls == ([] if invalid_state else expected)
    assert response.status_code == 303 and google.flow_cookie(state) not in c.cookies
    assert response.headers["location"].startswith(h.ORIGIN + "/auth/google/callback")
    return response


async def test_missing_google_configuration(engine):
    async with h.client(h.test_app(engine)) as c:
        assert not (await c.get("auth/config")).json()["google_enabled"]
        assert (await c.get("auth/google")).status_code == 503


async def test_google_code_flow_pkce_and_login(c, engine, monkeypatch, key):
    response = await callback(c, monkeypatch, key)
    assert response.headers["location"] == h.ORIGIN + "/auth/google/callback"
    assert tab_cookie(c.headers[TAB_HEADER]) in c.cookies
    assert TAB_HEADER not in response.headers
    assert (await c.post("auth/refresh")).json()["user"]["email"] == h.EMAIL
    with Session(engine) as db:
        user = h.get_user(db)
        assert user.google_id == "test-subject" and user.password_hash is None and user.is_verified
        assert user.settings.currency == "INR"
        login = db.scalars(select(AuditLog).where(AuditLog.action == "LOGIN")).one()
        assert login.actor_user_id == user.id and login.metadata_json == {"outcome": "SUCCESS"}
    await c.post("auth/logout")
    response = await callback(c, monkeypatch, key)
    assert tab_cookie(c.headers[TAB_HEADER]) in response.cookies


async def test_google_spa_session_requires_the_initiating_tab(c, monkeypatch, key):
    assert (await c.post("auth/google", headers={"X-FinTrack-CSRF": ""})).status_code == 403
    start = await c.post("auth/google")
    assert start.status_code == 200
    tab = start.headers[TAB_HEADER]
    assert tab not in start.text and tab not in start.headers["set-cookie"]
    response = await callback(c, monkeypatch, key, url=start.json()["url"])
    assert tab_cookie(tab) in response.cookies and tab not in response.headers["location"]
    assert not (await c.get("auth/config")).json()["has_session"]
    assert (await c.post("auth/refresh")).status_code == 401
    assert (
        await c.post("auth/refresh", headers={TAB_HEADER: token_urlsafe(48)})
    ).status_code == 401
    result = await c.post("auth/refresh", headers={TAB_HEADER: tab})
    assert result.status_code == 200 and result.json()["user"]["email"] == h.EMAIL


async def test_google_overlapping_starts_keep_separate_flows_and_refresh_cookies(
    c, monkeypatch, key
):
    first = await c.post("auth/google")
    second = await c.post("auth/google")
    assert first.headers[TAB_HEADER] != second.headers[TAB_HEADER]
    for start in [first, second]:
        await callback(c, monkeypatch, key, url=start.json()["url"])
    for start in [first, second]:
        headers = {TAB_HEADER: start.headers[TAB_HEADER]}
        assert (await c.post("auth/refresh", headers=headers)).status_code == 200
    assert not any(name.startswith(google.FLOW_COOKIE) for name in c.cookies)


async def test_google_rejects_invalid_state_claims_and_signature(
    c, engine, monkeypatch, key, denial_log
):
    for options in [
        dict(invalid_state=True),
        dict(invalid_signature=True),
        *[
            dict(changes=changes)
            for changes in (
                {"aud": "wrong"},
                {"azp": "wrong"},
                {"iss": "wrong"},
                {"exp": 1},
                {"nonce": "wrong"},
                {"nonce": ["wrong"]},
                {"email_verified": False},
            )
        ],
    ]:
        response = await callback(c, monkeypatch, key, **options)
        location = response.headers["location"]
        assert "?error=denied&reason=" in location
        assert not any(name.startswith(COOKIE) for name in c.cookies)
    assert {call.kwargs["extra"]["reason"] for call in denial_log.call_args_list} == {
        "invalid_flow",
        "invalid_token",
        "invalid_claims",
    }
    with Session(engine) as db:
        assert db.scalar(select(User)) is None


async def test_google_link_requires_authenticated_confirmation(
    c, engine, monkeypatch, key, denial_log
):
    h.account(engine)
    result = await callback(c, monkeypatch, key)
    assert_denied(result, denial_log, "denied")
    assert not c.cookies
    with Session(engine) as db:
        assert h.get_user(db).google_id is None
    path = "auth/google/link"
    confirm = {"current_password": h.PASSWORD}
    assert (await c.post(path, json=confirm)).status_code == 401
    await h.login(c)
    assert (await c.post(path, json={"current_password": token_urlsafe(24)})).status_code == 403
    start = await c.post(path, json=confirm)
    result = await callback(c, monkeypatch, key, url=start.json()["url"])
    assert "error" not in result.headers["location"]
    assert tab_cookie(start.headers[TAB_HEADER]) in result.cookies
    assert (
        await c.post("auth/refresh", headers={TAB_HEADER: start.headers[TAB_HEADER]})
    ).status_code == 200
    with Session(engine) as db:
        assert h.get_user(db).google_id == "test-subject"


@pytest.mark.parametrize(
    ("error", "reason"),
    [(httpx.ReadTimeout, "provider_timeout"), (httpx.ConnectError, "provider_error")],
)
async def test_google_provider_failure_is_redacted(c, monkeypatch, denial_log, error, reason):
    start = await c.get("auth/google")
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    assert start.status_code == 303 and google.flow_cookie(state) in c.cookies

    def fail_exchange(cfg, code, flow):
        raise error(f"{code} {flow['verifier']} {h.EMAIL}")

    monkeypatch.setattr(google, "exchange", fail_exchange)
    response = await c.get("auth/google/callback", params={"state": state, "code": token_urlsafe()})
    assert_denied(response, denial_log, reason)
    assert not c.cookies


@pytest.mark.parametrize(
    ("endpoint", "failure", "stage", "details"),
    [
        (
            google.GOOGLE_TOKEN,
            httpx.Response(400, json={"error": "invalid_grant", "error_description": "private"}),
            "token_exchange",
            {"http_status": 400, "provider_error": "invalid_grant"},
        ),
        (
            google.GOOGLE_TOKEN,
            httpx.Response(401, json={"error": "invalid_client", "access_token": "private"}),
            "token_exchange",
            {"http_status": 401, "provider_error": "invalid_client"},
        ),
        (
            google.GOOGLE_TOKEN,
            httpx.Response(400, json={"error": "invalid_grant&private=1"}),
            "token_exchange",
            {"http_status": 400},
        ),
        (
            google.GOOGLE_TOKEN,
            httpx.Response(200, json={"error": {"message": "private"}, "id_token": "private"}),
            "token_exchange",
            {"http_status": 200},
        ),
        (
            google.GOOGLE_KEYS,
            httpx.Response(503, text="private upstream response"),
            "signing_keys",
            {"http_status": 503},
        ),
        (
            google.GOOGLE_KEYS,
            httpx.Response(200, json={"keys": []}),
            "signing_keys",
            {"http_status": 200},
        ),
        (
            google.GOOGLE_KEYS,
            httpx.Response(200, json={"keys": [{"kid": "test", "kty": "RSA"}]}),
            "signing_keys",
            {"http_status": 200},
        ),
        (google.GOOGLE_TOKEN, httpx.ReadTimeout("private"), "token_exchange", {}),
        (google.GOOGLE_KEYS, httpx.ConnectTimeout("private"), "signing_keys", {}),
        (google.GOOGLE_KEYS, httpx.ConnectError("private"), "signing_keys", {}),
    ],
)
async def test_google_http_failure_logs_only_safe_fields(
    c, engine, monkeypatch, key, denial_log, endpoint, failure, stage, details
):
    result = await callback(c, monkeypatch, key, fail_at=endpoint, failure=failure)
    reason = "provider_timeout" if isinstance(failure, httpx.TimeoutException) else "provider_error"
    assert_denied(result, denial_log, reason, stage=stage, **details)
    assert not c.cookies
    with Session(engine) as db:
        assert db.scalar(select(User)) is None
        assert db.scalar(select(RefreshToken)) is None
        entry = db.scalars(select(AuditLog)).one()
        assert entry.action == "LOGIN" and entry.metadata_json == {"outcome": "DENIED"}
        assert entry.actor_user_id is None and entry.entity_id is None


async def test_google_rejection_with_audit_programming_error_still_redirects(
    c, callback_db, monkeypatch, key, denial_log
):
    errors = Mock()
    monkeypatch.setattr("app.api.v1.endpoints.auth.logger.error", errors)

    @event.listens_for(callback_db, "after_begin", once=True)
    def hide_audit_table(session, transaction, connection):
        # PostgreSQL raises 42P01 on the real INSERT, only for this transaction.
        connection.exec_driver_sql("SET LOCAL search_path TO pg_catalog")

    result = await callback(
        c,
        monkeypatch,
        key,
        fail_at=google.GOOGLE_TOKEN,
        failure=httpx.Response(400, json={"error": "invalid_grant"}),
    )
    assert_denied(
        result,
        denial_log,
        "provider_error",
        stage="token_exchange",
        http_status=400,
        provider_error="invalid_grant",
    )
    errors.assert_called_once_with(
        "auth.google_db_error",
        extra={
            "request_id": result.headers["x-request-id"],
            "stage": "denial_audit",
            "exception_type": "ProgrammingError",
            "sqlstate": "42P01",
            "relation": "audit_logs",
        },
    )
    assert not c.cookies and not callback_db.in_transaction()
    assert callback_db.scalar(select(AuditLog)) is None
    assert callback_db.scalar(select(RefreshToken)) is None
    assert callback_db.scalar(select(User)) is None


async def test_google_login_commit_error_rolls_back_before_denial_audit(
    c, callback_db, monkeypatch, key, denial_log
):
    errors = Mock()
    monkeypatch.setattr("app.api.v1.endpoints.auth.logger.error", errors)

    @event.listens_for(callback_db, "before_commit", once=True)
    def fail_login_commit(session):
        session.flush()
        session.connection().exec_driver_sql("SELECT missing_column FROM audit_logs")

    result = await callback(c, monkeypatch, key)
    assert_denied(result, denial_log, "unexpected")
    errors.assert_called_once_with(
        "auth.google_db_error",
        extra={
            "request_id": result.headers["x-request-id"],
            "stage": "authentication",
            "exception_type": "ProgrammingError",
            "sqlstate": "42703",
        },
    )
    assert not c.cookies and not callback_db.in_transaction()
    assert callback_db.scalar(select(User)) is None
    assert callback_db.scalar(select(RefreshToken)) is None
    entry = callback_db.scalars(select(AuditLog)).one()
    assert entry.action == "LOGIN" and entry.metadata_json == {"outcome": "DENIED"}


async def test_google_audit_exception_omits_untrusted_sqlstate(c, monkeypatch, denial_log):
    errors = Mock()
    monkeypatch.setattr("app.api.v1.endpoints.auth.logger.error", errors)
    driver = RuntimeError("private driver text")
    driver.sqlstate = "42P01\nprivate"
    error = ProgrammingError("private SQL", {"code": "private"}, driver)
    monkeypatch.setattr("app.api.v1.endpoints.auth.audit", Mock(side_effect=error))
    result = await c.get("auth/google/callback", params={"state": "stale", "code": "private"})
    assert_denied(result, denial_log, "invalid_flow")
    errors.assert_called_once_with(
        "auth.google_db_error",
        extra={
            "request_id": result.headers["x-request-id"],
            "stage": "denial_audit",
            "exception_type": "ProgrammingError",
        },
    )


async def test_google_failed_rollback_skips_denial_commit(c, callback_db, monkeypatch, denial_log):
    errors = Mock()
    monkeypatch.setattr("app.api.v1.endpoints.auth.logger.error", errors)
    monkeypatch.setattr(callback_db, "rollback", Mock(side_effect=RuntimeError("private")))
    commit = Mock()
    monkeypatch.setattr(callback_db, "commit", commit)
    result = await c.get("auth/google/callback", params={"error": "access_denied"})
    assert_denied(result, denial_log, "invalid_flow")
    commit.assert_not_called()
    errors.assert_called_once_with(
        "auth.google_db_error",
        extra={
            "request_id": result.headers["x-request-id"],
            "stage": "rollback",
            "exception_type": "RuntimeError",
        },
    )


@pytest.mark.parametrize("extra", ["error", "state", "code"])
async def test_google_cancelled_or_ambiguous_callback_never_exchanges(
    c, monkeypatch, denial_log, extra
):
    exchange = Mock()
    monkeypatch.setattr(google, "exchange", exchange)
    start = await c.post("auth/google")
    state = parse_qs(urlsplit(start.json()["url"]).query)["state"][0]
    result = await c.get(
        "auth/google/callback",
        params=[(extra, "private"), ("state", state), ("code", "mock-code")],
    )
    assert_denied(result, denial_log, "invalid_flow")
    exchange.assert_not_called()
    assert not c.cookies


async def test_google_expired_flow_cookie_is_invalid_flow(c, app, denial_log):
    state = token_urlsafe()
    expired = jwt.encode(
        {
            "state": state,
            "nonce": token_urlsafe(),
            "verifier": token_urlsafe(),
            "tab": tab_cookie(token_urlsafe(48)),
            "aud": "fintrack-google-flow",
            "exp": 1,
        },
        app.state.settings.signing_key,
        algorithm=app.state.settings.jwt_algorithm,
    )
    name = google.flow_cookie(state)
    c.cookies.set(name, expired, path=google.CALLBACK_PATH, domain="localhost.local")
    response = await c.get("auth/google/callback", params={"state": state, "code": token_urlsafe()})
    assert_denied(response, denial_log, "invalid_flow")
    assert name not in c.cookies


async def test_google_session_failure_rolls_back_before_denial(
    c, engine, monkeypatch, key, denial_log
):
    def fail_session(db, user, cfg, response, *, cookie_name):
        response.set_cookie(cookie_name, token_urlsafe(), httponly=True)
        raise RuntimeError(token_urlsafe())

    monkeypatch.setattr("app.services.token_service.start_session", fail_session)
    response = await callback(c, monkeypatch, key)
    assert_denied(response, denial_log, "unexpected")
    assert not c.cookies
    with Session(engine) as db:
        assert db.scalar(select(User)) is None
        entry = db.scalars(select(AuditLog)).one()
        assert entry.action == "LOGIN" and entry.metadata_json == {"outcome": "DENIED"}
        assert entry.actor_user_id is None and entry.entity_id is None
