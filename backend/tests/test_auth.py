import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from pydantic import ValidationError
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import digest, hasher
from app.models import (
    AuditLog,
    EmailVerificationToken,
    PasswordResetToken,
    RefreshToken,
    User,
    UserSettings,
)
from app.services.token_service import COOKIE, MAX_BROWSER_SESSIONS, TAB_HEADER, tab_cookie
from tests import auth_helpers as h

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(engine):
    app = h.test_app(engine)
    yield app
    app.state.database.dispose()


@pytest.fixture
async def c(app):
    async with h.client(app) as c:
        yield c


async def test_registration_verification_and_login(app, c, engine):
    data = h.REGISTRATION | {"email": " Reader@EXAMPLE.com ", "full_name": "  साहिल Rao  "}
    result = await c.post("auth/register", json=data)
    assert result.status_code == 202 and set(result.json()) == {"message"}
    duplicate = await c.post("auth/register", json=h.REGISTRATION)
    assert duplicate.status_code == 202 and duplicate.json() == result.json()
    assert len(app.state.mail.outbox) == 1
    raw = h.link(app)
    with Session(engine) as db:
        user = h.get_user(db)
        assert user.full_name == "साहिल Rao" and user.role == "USER" and not user.is_verified
        assert user.settings.currency == "INR" and user.settings.timezone == "Asia/Kolkata"
        assert user.password_hash.startswith("$argon2id$") and hasher.verify(
            user.password_hash, h.PASSWORD
        )
        token = db.scalar(select(EmailVerificationToken))
        assert token.token_hash == digest(raw)
        assert abs(token.expires_at - token.created_at - timedelta(hours=24)) < timedelta(seconds=3)
    assert (await c.get("auth/verify-email")).status_code == 405
    assert (await c.post("auth/verify-email", json={"token": raw})).status_code == 204
    assert "Welcome" in app.state.mail.outbox[-1]["Subject"]
    assert (await c.post("auth/verify-email", json={"token": raw})).status_code == 400
    response = await h.login(c)
    user = response.json()["user"]
    assert set(user) == {"id", "full_name", "email", "role", "is_verified"}
    assert user["is_verified"] and user["email"] == h.EMAIL
    name = tab_cookie(c.headers[TAB_HEADER])
    assert h.PASSWORD not in response.text and c.cookies[name] not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    for path in ["auth/me", "users/me"]:
        assert (await c.get(path)).json() == user
    with Session(engine) as db:
        assert h.get_user(db).last_login_at
        assert set(db.scalars(select(AuditLog.action))) >= {"LOGIN", "CREATE", "UPDATE"}


async def test_duplicate_registration_race(app, c, engine):
    responses = await asyncio.gather(
        *(c.post("auth/register", json=h.REGISTRATION) for _ in range(2))
    )
    assert [r.status_code for r in responses] == [202, 202]
    assert len(app.state.mail.outbox) == 1
    with Session(engine) as db:
        for model in (User, UserSettings, EmailVerificationToken):
            assert db.scalar(select(func.count()).select_from(model)) == 1


async def test_registration_validation_and_redaction(c, engine):
    for change in (
        {"role": "ADMIN"},
        {"email": "not-mail"},
        {"email": "' OR 1=1 --"},
        {"full_name": "\n "},
        {"confirm_password": token_urlsafe(24)},
        *[
            dict(password=p, confirm_password=p)
            for p in ("short", "password123456789", "abcabcabcabcabc", " " * 20, "z" * 257)
        ],
    ):
        response = await c.post("auth/register", json=h.REGISTRATION | change)
        assert response.status_code == 422 and h.PASSWORD not in response.text
    with Session(engine) as db:
        assert not h.get_user(db)


async def test_long_unicode_exact_password(c, engine):
    raw = "  " + token_urlsafe(80) + " 藍色 мир 🌙 "
    data = h.REGISTRATION | dict(password=raw, confirm_password=raw)
    assert (await c.post("auth/register", json=data)).status_code == 202
    with Session(engine) as db:
        encoded = h.get_user(db).password_hash
        assert hasher.verify(encoded, raw)
        from app.core.security import verify_password

        assert not verify_password(encoded, raw.strip())


