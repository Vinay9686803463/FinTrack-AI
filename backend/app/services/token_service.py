from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException, Response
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


def set_cookie(response: Response, cfg: Settings, raw: str, expiry: datetime) -> None:
    response.set_cookie(
        COOKIE,
        raw,
        path=COOKIE_PATH,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite=cfg.cookie_samesite,
        expires=expiry,
    )


def clear_cookie(response: Response, cfg: Settings) -> None:
    response.delete_cookie(
        COOKIE,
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
            token_hash=digest(raw),
        )
    )
    result = AuthResponse(
        access_token=access_token(cfg, user.id, sid, expiry), user=UserResponse.model_validate(user)
    )
    db.commit()
    set_cookie(response, cfg, raw, expiry)
    return result


def start_session(
    db: Session, user: User, cfg: Settings, response: Response, remember: bool = False
) -> AuthResponse:
    return _issue(db, user, cfg, response, remember=remember)


def rotate(
    db: Session, raw: str, cfg: Settings, response: Response, limiter: RateLimiter
) -> AuthResponse:
    received = datetime.now(UTC)
    user, token = locked_token(db, RefreshToken, raw)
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
    return _issue(db, user, cfg, response, previous=token)
