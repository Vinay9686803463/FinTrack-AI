import re
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.security import access_token, digest, opaque_token, unauthorized
from app.models import EmailVerificationToken, PasswordResetToken, RefreshToken, User
from app.repositories.token_repository import Link, invalidate_links, locked_token, revoke
from app.repositories.user_repository import audit
from app.schemas.auth import AuthResponse
from app.schemas.user import UserResponse

COOKIE = "fintrack_refresh"
COOKIE_PATH = "/api/v1/auth"
TAB_HEADER = "X-FinTrack-Tab"
MAX_BROWSER_SESSIONS = 16


def tab_cookie(key: str) -> str:
    # Only a one-way selector is shared by the browser's cookie jar.
    return f"{COOKIE}_{digest(key)[:32]}"


def new_tab(response: Response) -> str:
    key = opaque_token()
    response.headers[TAB_HEADER] = key
    return tab_cookie(key)


def current_cookie(request: Request) -> str | None:
    keys = request.headers.getlist(TAB_HEADER)
    if len(keys) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]{64}", keys[0]):
        return None
    name = tab_cookie(keys[0])
    return name if request.cookies.get(name) else None


def _browser_cookies(request: Request) -> list[str]:
    return [name for name in request.cookies if re.fullmatch(rf"{COOKIE}_[0-9a-f]{{32}}", name)]


def prune_cookies(request: Request, response: Response, cfg: Settings) -> None:
    # Closed tabs cannot reliably remove HttpOnly cookies. Bound the request
    # header even when the browser repeatedly restores its session cookies.
    if COOKIE in request.cookies:
        clear_cookie(response, cfg, COOKIE)
    for name in _browser_cookies(request)[: 1 - MAX_BROWSER_SESSIONS]:
        clear_cookie(response, cfg, name)


def browser_sessions(db: Session, request: Request) -> dict[str, tuple[UUID, UUID]]:
    """Map cookies to families for logout only, including the pre-tab cookie."""
    names = _browser_cookies(request)
    hashes = {digest(f"{name}:{request.cookies[name]}"): name for name in names}
    if COOKIE in request.cookies:
        hashes[digest(request.cookies[COOKIE])] = COOKIE
    if not hashes:
        return {}
    rows = db.execute(
        select(RefreshToken.token_hash, RefreshToken.user_id, RefreshToken.session_id).where(
            RefreshToken.token_hash.in_(hashes.keys())
        )
    )
    return {hashes[key]: (uid, sid) for key, uid, sid in rows}


def clear_user_cookies(
    db: Session, request: Request, response: Response, user_id: UUID, session_id: UUID | None = None
) -> None:
    for name, (uid, sid) in browser_sessions(db, request).items():
        if uid == user_id and (session_id is None or sid == session_id):
            clear_cookie(response, request.app.state.settings, name)


def set_cookie(response: Response, cfg: Settings, name: str, raw: str) -> None:
    response.set_cookie(
        name,
        raw,
        path=COOKIE_PATH,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite=cfg.cookie_samesite,
    )


def clear_cookie(response: Response, cfg: Settings, name: str) -> None:
    response.delete_cookie(
        name,
        path=COOKIE_PATH,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite=cfg.cookie_samesite,
    )


def issue_link(db: Session, model: Link, user: User) -> str:
    invalidate_links(db, model, user.id)
    raw = opaque_token()
    ttl = timedelta(hours=24) if model is EmailVerificationToken else timedelta(minutes=30)
    db.add(model(user_id=user.id, token_hash=digest(raw), expires_at=datetime.now(UTC) + ttl))
    return raw


def consume_link(db: Session, model: Link, raw: str) -> User:
    user, link = locked_token(db, model, raw)
    if (
        not user
        or not user.is_active
        or not link
        or link.used_at
        or link.expires_at <= datetime.now(UTC)
        or (model is PasswordResetToken and not user.is_verified)
    ):
        raise HTTPException(400, "This link is invalid or expired. Request another one.")
    invalidate_links(db, model, user.id)
    return user


def _issue(
    db: Session,
    user: User,
    cfg: Settings,
    response: Response,
    *,
    cookie_name: str,
    remember: bool = False,
    previous: RefreshToken | None = None,
) -> AuthResponse:
    now = datetime.now(UTC)
    raw = opaque_token()
    if previous:
        sid, start, expiry = previous.session_id, previous.session_started_at, previous.expires_at
        previous.rotated_at = previous.revoked_at = now
        db.flush()  # Release the partial unique slot before inserting the successor.
    else:
        sid, start = uuid4(), now
        days = cfg.remember_me_expire_days if remember else cfg.refresh_token_expire_days
        expiry = now + timedelta(days=days)
        user.last_login_at = now
        audit(db, user, "LOGIN", session_id=sid)
    db.add(
        RefreshToken(
            user_id=user.id,
            session_id=sid,
            session_started_at=start,
            last_activity_at=now,
            expires_at=expiry,
            # Bind the opaque value to its selector, even if a cookie is renamed.
            token_hash=digest(f"{cookie_name}:{raw}"),
        )
    )
    result = AuthResponse(
        access_token=access_token(cfg, user.id, sid, expiry), user=UserResponse.model_validate(user)
    )
    db.commit()
    set_cookie(response, cfg, cookie_name, raw)
    return result


def start_session(
    db: Session,
    user: User,
    cfg: Settings,
    response: Response,
    remember: bool = False,
    *,
    cookie_name: str | None = None,
) -> AuthResponse:
    return _issue(
        db, user, cfg, response, cookie_name=cookie_name or new_tab(response), remember=remember
    )


def rotate(
    db: Session, cookie_name: str, raw: str, cfg: Settings, response: Response, limiter: RateLimiter
) -> AuthResponse:
    received = datetime.now(UTC)
    user, token = locked_token(db, RefreshToken, f"{cookie_name}:{raw}")
    if not user or not token or not user.is_active or not user.is_verified:
        raise unauthorized()
    if token.revoked_at:
        if token.rotated_at:
            if received <= token.rotated_at:
                # A request already in flight must not set or clear the winner's cookie.
                raise HTTPException(409, "Concurrent session refresh.")
            revoke(db, user.id, token.session_id)
            audit(db, user, "LOGOUT", outcome="DENIED", session_id=token.session_id)
            db.commit()
        raise unauthorized()
    if token.expires_at <= datetime.now(UTC):
        raise unauthorized()
    limiter.take("refresh", str(token.session_id), cfg.refresh_limit, 60)
    return _issue(db, user, cfg, response, cookie_name=cookie_name, previous=token)
