import hashlib
import re
import secrets
import unicodedata
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException
from zxcvbn.frequency_lists import FREQUENCY_LISTS

from app.core.config import Settings

hasher = PasswordHasher(type=Type.ID, memory_cost=65536, time_cost=3, parallelism=2)
_dummy_hash = hasher.hash(secrets.token_urlsafe(32))
_common = frozenset(FREQUENCY_LISTS["passwords"])


def validate_password(password: str) -> None:
    # Normalize only for blocklist comparison. Hash the exact original string.
    value = unicodedata.normalize("NFKC", password).casefold().strip()
    compact = re.sub(r"[\W_]", "", value)
    stem = compact.rstrip("0123456789")
    if (
        len(password) < 15
        or len(password) > 256
        or len(set(value)) < 4
        or value in _common
        or compact in _common
        or (len(stem) >= 5 and stem in _common)
        or re.fullmatch(r"(.{1,12})\1+", value)
        or re.fullmatch(
            r"(?:password|letmein|qwerty|welcome|admin|iloveyou|fintrackai|\d)+", compact
        )
        or (compact and compact in ("abcdefghijklmnopqrstuvwxyz" * 10))
    ):
        raise ValueError("Use a less common passphrase of 15–256 characters")


def verify_password(encoded: str | None, password: str) -> bool:
    try:
        result = hasher.verify(encoded or _dummy_hash, password)
        return encoded is not None and result
    except (VerificationError, InvalidHashError):
        return False


def opaque_token() -> str:
    return secrets.token_urlsafe(48)


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def access_token(settings: Settings, user_id: UUID, session_id: UUID, expiry: datetime) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "jti": str(uuid4()),
            "type": "access",
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "iat": now,
            "exp": min(expiry, now + timedelta(minutes=settings.access_token_expire_minutes)),
        },
        settings.signing_key,
        algorithm=settings.jwt_algorithm,
    )


def unauthorized() -> HTTPException:
    return HTTPException(401, "Sign in again to continue.", headers={"WWW-Authenticate": "Bearer"})


def read_access_token(settings: Settings, token: str) -> tuple[UUID, UUID]:
    try:
        claims = jwt.decode(
            token,
            settings.signing_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": ["sub", "sid", "jti", "type", "iss", "aud", "iat", "exp"],
                "strict_aud": True,
            },
        )
        if claims["type"] != "access" or claims["exp"] <= claims["iat"]:
            raise ValueError
        UUID(claims["jti"])
        return UUID(claims["sub"]), UUID(claims["sid"])
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError, OverflowError):
        raise unauthorized() from None
