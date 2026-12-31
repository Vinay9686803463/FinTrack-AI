import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from psycopg import Error as PsycopgError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import DB, Bearer, Config, Verified, csrf, require_admin
from app.core.logging import logger
from app.core.rate_limit import client_ip
from app.core.security import read_access_token, unauthorized
from app.models import PasswordResetToken, RefreshToken, User
from app.repositories.token_repository import active_sessions, revoke
from app.repositories.user_repository import audit, lock_user
from app.schemas.auth import (
    AuthResponse,
    ChangePassword,
    ConfirmPassword,
    EmailRequest,
    Login,
    Register,
    ResetPassword,
    SessionInfo,
    Verification,
)
from app.schemas.user import UserResponse
from app.services import auth_service as auth
from app.services import google_auth_service as google
from app.services import token_service as tokens

router = APIRouter(prefix="/auth", tags=["Authentication"], dependencies=[Depends(csrf)])
ACCEPTED = {"message": "If eligible, you’ll receive an email shortly."}


@router.get("/config")
def configuration(request: Request, cfg: Config) -> dict[str, bool]:
    return {
        "google_enabled": cfg.google_enabled,
        "has_session": tokens.current_cookie(request) is not None,
    }


@router.post("/register", status_code=202)
def register(data: Register, request: Request, cfg: Config, db: DB, tasks: BackgroundTasks):
    request.app.state.limiter.take("register", client_ip(request), cfg.register_ip_limit, 3600)
    auth.register(db, data, request.app.state.mail, tasks)
    return ACCEPTED


@router.post("/login")
def login(data: Login, request: Request, response: Response, cfg: Config, db: DB) -> AuthResponse:
    limiter = request.app.state.limiter
    limiter.take("login-ip", client_ip(request), cfg.login_ip_limit, 900)
    result = auth.login(db, data, cfg, response, limiter)
    tokens.prune_cookies(request, response, cfg)
    return result


@router.post("/refresh")
def refresh(request: Request, response: Response, cfg: Config, db: DB) -> AuthResponse:
    name = tokens.current_cookie(request)
    if not name:
        raise unauthorized()
    limiter = request.app.state.limiter
    limiter.take("refresh-ip", client_ip(request), cfg.refresh_limit * 10, 60)
    return tokens.rotate(db, name, request.cookies[name], cfg, response, limiter)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, cfg: Config, db: DB, auth_header: Bearer):
    # Sign Out is browser-wide, as is the client's logout broadcast. Include
    # rotated cookies so a concurrent refresh cannot leave a live successor.
    cookies = tokens.browser_sessions(db, request)
    sessions = set(cookies.values())
    if auth_header:
        try:
            sessions.add(read_access_token(cfg, auth_header.credentials))
        except HTTPException:
            if not sessions:
                raise
    for uid, sid in sorted(sessions):
        user = lock_user(db, uid)
        if user and revoke(db, uid, sid):
            audit(db, user, "LOGOUT", session_id=sid)
    db.commit()
    for name in cookies:
        tokens.clear_cookie(response, cfg, name)


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, user: Verified, db: DB):
    revoke(db, user.id)
    audit(db, user, "LOGOUT")
    tokens.clear_user_cookies(db, request, response, user.id)
    db.commit()


@router.get("/me", response_model=UserResponse)
def me(user: Verified):
    return user


@router.get("/sessions")
def sessions(request: Request, user: Verified, db: DB) -> list[SessionInfo]:
    return [
        SessionInfo(
            session_id=row.session_id,
            current=row.session_id == request.state.session_id,
            expires_at=row.expires_at,
            session_started_at=row.session_started_at,
            last_activity_at=row.last_activity_at,
        )
        for row in db.scalars(
            active_sessions(user.id).order_by(RefreshToken.last_activity_at.desc())
        )
    ]


@router.delete("/sessions/{session_id}", status_code=204)
def end_session(session_id: UUID, request: Request, response: Response, user: Verified, db: DB):
    if not revoke(db, user.id, session_id):
        raise HTTPException(404, "Session not found.")
    audit(db, user, "LOGOUT", session_id=session_id)
    tokens.clear_user_cookies(db, request, response, user.id, session_id)
    db.commit()


@router.post("/verify-email", status_code=204)
def verify_email(data: Verification, request: Request, db: DB, tasks: BackgroundTasks, cfg: Config):
    request.app.state.limiter.take("verify-ip", client_ip(request), cfg.verify_ip_limit, 900)
    auth.verify_email(db, data.token.get_secret_value(), request.app.state.mail, tasks)


def send_link(data: EmailRequest, request: Request, db: DB, tasks: BackgroundTasks, recovery: bool):
    cfg = request.app.state.settings
    limiter = request.app.state.limiter
    kind = "forgot" if recovery else "resend"
    limiter.take(kind + "-ip", client_ip(request), cfg.recovery_ip_limit, 3600)
    limiter.take(kind, data.email, cfg.recovery_limit, 3600)
    auth.request_link(db, data.email, request.app.state.mail, tasks, recovery=recovery)
    return ACCEPTED


