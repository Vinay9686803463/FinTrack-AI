from fastapi import BackgroundTasks, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.security import hasher, verify_password
from app.models import EmailVerificationToken, Notification, PasswordResetToken, User, UserSettings
from app.repositories.token_repository import invalidate_links, revoke
from app.repositories.user_repository import audit, by_email
from app.schemas.auth import AuthResponse, Login, Register
from app.services.email_service import Mailer
from app.services.registration_policy import registration_enabled
from app.services.token_service import consume_link, issue_link, start_session


def register(db: Session, data: Register, mail: Mailer, tasks: BackgroundTasks) -> None:
    if not registration_enabled(db):
        raise HTTPException(403, "New registrations are paused.")
    # Perform the expensive work for both paths. The database arbitrates races.
    user = User(
        email=data.email,
        full_name=data.full_name,
        settings=UserSettings(),
        password_hash=hasher.hash(data.password.get_secret_value()),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig.diag, "constraint_name", None) != "uq_users_email":
            raise
        return
    raw = issue_link(db, EmailVerificationToken, user)
    audit(db, user, "CREATE")
    db.commit()
    tasks.add_task(mail.send, "verification", user.email, raw)


def login(
    db: Session, data: Login, cfg: Settings, response: Response, limiter: RateLimiter
) -> AuthResponse:
    reservation = limiter.take("login", data.email, cfg.login_limit, 900)
    user = by_email(db, data.email, lock=True)
    secret = data.password.get_secret_value()
    valid = verify_password(user.password_hash if user else None, secret)
    if not valid or not user.is_active or not user.is_verified:
        audit(db, user, "LOGIN", outcome="FAILURE")
        db.commit()
        raise HTTPException(
            401, "Check your email and password, and verify your email before signing in."
        )
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hasher.hash(secret)
    limiter.refund(reservation)
    return start_session(db, user, cfg, response, data.remember_me)


def request_link(
    db: Session, email: str, mail: Mailer, tasks: BackgroundTasks, *, recovery: bool
) -> None:
    user = by_email(db, email, lock=True)
    if not user or not user.is_active or user.is_verified != recovery:
        return
    if recovery and not user.password_hash:
        return
    raw = issue_link(db, PasswordResetToken if recovery else EmailVerificationToken, user)
    db.commit()
    tasks.add_task(mail.send, "reset" if recovery else "verification", user.email, raw)


def verify_email(db: Session, raw: str, mail: Mailer, tasks: BackgroundTasks) -> None:
    user = consume_link(db, EmailVerificationToken, raw)
    user.is_verified = True
    audit(db, user, "UPDATE")
    db.commit()
    tasks.add_task(mail.send, "welcome", user.email)


def confirm_password(
    db: Session, user: User, current: str, limiter: RateLimiter, cfg: Settings
) -> None:
    key = limiter.take("confirm", str(user.id), cfg.login_limit, 900)
    if not verify_password(user.password_hash, current):
        audit(db, user, "UPDATE", outcome="DENIED")
        db.commit()
        raise HTTPException(403, "Incorrect current password.")
    limiter.refund(key)


def replace_password(
    db: Session, user: User, password: str, mail: Mailer, tasks: BackgroundTasks
) -> None:
    user.password_hash = hasher.hash(password)
    invalidate_links(db, PasswordResetToken, user.id)
    revoke(db, user.id)
    db.add(
        Notification(
            user_id=user.id,
            notification_type="SYSTEM",
            entity_type="security",
            title="Password changed",
            message="If you did not change your password, recover your account immediately.",
        )
    )
    audit(db, user, "UPDATE")
    db.commit()
    tasks.add_task(mail.send, "changed", user.email)
