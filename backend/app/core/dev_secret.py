"""Initialize a private development signing key, preserving other settings."""

import os
import secrets
from pathlib import Path

from dotenv import dotenv_values, set_key


def main() -> None:
    path = Path(__file__).resolve().parents[2] / ".env"
    if path.is_symlink():
        raise SystemExit("Expected a local backend/.env file.")
    values = dotenv_values(path)
    if os.getenv("APP_ENV", values.get("APP_ENV") or "development") != "development":
        raise SystemExit("Development only.")
    if os.getenv("JWT_SECRET_KEY") or values.get("JWT_SECRET_KEY"):
        return
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    set_key(path, "JWT_SECRET_KEY", secrets.token_urlsafe(64))
    path.chmod(0o600)


if __name__ == "__main__":
    main()
