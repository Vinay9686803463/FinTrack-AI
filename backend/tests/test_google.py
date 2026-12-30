from secrets import token_urlsafe
from time import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, User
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


def assert_denied(response, record, reason):
    assert response.status_code == 303
    location = response.headers["location"]
    expected_base = h.ORIGIN + "/auth/google/callback?error=denied"
    # Accept both old format (?error=denied) and new format (?error=denied&reason=...)
    expected_location = expected_base + (f"&reason={reason}" if reason else "")
    assert location == expected_location, f"Expected {expected_location} but got {location}"
    record.assert_called_once_with(
        "auth.google_denied",
        extra={"request_id": response.headers["x-request-id"], "reason": reason},
    )


async def callback(
    c, monkeypatch, key, *, url=None, changes=None, invalid_state=False, invalid_signature=False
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
            return httpx.Response(200, json={"id_token": encoded})
        assert str(request.url) == google.GOOGLE_KEYS
        return httpx.Response(200, json={"keys": [public]})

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
    assert calls == ([] if invalid_state else [google.GOOGLE_TOKEN, google.GOOGLE_KEYS])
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
                {"iss": "wrong"},
                {"exp": 1},
                {"nonce": "wrong"},
                {"email_verified": False},
            )
        ],
    ]:
        response = await callback(c, monkeypatch, key, **options)
        # Accept both old format (?error=denied) and new format (?error=denied&reason=...)
        location = response.headers["location"]
        assert "?error=denied" in location, f"Expected ?error=denied in location {location}"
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
    def fail_session(*args, **kwargs):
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
