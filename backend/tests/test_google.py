from secrets import token_urlsafe
from time import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.services import google_auth_service as google
from app.services.token_service import COOKIE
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


async def callback(
    c, monkeypatch, key, *, url=None, changes=None, invalid_state=False, invalid_signature=False
):
    if not url:
        url = (await c.get("auth/google")).headers["location"]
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
    assert response.status_code == 303 and google.FLOW_COOKIE not in c.cookies
    assert response.headers["location"].startswith(h.ORIGIN + "/auth/google/callback")
    return response


async def test_missing_google_configuration(engine):
    async with h.client(h.test_app(engine)) as c:
        assert not (await c.get("auth/config")).json()["google_enabled"]
        assert (await c.get("auth/google")).status_code == 503


async def test_google_code_flow_pkce_and_login(c, engine, monkeypatch, key):
    response = await callback(c, monkeypatch, key)
    assert response.headers["location"] == h.ORIGIN + "/auth/google/callback"
    assert COOKIE in c.cookies
    assert (await c.post("auth/refresh")).json()["user"]["email"] == h.EMAIL
    with Session(engine) as db:
        user = h.get_user(db)
        assert user.google_id == "test-subject" and user.password_hash is None and user.is_verified
        assert user.settings.currency == "INR"
    await c.post("auth/logout")
    assert COOKIE in (await callback(c, monkeypatch, key)).cookies


async def test_google_rejects_invalid_state_claims_and_signature(c, engine, monkeypatch, key):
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
        assert "error=denied" in response.headers["location"] and COOKIE not in c.cookies
    with Session(engine) as db:
        assert db.scalar(select(User)) is None


async def test_google_link_requires_authenticated_confirmation(c, engine, monkeypatch, key):
    h.account(engine)
    result = await callback(c, monkeypatch, key)
    assert "error=denied" in result.headers["location"] and COOKIE not in c.cookies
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
    with Session(engine) as db:
        assert h.get_user(db).google_id == "test-subject"
