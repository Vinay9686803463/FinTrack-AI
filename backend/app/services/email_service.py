"""Post-commit delivery. Dev capture is private and never mounted by FastAPI."""

import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from uuid import uuid4

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.core.config import Settings
from app.core.logging import logger

_templates = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates" / "emails"),
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
)
_messages = {
    "verification": (
        "Confirm your email",
        "Verify email",
        "verify-email",
        "Confirm this address to finish setting up FinTrack AI. This link lasts 24 hours.",
    ),
    "welcome": (
        "Welcome to FinTrack AI",
        "Sign in",
        "login",
        "Your email is verified. You can now sign in to your account.",
    ),
    "reset": (
        "Reset your password",
        "Choose a new password",
        "reset-password",
        "Use this one-time link within 30 minutes. If you didn’t request it, ignore this email.",
    ),
    "changed": (
        "Your password changed",
        "Recover account",
        "forgot-password",
        "Your password was changed and all sessions were signed out. "
        "If this wasn’t you, recover your account now.",
    ),
}


class Mailer:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.outbox: list[EmailMessage] = []
        self.capture = None
        self.disabled = bool(getattr(settings, "preview_safe_mode", False))
        if settings.app_env == "development" and not settings.smtp_host:
            self.capture = Path(__file__).resolve().parents[2] / ".mail"

    def send(self, kind: str, recipient: str, token: str | None = None) -> None:
        cfg = self.settings
        subject, label, path, detail = _messages[kind]
        url = f"{cfg.frontend_url}{path}" + (f"#token={token}" if token else "")
        context = dict(subject=subject, detail=detail, label=label, url=url)
        try:
            message = EmailMessage()
            message["Subject"] = subject
            message["From"] = formataddr(
                (cfg.smtp_from_name, cfg.smtp_from_email or "dev@localhost")
            )
            message["To"] = recipient
            message.set_content(_templates.get_template("message.txt").render(context))
            message.add_alternative(
                _templates.get_template("message.html").render(context), subtype="html"
            )
            if self.disabled:
                logger.info("mail.preview_disabled", extra={"template": kind})
            elif self.capture:
                self.capture.mkdir(mode=0o700, exist_ok=True)
                target = self.capture / f"{uuid4().hex}.eml"
                with os.fdopen(
                    os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                ) as file:
                    file.write(message.as_bytes())
            elif cfg.app_env == "test":
                self.outbox.append(message)
            else:
                with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as smtp:
                    smtp.starttls(context=ssl.create_default_context())
                    if cfg.smtp_username:
                        smtp.login(cfg.smtp_username, cfg.smtp_password.get_secret_value())
                    smtp.send_message(message)
        except Exception:
            # No recipient, provider text, credentials or links in diagnostics.
            logger.error("mail.delivery_failed", extra={"template": kind})
