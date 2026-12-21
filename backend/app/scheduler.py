"""Trusted CLI only: python -m app.scheduler [--local] [--limit 100]."""

import argparse
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import SecretStr
from sqlalchemy import URL, select, update

from app.core.config import Settings
from app.db import Database
from app.models import ImportBatch, User
from app.models import RecurringTransaction as Schedule
from app.repositories.ownership import owned
from app.services import reminders, schedules


def run_owner(db, user, limit):
    day = schedules.today(db, user.id)
    due = owned(Schedule, user.id).where(
        Schedule.status == "ACTIVE",
        Schedule.is_active,
        Schedule.mode == "AUTOMATIC",
        Schedule.next_execution_date <= day,
    )
    keys = list(
        db.scalars(
            due.with_only_columns(Schedule.id)
            .order_by(Schedule.updated_at, Schedule.id)
            .limit(limit)
            .with_for_update()
        )
    )
    processed = failed = 0
    while keys and processed + failed < limit:
        key = keys.pop(0)
        s = db.get(Schedule, key)
        result = schedules.process(db, user, key, s.next_execution_date)
        if result.status == "FAILED":
            failed += 1
            s.updated_at = datetime.now(UTC)
        else:
            processed += 1
            if s.is_active and s.next_execution_date <= day:
                keys.append(key)
    db.execute(
        update(ImportBatch)
        .where(
            ImportBatch.user_id == user.id,
            ImportBatch.status == "PREVIEWED",
            ImportBatch.created_at < datetime.now(UTC) - timedelta(days=1),
        )
        .values(preview=None, status="FAILED", summary="Preview expired")
    )
    return processed, failed, reminders.generate(db, user.id)


def run(database, limit):
    after = None
    totals = [0, 0, 0]
    while True:
        with database.session() as db:
            query = select(User.id).where(User.is_active, User.is_verified)
            if after:
                query = query.where(User.id > after)
            ids = db.scalars(query.order_by(User.id).limit(100)).all()
        if not ids:
            return totals
        after = ids[-1]
        for uid in ids:
            with database.session() as db, db.begin():
                user = db.scalar(
                    select(User)
                    .where(User.id == uid, User.is_active, User.is_verified)
                    .with_for_update(skip_locked=True)
                )
                if user:
                    counts = run_owner(db, user, limit)
                    totals = [a + b for a, b in zip(totals, counts, strict=True)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("Use a limit of 1–100 occurrences per owner.")
    settings = Settings()
    if args.local:
        root = Path(__file__).resolve().parents[1] / ".local-pg"
        if (
            settings.app_env != "development"
            or settings.database_url
            or settings.direct_database_url
            or any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGSERVICEFILE"))
            or root.is_symlink()
            or not (root / "fintrack-initialized").is_file()
            or root.stat().st_uid != os.getuid()
            or root.stat().st_mode & 0o077
        ):
            parser.error("Start the private development database first, with blank database URLs.")
        url = URL.create(
            "postgresql+psycopg",
            username="fintrack_app",
            database="fintrack_dev",
            query={"host": str(root)},
        )
        settings.database_url = SecretStr(url.render_as_string(hide_password=False))
    database = Database(settings)
    try:
        done, failed, sent = run(database, args.limit)
        print(f"Processed {done}; failed {failed}; new reminders {sent}.")
    except Exception:
        raise SystemExit(
            "Scheduler stopped. Check database readiness and schema; safe to retry."
        ) from None
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
