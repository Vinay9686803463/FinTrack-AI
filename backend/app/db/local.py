"""Explicit development launcher for a persistent, private PostgreSQL instance."""

import os
import shlex
import subprocess
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.seed import seed_categories
from app.main import create_app

BACKEND = Path(__file__).resolve().parents[2]


def initialize(owner: URL) -> None:
    server = create_engine(owner.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        conn.exec_driver_sql("CREATE DATABASE fintrack_dev")
        conn.exec_driver_sql("CREATE ROLE fintrack_app LOGIN")
    server.dispose()
    engine = create_engine(owner, hide_parameters=True)
    with engine.begin() as conn:
        config = Config(str(BACKEND / "alembic.ini"))
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
        with Session(conn) as db, db.begin():
            seed_categories(db)
        conn.exec_driver_sql(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO fintrack_app"
        )
        conn.exec_driver_sql("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM fintrack_app")
    engine.dispose()


@contextmanager
def development_db():
    if any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGSERVICEFILE")):
        raise SystemExit("Remove libpq connection overrides first.")
    root = BACKEND / ".local-pg"
    data = root / "data"
    marker = root / "fintrack-initialized"
    if root.is_symlink() or data.is_symlink() or len(os.fsencode(root)) > 90:
        raise SystemExit("Use a short, private local path.")
    new = not root.exists()
    bindir = Path(subprocess.check_output(["pg_config", "--bindir"], text=True).strip())
    if new:
        root.mkdir(mode=0o700)
        subprocess.run(
            [
                bindir / "initdb",
                "-D",
                data,
                "--encoding=UTF8",
                "--locale=C",
                "--auth-local=trust",
                "--auth-host=reject",
                "-U",
                "fintrack_owner",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    elif not marker.is_file() or root.stat().st_mode & 0o077 or root.stat().st_uid != os.getuid():
        raise SystemExit("Refusing to use an unknown or non-private local cluster.")
    ctl = [bindir / "pg_ctl", "-D", data, "-w"]
    options = (
        f"-k {shlex.quote(str(root))} -c listen_addresses='' -c timezone=UTC "
        "-c log_min_error_statement=panic -c log_error_verbosity=terse"
    )
    subprocess.run([*ctl, "-l", root / "postgres.log", "-o", options, "start"], check=True)
    try:
        owner = URL.create(
            "postgresql+psycopg",
            username="fintrack_owner",
            database="fintrack_dev",
            query={"host": str(root)},
        )
        if new:
            initialize(owner)
            marker.touch(mode=0o600)
        yield owner.set(username="fintrack_app")
    finally:
        subprocess.run([*ctl, "-m", "fast", "stop"], check=True)


def main() -> None:
    cfg = Settings()
    if cfg.app_env != "development" or cfg.database_url or cfg.direct_database_url:
        raise SystemExit("This launcher requires development mode and blank application URLs.")
    with development_db() as url:
        cfg.database_url = SecretStr(url.render_as_string(hide_password=False))
        uvicorn.run(
            create_app(cfg), host="127.0.0.1", port=8001, access_log=False, proxy_headers=False
        )


if __name__ == "__main__":
    main()