async def test_no_credential_or_status_enumeration(c, engine):
    h.account(engine, is_verified=False)
    h.account(engine, email="inactive@example.com", is_active=False)
    results = []
    for email, pw in [
        (h.EMAIL, h.PASSWORD),
        ("inactive@example.com", h.PASSWORD),
        ("absent@example.com", h.PASSWORD),
        (h.EMAIL, "' OR 1=1 --"),
    ]:
        response = await c.post("auth/login", json=dict(email=email, password=pw))
        assert (
            response.status_code == 401
            and not response.cookies
            and TAB_HEADER not in response.headers
        )
        results.append(response.text)
    assert len(set(results)) == 1


@pytest.mark.parametrize("relation", ["users", "audit_logs", "refresh_tokens"])
async def test_login_missing_relation_is_redacted_and_rolled_back(
    app, c, engine, monkeypatch, relation
):
    h.account(engine)
    errors = Mock()
    monkeypatch.setattr("app.core.exceptions.logger.error", errors)

    @event.listens_for(app.state.database.session_factory, "after_begin")
    def restrict_search_path(session, transaction, connection):
        # Hide public only for the lookup or the targeted INSERT in this request.
        @event.listens_for(connection, "before_cursor_execute")
        def hide_relation(conn, cursor, statement, parameters, context, executemany):
            if relation == "users" or (
                context.isinsert and context.compiled.statement.table.name == relation
            ):
                cursor.execute("SET LOCAL search_path TO pg_catalog")

    password = token_urlsafe(24) if relation == "audit_logs" else h.PASSWORD
    response = await c.post("auth/login", json={"email": h.EMAIL, "password": password})
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Internal server error"}
    }
    assert not response.cookies and TAB_HEADER not in response.headers
    errors.assert_called_once_with(
        "http.unexpected_error",
        extra={
            "request_id": response.headers["x-request-id"],
            "route": "/api/v1/auth/login",
            "exception_type": "ProgrammingError",
            "sqlstate": "42P01",
            "relation": relation,
        },
    )
    with Session(engine) as db:
        assert h.get_user(db).last_login_at is None
        assert db.scalar(select(AuditLog)) is None
        assert db.scalar(select(RefreshToken)) is None


async def test_rehash_role_and_profile_restrictions(c, engine):
    uid = h.account(engine, password_hash=PasswordHasher(time_cost=1).hash(h.PASSWORD))
    await h.login(c)
    assert (await c.get("auth/admin-check")).status_code == 403
    for extra in [dict(role="ADMIN"), dict(is_verified=True), dict(id=str(uuid4()))]:
        assert (await c.patch("users/me", json={"full_name": "New"} | extra)).status_code == 422
    name = "O'Brien'; SELECT 1; --"
    assert (await c.patch("users/me", json={"full_name": name})).json()["full_name"] == name
    with Session(engine) as db, db.begin():
        user = db.get(User, uid)
        assert user.role == "USER" and not hasher.check_needs_rehash(user.password_hash)
        user.role = "ADMIN"
    assert (await c.get("auth/admin-check")).json() == {"role": "ADMIN"}
    with Session(engine) as db, db.begin():
        db.get(User, uid).is_active = False
    assert (await c.get("auth/me")).status_code == 401
    assert (await c.post("auth/refresh")).status_code == 401


async def test_access_validation(c, app, engine):
    h.account(engine)
    token = (await h.login(c)).json()["access_token"]
    key = app.state.settings.signing_key
    claims = jwt.decode(
        token, key, algorithms=["HS256"], audience="fintrack-web", issuer="fintrack-ai"
    )
    assert claims["exp"] - claims["iat"] == 900 and claims["type"] == "access"
    assert (await c.get("auth/me", headers={"Authorization": "Bearer invalid"})).status_code == 401
    for change in (
        {"exp": 1},
        {"iat": claims["exp"]},
        {"aud": "other"},
        {"iss": "other"},
        {"type": "refresh"},
        {"sid": str(uuid4())},
        {"sub": str(uuid4())},
        {"jti": None},
    ):
        encoded = jwt.encode(claims | change, key, algorithm="HS256")
        assert (
            await c.get("auth/me", headers={"Authorization": "Bearer " + encoded})
        ).status_code == 401
    other = jwt.encode(claims, token_urlsafe(40), algorithm="HS256")
    assert (await c.get("auth/me", headers={"Authorization": "Bearer " + other})).status_code == 401


