"""Idempotent development launcher for FinTrack AI and its private cluster."""

import os
from argparse import ArgumentParser
from socket import SO_REUSEADDR, SOL_SOCKET, socket

import httpx
import uvicorn

from app import __version__
from app.core.config import Settings
from app.core.logging import logger
from app.db.local_cluster import (
    LIBPQ_OVERRIDES,
    ROOT,
    LocalClusterError,
    ensure_cluster,
    initialize_new_cluster,
)
from app.main import create_app

PORT = 8001
HOST = "127.0.0.1"


def port_available() -> bool:
    with socket() as sock:
        sock.setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, PORT))
        except OSError:
            return False
    return True


def existing_fintrack_api() -> bool:
    try:
        response = httpx.get(f"http://{HOST}:{PORT}/api/health", timeout=0.75, trust_env=False)
        data = response.json()
        return (
            response.status_code == 200
            and data.get("service") == "FinTrack AI API"
            and data.get("version") == __version__
        )
    except (httpx.HTTPError, ValueError):
        return False


def main() -> None:
    parser = ArgumentParser(
        description="Start FinTrack AI with its private local PostgreSQL cluster."
    )
    parser.add_argument("--reload", action="store_true", help="Enable Uvicorn auto-reload.")
    parser.add_argument(
        "--init", action="store_true", help="Create a brand-new private cluster when none exists."
    )
    args = parser.parse_args()

    cfg = Settings()
    if cfg.app_env != "development":
        raise SystemExit("This launcher requires development mode.")
    if any(os.getenv(key) for key in LIBPQ_OVERRIDES):
        raise SystemExit("Remove libpq connection overrides first.")

    # Explicit database configuration is authoritative: never create or
    # overwrite it. Only bootstrap the private cluster when URLs are blank.
    if not (cfg.database_url or cfg.direct_database_url):
        try:
            if args.init and not ROOT.exists():
                initialize_new_cluster(ROOT)
            else:
                ensure_cluster()
        except LocalClusterError:
            logger.warning("db.local.unavailable")
            raise SystemExit(
                "Private local database is unavailable or failed verification."
            ) from None

    if not port_available():
        if existing_fintrack_api():
            print("FinTrack AI is already serving this database on port 8001.")
            return
        raise SystemExit(
            f"Port {PORT} is in use by another process. Stop only your own service and retry."
        )

    print("FinTrack AI development stack ready; private PostgreSQL cluster left running on exit.")
    uvicorn.run(
        create_app(cfg),
        host=HOST,
        port=PORT,
        reload=args.reload,
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