@router.post("/resend-verification", status_code=202)
def resend(data: EmailRequest, request: Request, db: DB, tasks: BackgroundTasks):
    return send_link(data, request, db, tasks, False)


@router.post("/forgot-password", status_code=202)
def forgot_password(data: EmailRequest, request: Request, db: DB, tasks: BackgroundTasks):
    return send_link(data, request, db, tasks, True)


@router.post("/reset-password", status_code=204)
def reset_password(
    data: ResetPassword,
    request: Request,
    response: Response,
    db: DB,
    cfg: Config,
    tasks: BackgroundTasks,
):
    request.app.state.limiter.take("reset-ip", client_ip(request), cfg.reset_ip_limit, 900)
    user = tokens.consume_link(db, PasswordResetToken, data.token.get_secret_value())
    tokens.clear_user_cookies(db, request, response, user.id)
    auth.replace_password(db, user, data.password.get_secret_value(), request.app.state.mail, tasks)


@router.post("/change-password", status_code=204)
def change_password(
    data: ChangePassword,
    request: Request,
    response: Response,
    db: DB,
    cfg: Config,
    user: Verified,
    tasks: BackgroundTasks,
):
    auth.confirm_password(
        db, user, data.current_password.get_secret_value(), request.app.state.limiter, cfg
    )
    tokens.clear_user_cookies(db, request, response, user.id)
    auth.replace_password(db, user, data.password.get_secret_value(), request.app.state.mail, tasks)


@router.get("/google")
def google_start(request: Request, cfg: Config):
    request.app.state.limiter.take("google", client_ip(request), cfg.google_ip_limit, 900)
    response = Response(status_code=303)
    response.headers["Location"] = google.begin(cfg, response)
    return response


@router.post("/google")
def google_sign_in(request: Request, response: Response, cfg: Config):
    # The SPA must receive its tab key before navigating away to Google.
    request.app.state.limiter.take("google", client_ip(request), cfg.google_ip_limit, 900)
    return {"url": google.begin(cfg, response)}


@router.post("/google/link")
def google_link(
    data: ConfirmPassword, request: Request, response: Response, user: Verified, db: DB, cfg: Config
):
    auth.confirm_password(
        db, user, data.current_password.get_secret_value(), request.app.state.limiter, cfg
    )
    return {
        "url": google.begin(cfg, response, user_id=user.id, session_id=request.state.session_id)
    }


def _google_db_error(request_id: str, stage: str, exc: Exception) -> None:
    # SQLAlchemy exceptions can contain SQL, bound parameters and driver details.
    driver = getattr(exc, "orig", exc)
    state = getattr(driver, "sqlstate", None) or getattr(driver, "pgcode", None)
    fields = {"request_id": request_id, "stage": stage, "exception_type": type(exc).__name__}
    if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state):
        fields["sqlstate"] = state
    logger.error("auth.google_db_error", extra=fields)


def _rollback_google(db: Session, request_id: str) -> bool:
    try:
        db.rollback()
        return True
    except Exception as exc:
        _google_db_error(request_id, "rollback", exc)
        return False


def _audit_google_denial(db: Session, request_id: str) -> None:
    # Never commit a pending account/link/session write alongside a denial.
    if not _rollback_google(db, request_id):
        return
    try:
        audit(db, None, "LOGIN", outcome="DENIED")
        db.commit()
    except Exception as exc:
        _google_db_error(request_id, "denial_audit", exc)
        _rollback_google(db, request_id)


@router.get("/google/callback")
def google_callback(request: Request, cfg: Config, db: DB, state: str = "", code: str = ""):
    request.app.state.limiter.take("google-callback", client_ip(request), cfg.google_ip_limit, 900)
    destination = f"{cfg.frontend_url}auth/google/callback"
    response = RedirectResponse(destination, status_code=303)
    flow_cookie = google.flow_cookie(state)
    try:
        params = request.query_params
        if (
            "error" in params
            or len(params.getlist("state")) != 1
            or len(params.getlist("code")) != 1
        ):
            raise google.InvalidFlow("Cancelled or ambiguous Google callback")
        user, name = google.complete(db, cfg, state, code, request.cookies.get(flow_cookie, ""))
        tokens.prune_cookies(request, response, cfg)
        tokens.start_session(db, user, cfg, response, cookie_name=name)
    except Exception as exc:
        request_id = request.state.request_id
        reason = google.failure_category(exc)
        fields: dict[str, str | int] = {"request_id": request_id, "reason": reason}
        if isinstance(exc, google.ProviderFailure):
            fields.update(exc.diagnostics)
        logger.warning("auth.google_denied", extra=fields)
        if isinstance(exc, (SQLAlchemyError, PsycopgError)):
            _google_db_error(request_id, "authentication", exc)
        _audit_google_denial(db, request_id)
        # Discard all pending success headers. Only a fixed category reaches the SPA.
        response = RedirectResponse(f"{destination}?error=denied&reason={reason}", status_code=303)
    response.delete_cookie(
        flow_cookie,
        path=google.CALLBACK_PATH,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
    )
    return response


@router.get("/admin-check")
def admin_check(user: Annotated[User, Depends(require_admin)]):
    return {"role": user.role}
