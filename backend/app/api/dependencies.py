from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import read_access_token, unauthorized
from app.db.dependencies import get_db
from app.models import RefreshToken, User
from app.repositories.token_repository import active_sessions
from app.repositories.user_repository import lock_user

DB = Annotated[Session, Depends(get_db)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def settings(request: Request) -> Settings:
    return request.app.state.settings


Config = Annotated[Settings, Depends(settings)]


def csrf(request: Request, cfg: Config) -> None:
    """An exact Origin and a non-simple header force a successful CORS preflight."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    if request.headers.getlist("origin") not in [
        [o] for o in cfg.allowed_origins
    ] or request.headers.getlist("x-fintrack-csrf") != ["1"]:
        raise HTTPException(403, "Request origin or CSRF header rejected.")


def get_current_user(request: Request, db: DB, cfg: Config, auth: Bearer) -> User:
    if not auth:
        raise unauthorized()
    uid, sid = read_access_token(cfg, auth.credentials)
    user = db.get(User, uid) if request.method == "GET" else lock_user(db, uid)
    session = db.scalar(active_sessions(uid).where(RefreshToken.session_id == sid))
    if not user or not session:
        raise unauthorized()
    request.state.session_id = sid
    return user


def get_current_active_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_active:
        raise unauthorized()
    return user


def get_verified_user(user: Annotated[User, Depends(get_current_active_user)]) -> User:
    if not user.is_verified:
        raise HTTPException(403, "Email verification required.")
    return user


Verified = Annotated[User, Depends(get_verified_user)]


def workflow_limit(request: Request, user: Verified):
    request.app.state.limiter.take("workflows", str(user.id), 240, 60)


def require_admin(user: Verified) -> User:
    if user.role != "ADMIN":
        raise HTTPException(403, "Administrator role required.")
    return user