@pytest.mark.parametrize(("remember", "days"), [(True, 30), (False, 7)])
async def test_cookie_rotation_replay_and_expiry(c, engine, remember, days):
    h.account(engine)
    result = await h.login(c, remember_me=remember)
    cookie = result.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/api/v1/auth" in cookie
    assert "max-age" not in cookie and "expires" not in cookie
    name = tab_cookie(c.headers[TAB_HEADER])
    old = c.cookies[name]
    rotated = await c.post("auth/refresh")
    assert rotated.status_code == 200
    assert "expires" not in rotated.headers["set-cookie"].lower()
    assert "max-age" not in rotated.headers["set-cookie"].lower()
    assert c.cookies[name] != old
    with Session(engine) as db:
        rows = db.scalars(select(RefreshToken).order_by(RefreshToken.created_at)).all()
        assert (
            len(rows) == 2 and rows[0].token_hash == digest(f"{name}:{old}") and rows[0].rotated_at
        )
        assert rows[1].token_hash == digest(f"{name}:{c.cookies[name]}")
        assert rows[0].session_id == rows[1].session_id
        assert (
            rows[0].expires_at
            == rows[1].expires_at
            == rows[0].session_started_at + timedelta(days=days)
        )
    replay = await c.post("auth/refresh", headers={"Cookie": f"{name}={old}"})
    assert replay.status_code == 401
    assert (await c.get("auth/me")).status_code == 401
    assert (await c.post("auth/refresh")).status_code == 401


async def test_shared_cookie_alone_never_restores_or_invalidates_a_tab(c, engine):
    h.account(engine)
    login = await h.login(c)
    key = c.headers.pop(TAB_HEADER)
    name = tab_cookie(key)
    raw = c.cookies[name]
    assert key not in login.text and key not in login.headers["set-cookie"]
    assert TAB_HEADER in login.headers["access-control-expose-headers"]
    assert not (await c.get("auth/config")).json()["has_session"]
    assert (await c.get("auth/config", headers={TAB_HEADER: key})).json()["has_session"]
    for headers in [
        {},
        {TAB_HEADER: token_urlsafe(48)},
        {TAB_HEADER: "bad"},
        [(TAB_HEADER, key), (TAB_HEADER, key)],
        {"Cookie": f"{COOKIE}={raw}", TAB_HEADER: key},
    ]:
        result = await c.post("auth/refresh", headers=headers)
        assert result.status_code == 401 and "set-cookie" not in result.headers
        assert raw not in result.text and key not in result.text
    # Copying the cookie value to a new selector can't rebind it.
    other = token_urlsafe(48)
    renamed = {TAB_HEADER: other, "Cookie": f"{tab_cookie(other)}={raw}"}
    assert (await c.post("auth/refresh", headers=renamed)).status_code == 401
    assert c.cookies[name] == raw
    assert (await c.post("auth/refresh", headers={TAB_HEADER: key})).status_code == 200
    assert c.cookies[name] != raw


async def test_tabs_rotate_independently_and_sign_out_together(app, c, engine):
    h.account(engine)
    h.account(engine, email="second@example.com")
    await h.login(c)
    first = c.headers[TAB_HEADER]
    await h.login(c, email="second@example.com")
    second = c.headers[TAB_HEADER]
    assert first != second
    async with h.client(app) as elsewhere:
        await h.login(elsewhere)
        for key, email in [(first, h.EMAIL), (second, "second@example.com")]:
            result = await c.post("auth/refresh", headers={TAB_HEADER: key})
            assert result.json()["user"]["email"] == email
            assert set(result.cookies) == {tab_cookie(key)}
        saved = dict(c.cookies)
        assert (await c.post("auth/logout")).status_code == 204
        assert not c.cookies
        for key in [first, second]:
            name = tab_cookie(key)
            headers = {TAB_HEADER: key, "Cookie": f"{name}={saved[name]}"}
            assert (await c.post("auth/refresh", headers=headers)).status_code == 401
        assert (await elsewhere.post("auth/refresh")).status_code == 200


