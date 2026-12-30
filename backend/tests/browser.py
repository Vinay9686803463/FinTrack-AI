"""Run Playwright with a private database, mail directory and loopback-only API."""

import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import uvicorn
from alembic import command
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.logging import logger
from app.db.seed import seed_categories
from app.models import Account, Category
from app.services.ai_service import AIService, MockAIProvider
from app.services.finance_service import local_date
from tests.auth_helpers import EMAIL, PASSWORD, account, test_app
from tests.conftest import alembic_config
from tests.planning_data import sample_expenses
from tests.postgres import fresh_database, private_cluster

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def google_exchange(_cfg, code, _flow):
    # Only the provider is simulated. The API still signs and validates state,
    # handles the callback and creates the session against the disposable DB.
    if code != "fintrack-browser-test":
        raise ValueError("Unknown test authorization code")
    return {"sub": "google-browser-test", "email": "google@example.com", "name": "Google Reader"}


def main() -> None:
    with (
        private_cluster() as server,
        fresh_database(server) as url,
        TemporaryDirectory(dir=server.query["host"]) as inbox,
        TemporaryDirectory(dir=server.query["host"]) as receipts,
        socket.socket() as sock,
        patch("app.services.google_auth_service.exchange", google_exchange),
    ):
        engine = create_engine(url, poolclass=NullPool)
        with engine.connect() as conn:
            command.upgrade(alembic_config(conn), "head")
        with Session(engine) as db, db.begin():
            assert seed_categories(db) == 30
        owner = account(engine)
        # Only this disposable database receives the synthetic administrator.
        account(engine, email="admin@example.com", role="ADMIN", full_name="Test Administrator")
        with Session(engine) as db, db.begin():
            bank = Account(user_id=owner, name="Bank", account_type="BANK", opening_balance=10000)
            db.add(bank)
            db.flush()
            rent = db.scalar(select(Category.id).where(Category.name == "Rent"))
            sample_expenses(db, owner, bank.id, rent, local_date("Asia/Kolkata"))
        sock.bind(("127.0.0.1", 0))
        api = f"http://127.0.0.1:{sock.getsockname()[1]}"
        web = "http://127.0.0.1:5184"
        app = test_app(
            engine,
            frontend_url=web,
            backend_url=api,
            cors_origins=[web],
            google_client_id="browser-test-client",
            google_client_secret=token_urlsafe(32),
            receipt_storage_dir=Path(receipts),
            # Private disposable harness: loopback registrations/logins from the full
            # browser suite share one IP; production keeps its strict defaults.
            register_ip_limit=200,
            login_ip_limit=500,
            verify_ip_limit=500,
            reset_ip_limit=200,
            google_ip_limit=200,
        )
        logger.setLevel("WARNING")
        app.state.mail.capture = Path(inbox)
        # Automated E2E environment: use the mock AI provider so chat flows
        # can be exercised without live Gemini credentials or API costs.
        settings = app.state.settings.model_copy(update={"gemini_api_key": SecretStr("test-key")})
        app.state.settings = settings
        app.state.ai = AIService(settings, provider=MockAIProvider(text="Mock AI response."))
        config = uvicorn.Config(app, access_log=False, proxy_headers=False, log_level="warning")
        service = uvicorn.Server(config)
        thread = Thread(target=service.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            env = {
                key: os.environ[key]
                for key in ("HOME", "PATH", "LANG", "TMPDIR")
                if key in os.environ
            }
            env.update(
                VITE_API_BASE_URL=f"{api}/api/v1",
                FINTRACK_TEST_INBOX=inbox,
                FINTRACK_SAMPLE_EMAIL=EMAIL,
                FINTRACK_SAMPLE_PASSWORD=PASSWORD,
                FINTRACK_CHROME=shutil.which("google-chrome") or "",
            )
            subprocess.run(
                [FRONTEND / "node_modules/.bin/playwright", "test", *sys.argv[1:]],
                cwd=FRONTEND,
                env=env,
                check=True,
            )
        finally:
            service.should_exit = True
            thread.join()
            engine.dispose()


if __name__ == "__main__":
    main()
