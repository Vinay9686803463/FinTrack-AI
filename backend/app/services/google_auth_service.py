"""Google authorization code flow; provider tokens never cross the API boundary."""

from datetime import UTC, datetime, timedelta
from secrets import compare_digest
from uuid import UUID

import httpx
import jwt
from authlib.oauth2.rfc6749.parameters import prepare_grant_uri
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from fastapi import HTTPException, Response
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import digest, opaque_token
from app.models import RefreshToken, User, UserSettings
from app.repositories.token_repository import active_sessions
from app.repositories.user_repository import audit, by_email, lock_user
from app.schemas.auth import Email
from app.schemas.user import FullName
from app.services.registration_policy import registration_enabled
from app.services.token_service import new_tab

FLOW_COOKIE = "fintrack_google"
CALLBACK_PATH = "/api/v1/auth/google/callback"
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_KEYS = "https://www.googleapis.com/oauth2/v3/certs"
_PROVIDER_ERRORS = frozenset(
    {
        "access_denied",
        "invalid_client",
        "invalid_grant",
        "invalid_request",
        "invalid_scope",
        "redirect_uri_mismatch",
        "server_error",
        "temporarily_unavailable",
        "unauthorized_client",
        "unsupported_grant_type",
    }
)


def flow_cookie(state: str) -> str:
    # Two tabs can be at Google's account chooser simultaneously.
    return f"{FLOW_COOKIE}_{digest(state)[:32]}"


class InvalidFlow(ValueError):
    """The callback does not match a pending authorization flow."""


class InvalidClaims(ValueError):
    """The signed identity does not meet the required claim checks."""


class ProviderFailure(Exception):
    """Only fixed diagnostic fields may leave the provider client."""

    def __init__(
        self, stage: str, *, status: int | None = None, code: object = None, timeout: bool = False
    ):
        super().__init__(stage)
        self.timeout = timeout
        self.diagnostics: dict[str, str | int] = {"stage": stage}
        if status is not None:
            self.diagnostics["http_status"] = status
        if isinstance(code, str) and code in _PROVIDER_ERRORS:
            self.diagnostics["provider_error"] = code


def failure_category(exc: Exception) -> str:
    """Log fixed categories only, never provider messages or individual account states."""
    if isinstance(exc, InvalidFlow):
        return "invalid_flow"
    if isinstance(exc, (InvalidClaims, ValidationError)):
        return "invalid_claims"
    if isinstance(exc, jwt.PyJWTError):
        return "invalid_token"
    if isinstance(exc, ProviderFailure):
        return "provider_timeout" if exc.timeout else "provider_error"
    if isinstance(exc, httpx.TimeoutException):
        return "provider_timeout"
    if isinstance(exc, httpx.HTTPError):
        return "provider_error"
    if isinstance(exc, ValueError):
        return "denied"
    return "unexpected"


def begin(
    cfg: Settings,
    response: Response,
    *,
    user_id: UUID | None = None,
    session_id: UUID | None = None,
) -> str:
    if not cfg.google_enabled:
        raise HTTPException(503, "Google sign-in is unavailable.")
    state, nonce, verifier = opaque_token(), opaque_token(), opaque_token()
    flow = jwt.encode(
        {
            "state": state,
            "nonce": nonce,
            "verifier": verifier,
            "tab": new_tab(response),
            "aud": "fintrack-google-flow",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "link": str(user_id) if user_id else None,
            "sid": str(session_id) if session_id else None,
        },
        cfg.signing_key,
        algorithm=cfg.jwt_algorithm,
    )
    response.set_cookie(
        flow_cookie(state),
        flow,
        path=CALLBACK_PATH,
        httponly=True,
        samesite="lax",
        secure=cfg.cookie_secure,
        max_age=300,
    )
    return prepare_grant_uri(
        GOOGLE_AUTH,
        cfg.google_client_id,
        "code",
        redirect_uri=cfg.google_callback,
        scope="openid email profile",
        state=state,
        nonce=nonce,
        prompt="select_account",
        code_challenge=create_s256_code_challenge(verifier),
        code_challenge_method="S256",
    )


