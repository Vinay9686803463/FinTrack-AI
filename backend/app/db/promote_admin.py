"""Operator-only promotion. Requires DB access and explicit target confirmation."""

from argparse import ArgumentParser
from uuid import UUID

from sqlalchemy import text

from app.core.config import Settings
from app.db import Database
from app.repositories.token_repository import revoke
from app.repositories.user_repository import audit, lock_user


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("--user-id", type=UUID, required=True)
    parser.add_argument("--expected-database", required=True)
    args = parser.parse_args()
    if input("Confirm by typing PROMOTE followed by the user UUID: ") != f"PROMOTE {args.user_id}":
        raise SystemExit("Cancelled")
    database = Database(Settings())
    try:
        with database.session() as db, db.begin():
            if db.scalar(text("SELECT current_database()")) != args.expected_database:
                raise SystemExit("Unexpected database")
            user = lock_user(db, args.user_id)
            if not user or not user.is_active or not user.is_verified or user.role != "USER":
                raise SystemExit("An active, verified USER is required")
            user.role = "ADMIN"
            revoke(db, user.id)
            audit(db, None, "UPDATE", subject_id=user.id)
    except Exception:
        raise SystemExit("Promotion failed") from None
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