async def test_targeted_revocation_clears_only_that_tabs_cookie(c, engine):
    h.account(engine)
    await h.login(c)
    first = c.headers[TAB_HEADER]
    sid = (await c.get("auth/sessions")).json()[0]["session_id"]
    await h.login(c)
    assert (await c.delete(f"auth/sessions/{sid}")).status_code == 204
    assert tab_cookie(first) not in c.cookies
    assert (await c.post("auth/refresh", headers={TAB_HEADER: first})).status_code == 401
    assert (await c.post("auth/refresh")).status_code == 200


async def test_login_bounds_abandoned_cookies_and_retires_legacy_cookie(c, engine):
    h.account(engine)
    for i in range(MAX_BROWSER_SESSIONS):
        c.cookies.set(
            tab_cookie(str(i)), token_urlsafe(48), path="/api/v1/auth", domain="localhost.local"
        )
    c.cookies.set(COOKIE, token_urlsafe(48), path="/api/v1/auth", domain="localhost.local")
    await h.login(c)
    assert len(c.cookies) == MAX_BROWSER_SESSIONS and COOKIE not in c.cookies
    assert (await c.post("auth/refresh")).status_code == 200


async def test_refresh_race_has_one_winner(app, c, engine):
    h.account(engine)
    await h.login(c)
    name = tab_cookie(c.headers[TAB_HEADER])
    cookie = {"Cookie": f"{name}={c.cookies[name]}"}
    responses = await asyncio.gather(*(c.post("auth/refresh", headers=cookie) for _ in range(2)))
    codes = sorted(r.status_code for r in responses)
    assert codes in ([200, 409], [200, 401])
    with Session(engine) as db:
        rows = db.scalars(select(RefreshToken)).all()
        assert len(rows) == 2 and sum(row.revoked_at is None for row in rows) == int(409 in codes)


async def test_session_ownership_revoke_and_logout(app, c, engine):
    h.account(engine)
    h.account(engine, email="another@example.com")
    await h.login(c)
    async with h.client(app) as other:
        await h.login(other, email="another@example.com")
        sid = (await other.get("auth/sessions")).json()[0]["session_id"]
        assert (await c.delete(f"auth/sessions/{sid}")).status_code == 404
        assert (await other.post("auth/logout")).status_code == 204
        assert not other.cookies and (await other.get("auth/me")).status_code == 401
        await h.login(other)
        sessions = (await c.get("auth/sessions")).json()
        assert len(sessions) == 2 and sum(row["current"] for row in sessions) == 1
        sid = next(row["session_id"] for row in sessions if not row["current"])
        assert (await c.delete(f"auth/sessions/{sid}")).status_code == 204
        assert (await other.get("auth/me")).status_code == 401
        await h.login(other)
        assert (await c.post("auth/logout-all")).status_code == 204
        assert (await other.post("auth/refresh")).status_code == 401
        assert (await c.get("auth/me")).status_code == 401


def expire(engine, model):
    now = datetime.now(UTC)
    with Session(engine) as db, db.begin():
        db.execute(
            update(model).values(
                created_at=now - timedelta(days=2), expires_at=now - timedelta(minutes=1)
            )
        )


async def test_expired_links_and_resend(app, c, engine):
    await c.post("auth/register", json=h.REGISTRATION)
    first = h.link(app)
    assert (await c.post("auth/resend-verification", json={"email": h.EMAIL})).status_code == 202
    assert (await c.post("auth/verify-email", json={"token": first})).status_code == 400
    expire(engine, EmailVerificationToken)
    assert (await c.post("auth/verify-email", json={"token": h.link(app)})).status_code == 400
    await c.post("auth/resend-verification", json={"email": h.EMAIL})
    assert (await c.post("auth/verify-email", json={"token": h.link(app)})).status_code == 204
    await h.login(c)
    expire(engine, RefreshToken)
    assert (await c.get("auth/me")).status_code == 401
    assert (await c.post("auth/refresh")).status_code == 401
    await c.post("auth/forgot-password", json={"email": h.EMAIL})
    expire(engine, PasswordResetToken)
    data = dict(token=h.link(app), password=h.PASSWORD, confirm_password=h.PASSWORD)
    assert (await c.post("auth/reset-password", json=data)).status_code == 400


