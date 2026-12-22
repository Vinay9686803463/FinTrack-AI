from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.api.dependencies import DB, Bearer, Config, Verified, csrf, require_admin
from app.core.rate_limit import client_ip
from app.core.security import read_access_token, unauthorized
from app.models import PasswordResetToken, RefreshToken, User
from app.repositories.token_repository import active_sessions, locked_token, revoke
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
from app.services import google_auth_service as gs
from app.services import google_auth_service as google
from app.services import token_service as tokens

router = APIRouter(prefix="/auth", tags=["Authentication"], dependencies=[Depends(csrf)])
ACCEPTED = {"message": "If eligible, you’ll receive an email shortly."}


@router.get("/config")
def configuration(request: Request, cfg: Config) -> dict[str, bool]:
    return {
        "google_enabled": cfg.google_enabled,
        "has_session": bool(request.cookies.get(tokens.COOKIE)),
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
    return auth.login(db, data, cfg, response, limiter)


@router.post("/refresh")
def refresh(request: Request, response: Response, cfg: Config, db: DB) -> AuthResponse:
    raw = request.cookies.get(tokens.COOKIE)
    if not raw:
        raise unauthorized()
    limiter = request.app.state.limiter
    limiter.take("refresh-ip", client_ip(request), cfg.refresh_limit * 10, 60)
    return tokens.rotate(db, raw, cfg, response, limiter)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, cfg: Config, db: DB, auth_header: Bearer):
    raw = request.cookies.get(tokens.COOKIE)
    if raw:
        user, token = locked_token(db, RefreshToken, raw)
        if token and user:
            if revoke(db, user.id, token.session_id):
                audit(db, user, "LOGOUT", session_id=token.session_id)
            db.commit()
    elif auth_header:
        uid, sid = read_access_token(cfg, auth_header.credentials)
        user = lock_user(db, uid)
        if user and revoke(db, uid, sid):
            audit(db, user, "LOGOUT", session_id=sid)
        db.commit()
    tokens.clear_cookie(response, cfg)


@router.post("/logout-all", status_code=204)
def logout_all(response: Response, user: Verified, cfg: Config, db: DB):
    revoke(db, user.id)
    audit(db, user, "LOGOUT")
    db.commit()
    tokens.clear_cookie(response, cfg)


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
def end_session(
    session_id: UUID, request: Request, response: Response, user: Verified, cfg: Config, db: DB
):
    if not revoke(db, user.id, session_id):
        raise HTTPException(404, "Session not found.")
    audit(db, user, "LOGOUT", session_id=session_id)
    db.commit()
    if session_id == request.state.session_id:
        tokens.clear_cookie(response, cfg)


@router.post("/verify-email", status_code=204)
def verify_email(data: Verification, request: Request, db: DB, tasks: BackgroundTasks):
    request.app.state.limiter.take("verify-ip", client_ip(request), 30, 900)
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
    request.app.state.limiter.take("reset-ip", client_ip(request), 30, 900)
    user = tokens.consume_link(db, PasswordResetToken, data.token.get_secret_value())
    auth.replace_password(db, user, data.password.get_secret_value(), request.app.state.mail, tasks)
    tokens.clear_cookie(response, cfg)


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
    auth.replace_password(db, user, data.password.get_secret_value(), request.app.state.mail, tasks)
    tokens.clear_cookie(response, cfg)


@router.get("/google")
def google_start(request: Request, cfg: Config):
    request.app.state.limiter.take("google", client_ip(request), 30, 900)
    response = Response(status_code=303)
    response.headers["Location"] = google.begin(cfg, response)
    return response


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


@router.get("/google/callback")
def google_callback(request: Request, cfg: Config, db: DB, state: str = "", code: str = ""):
    request.app.state.limiter.take("google-callback", client_ip(request), 30, 900)
    destination = f"{cfg.frontend_url}auth/google/callback"
    response = RedirectResponse(destination, status_code=303)
    response.delete_cookie(
        gs.FLOW_COOKIE,
        path=gs.CALLBACK_PATH,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
    )
    try:
        user = gs.complete(db, cfg, state, code, request.cookies.get(gs.FLOW_COOKIE, ""))
        from app.services import token_service as tokens
        tokens.start_session(db, user, cfg, response)
    except ValueError as e:
        # Map safe diagnostic reason codes — no secrets, cookies, or JWT values leaked
        reason = str(e)
        mapped = {
            gs.PROVIDER_INVALID_CLIENT: "invalid_client",
            gs.PROVIDER_INVALID_GRANT: "invalid_grant",
            gs.PROVIDER_REDIRECT_URI_MISMATCH: "redirect_uri_mismatch",
            gs.PROVIDER_INVALID_REQUEST: "invalid_request",
            gs.PROVIDER_NETWORK_ERROR: "network_error",
            gs.PROVIDER_TIMEOUT: "timeout",
            gs.PROVIDER_TLS_FAILURE: "tls_failure",
            gs.PROVIDER_PUBLIC_KEY_FAILURE: "public_key_failure",
            gs.REASON_MISSING_FLOW_COOKIE: "missing_flow_cookie",
            gs.REASON_INVALID_STATE: "invalid_state",
            gs.REASON_EXPIRED_FLOW: "expired_flow",
            gs.REASON_FAILED_TOKEN_EXCHANGE: "failed_token_exchange",
            gs.REASON_INVALID_CLAIMS: "invalid_claims",
            gs.REASON_EXISTING_ACCOUNT_CONFLICT: "existing_account_conflict",
            gs.REASON_ACCOUNT_LINKING_FAILURE: "account_linking_failure",
        }
        code = mapped.get(reason, "provider")
        db.rollback()
        audit(db, None, "LOGIN", outcome=code)
        db.commit()
        response.headers["Location"] = destination + f"?error=denied&reason={code}"
    except Exception:
        db.rollback()
        audit(db, None, "LOGIN", outcome="auth_error")
        db.commit()
        response.headers["Location"] = destination + "?error=denied&reason=provider"
    return response


@router.get("/admin-check")
def admin_check(user: Annotated[User, Depends(require_admin)]):
    return {"role": user.role}