def _provider_json(client: httpx.Client, *, token_form: dict | None = None) -> dict:
    stage = "token_exchange" if token_form is not None else "signing_keys"
    try:
        if token_form is not None:
            response = client.post(GOOGLE_TOKEN, data=token_form)
        else:
            response = client.get(GOOGLE_KEYS)
    except httpx.TimeoutException:
        raise ProviderFailure(stage, timeout=True) from None
    except httpx.HTTPStatusError as exc:
        response = exc.response
    except httpx.HTTPError:
        raise ProviderFailure(stage) from None

    # A provider or intermediary can return HTML, a nested error object, or
    # even an OAuth error with HTTP 200. Never forward the response or its text.
    try:
        body = response.json()
    except (ValueError, RecursionError):
        raise ProviderFailure(stage, status=response.status_code) from None
    if not isinstance(body, dict):
        raise ProviderFailure(stage, status=response.status_code)
    if response.status_code != 200 or "error" in body:
        raise ProviderFailure(stage, status=response.status_code, code=body.get("error"))
    return body


def exchange(cfg: Settings, code: str, flow: dict) -> dict:
    with httpx.Client(timeout=8, trust_env=False) as client:
        result = _provider_json(
            client,
            token_form={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": flow["verifier"],
                "client_id": cfg.google_client_id,
                "client_secret": cfg.google_client_secret.get_secret_value(),
                "redirect_uri": cfg.google_callback,
            },
        )
        encoded = result.get("id_token")
        if not isinstance(encoded, str) or not encoded:
            raise ProviderFailure("token_exchange", status=200)
        kid = jwt.get_unverified_header(encoded).get("kid")
        if not isinstance(kid, str) or not kid:
            raise jwt.InvalidTokenError("Missing signing key ID")
        keys = _provider_json(client).get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, dict) for k in keys):
        raise ProviderFailure("signing_keys", status=200)
    key = next((k for k in keys if k.get("kid") == kid and k.get("kty") == "RSA"), None)
    if key is None:
        raise jwt.InvalidTokenError("Unknown signing key ID")
    try:
        signing_key = jwt.PyJWK.from_dict(key).key
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise ProviderFailure("signing_keys", status=200) from None
    claims = jwt.decode(
        encoded,
        signing_key,
        algorithms=["RS256"],
        issuer=["accounts.google.com", "https://accounts.google.com"],
        audience=cfg.google_client_id,
        options={
            "require": ["iss", "sub", "aud", "exp", "iat", "nonce", "email"],
            "strict_aud": True,
        },
    )
    if (
        not isinstance(claims["nonce"], str)
        or not claims["nonce"].isascii()
        or not compare_digest(claims["nonce"], flow["nonce"])
        or claims.get("email_verified") is not True
        or not claims["sub"]
        or claims.get("azp", cfg.google_client_id) != cfg.google_client_id
    ):
        raise InvalidClaims("Invalid Google claims")
    return claims


def complete(db: Session, cfg: Settings, state: str, code: str, cookie: str) -> tuple[User, str]:
    try:
        flow = jwt.decode(
            cookie,
            cfg.signing_key,
            algorithms=[cfg.jwt_algorithm],
            audience="fintrack-google-flow",
            options={"require": ["exp", "state", "nonce", "verifier", "tab"]},
        )
    except jwt.PyJWTError:
        # An expired or stale flow cookie is a pending-flow problem, not a bad
        # Google ID token; keep the sanitized reason category accurate.
        raise InvalidFlow("Invalid Google flow cookie") from None
    if (
        not cfg.google_enabled
        or not code
        or not state.isascii()
        or not compare_digest(state, flow["state"])
    ):
        raise InvalidFlow("Invalid Google flow")
    claims = exchange(cfg, code, flow)
    subject = claims["sub"]
    email = TypeAdapter(Email).validate_python(claims["email"])
    if flow["link"]:
        user = lock_user(db, UUID(flow["link"]))
        if (
            not user
            or user.google_id
            or user.email != email
            or not user.is_verified
            or not db.scalar(
                active_sessions(user.id).where(RefreshToken.session_id == UUID(flow["sid"]))
            )
        ):
            raise ValueError("Link confirmation required")
        user.google_id = subject
        audit(db, user, "UPDATE")
    else:
        user = db.scalar(select(User).where(User.google_id == subject).with_for_update())
        if not user:
            if by_email(db, email):
                raise ValueError("Sign in to link accounts")
            if not registration_enabled(db):
                raise ValueError("New registrations are paused.")
            user = User(
                email=email,
                google_id=subject,
                is_verified=True,
                full_name=TypeAdapter(FullName).validate_python(claims.get("name") or email),
                settings=UserSettings(),
            )
            db.add(user)
            db.flush()
            audit(db, user, "CREATE")
    if not user.is_active or not user.is_verified:
        raise ValueError("Account unavailable")
    return user, flow["tab"]