async def test_forgot_reset_and_change(app, c, engine):
    h.account(engine)
    await h.login(c)
    path = "auth/forgot-password"
    a = await c.post(path, json={"email": "absent@example.com"})
    b = await c.post(path, json={"email": h.EMAIL})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()
    assert len(app.state.mail.outbox) == 1
    old = h.link(app)
    await c.post(path, json={"email": h.EMAIL})
    raw = h.link(app)
    with Session(engine) as db:
        row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.used_at.is_(None)))
        assert row.token_hash == digest(raw)
        assert abs(row.expires_at - row.created_at - timedelta(minutes=30)) < timedelta(seconds=3)
    new = token_urlsafe(40)
    data = dict(token=raw, password=new, confirm_password=new)
    assert (await c.post("auth/reset-password", json=data | {"token": old})).status_code == 400
    assert (await c.post("auth/reset-password", json=data)).status_code == 204
    assert (await c.post("auth/reset-password", json=data)).status_code == 400
    assert (await c.get("auth/me")).status_code == 401
    assert "changed" in app.state.mail.outbox[-1]["Subject"]
    await h.login(c, password=new)
    data = dict(current_password=h.PASSWORD, password=h.PASSWORD, confirm_password=h.PASSWORD)
    assert (await c.post("auth/change-password", json=data)).status_code == 403
    assert (
        await c.post("auth/change-password", json=data | {"current_password": new})
    ).status_code == 204
    assert (await c.get("auth/me")).status_code == 401
    await h.login(c)


async def test_origin_csrf_and_secure_cookie(c, app, engine):
    h.account(engine)
    for headers in [
        {"Origin": "https://untrusted.example"},
        {"Origin": "null"},
        {"X-FinTrack-CSRF": ""},
    ]:
        assert (await c.post("auth/refresh", headers=headers)).status_code == 403
    async with h.client(app) as other:
        other.headers.clear()
        assert (await other.post("auth/logout")).status_code == 403
    app.state.settings.cookie_secure = True
    assert "Secure" in (await h.login(c)).headers["set-cookie"]


async def test_login_and_recovery_limits(c, app):
    app.state.settings.login_limit = 2
    for path, data, count in [
        ("login", dict(email=h.EMAIL, password=token_urlsafe(24)), 2),
        ("forgot-password", dict(email=h.EMAIL), 3),
        ("resend-verification", dict(email=h.EMAIL), 3),
    ]:
        for _ in range(count):
            assert (await c.post("auth/" + path, json=data)).status_code in (401, 202)
        result = await c.post("auth/" + path, json=data)
        assert result.status_code == 429 and int(result.headers["Retry-After"]) > 0
    app.state.settings.register_ip_limit = 1
    for ip, status in [("192.0.2.1", 202), ("192.0.2.2", 429)]:
        assert (
            await c.post("auth/register", json=h.REGISTRATION, headers={"X-Forwarded-For": ip})
        ).status_code == status


async def test_refresh_limiter_and_upstash_outage(c, app, engine, monkeypatch):
    h.account(engine)
    app.state.settings.refresh_limit = 1
    await h.login(c)
    assert (await c.post("auth/refresh")).status_code == 200
    assert (await c.post("auth/refresh")).status_code == 429

    class Cache:
        def eval(self, script, keys, args):
            assert "INCR" in script and "EXPIRE" in script
            assert keys[0].startswith("fintrack-ai:test:") and h.EMAIL not in keys[0]
            raise ConnectionError

    monkeypatch.setattr(app.state.limiter, "redis", Cache())
    assert (await c.post("auth/forgot-password", json={"email": h.EMAIL})).status_code == 503


async def test_insecure_configuration_rejected():
    for options in (
        dict(app_env="production"),
        dict(cookie_samesite="none"),
        dict(jwt_algorithm="none"),
        dict(jwt_secret_key="x" * 64),
        dict(upstash_redis_rest_url="http://example.com"),
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **options)
