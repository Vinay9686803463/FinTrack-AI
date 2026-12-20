from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Account, Category, SavingsGoal, User
from tests import postgres

TODAY = date(2026, 2, 10)


@pytest.fixture(scope="session")
def pg_server():
    settings = Settings()
    if settings.test_database_url:
        yield postgres.test_server(settings)
        return
    try:
        with postgres.private_cluster() as server:
            yield server
    except postgres.PostgresMissing as exc:
        pytest.skip(str(exc))


def alembic_config(connection):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


def migrated_database(pg_server):
    with postgres.fresh_database(pg_server) as url:
        engine = create_engine(url, hide_parameters=True)
        try:
            with engine.connect() as conn:
                command.upgrade(alembic_config(conn), "head")
            yield engine
        finally:
            engine.dispose()


@pytest.fixture
def engine(pg_server):
    """Cases needing actual commits get a database of their own."""
    yield from migrated_database(pg_server)


@pytest.fixture(scope="session")
def rollback_engine(pg_server):
    yield from migrated_database(pg_server)


@pytest.fixture
def db(rollback_engine):
    with rollback_engine.connect() as conn:
        transaction = conn.begin()
        try:
            with Session(
                conn, join_transaction_mode="create_savepoint", expire_on_commit=False
            ) as session:
                yield session
        finally:
            transaction.rollback()


def make_ledger(session):
    owner = User(email=f"{uuid4()}@example.test", full_name="Owner")
    other = User(email=f"{uuid4()}@example.test", full_name="Other", role="ADMIN")
    bank = Account(user=owner, name="Bank", account_type="BANK", opening_balance=Decimal("100.25"))
    cash = Account(user=owner, name="Cash", account_type="CASH")
    foreign = Account(user=other, name="Other", account_type="WALLET", opening_balance=500)
    category = Category(user=owner, name="Books", category_type="EXPENSE")
    income = Category(user=owner, name="Work", category_type="INCOME")
    private = Category(user=other, name="Books", category_type="EXPENSE")
    goal = SavingsGoal(user=owner, title="Study", target_amount=Decimal("200"))
    other_goal = SavingsGoal(user=other, title="Other", target_amount=Decimal("50"))
    session.add_all([owner, other])
    session.flush()
    return SimpleNamespace(
        user=owner.id,
        admin=other.id,
        bank=bank.id,
        cash=cash.id,
        foreign=foreign.id,
        expense=category.id,
        income=income.id,
        private=private.id,
        goal=goal.id,
        other_goal=other_goal.id,
    )


@pytest.fixture
def ledger(db):
    return make_ledger(db)


@pytest.fixture
def entry(ledger):
    return dict(
        user_id=ledger.user,
        account_id=ledger.bank,
        category_id=ledger.expense,
        title="Books",
        transaction_type="EXPENSE",
        transaction_date=TODAY,
        amount=Decimal("10.05"),
    )


@pytest.fixture
def transfer(ledger):
    return dict(
        user_id=ledger.user,
        source_account_id=ledger.bank,
        destination_account_id=ledger.cash,
        amount=Decimal("45.10"),
        idempotency_key="request-1",
        transfer_date=TODAY,
    )


@pytest.fixture
def contribution(ledger):
    return dict(
        user_id=ledger.user,
        goal_id=ledger.goal,
        account_id=ledger.bank,
        amount=Decimal("20.00"),
        contribution_type="DEPOSIT",
        contribution_date=TODAY,
    )
