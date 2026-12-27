"""Validate environment configuration without printing secret values.

Run from backend/: python -m app.core.config_check [--no-env-file]
"""

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings


def _safe_errors(exc: ValidationError) -> list[str]:
    lines: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ()) if part != "__root__")
        location = location or "settings"
        kind = error.get("type", "invalid")
        if kind == "value_error":
            cause = error.get("ctx", {}).get("error")
            message = str(cause) if cause else "invalid configuration"
        elif kind == "missing":
            message = "required value is missing"
        else:
            message = "invalid value"
        lines.append(f"{location}: {message}")
    return lines


def load_settings(*, no_env_file: bool = False, env_file: Path | None = None) -> Settings:
    if no_env_file:
        return Settings(_env_file=None)
    if env_file is not None:
        return Settings(_env_file=env_file)
    return Settings()


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--no-env-file", action="store_true")
    args = parser.parse_args(argv)
    if args.env_file and args.no_env_file:
        parser.error("Choose either --env-file or --no-env-file")
    try:
        settings = load_settings(no_env_file=args.no_env_file, env_file=args.env_file)
    except ValidationError as exc:
        print("Configuration invalid:")
        for line in _safe_errors(exc):
            print(f"- {line}")
        return 1
    print(f"Configuration valid for app_env={settings.app_env}.")
    print(
        "Integrations configured: "
        f"google={'yes' if settings.google_enabled else 'no'}, "
        f"gemini={'yes' if settings.gemini_api_key else 'no'}, "
        f"email={'yes' if settings.smtp_host else 'no'}, "
        f"redis={'yes' if settings.upstash_redis_rest_url else 'no'}, "
        f"storage={settings.receipt_storage_backend}, "
        f"cron={'yes' if settings.cron_secret else 'no'}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
