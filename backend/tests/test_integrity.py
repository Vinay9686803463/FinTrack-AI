from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, StatementError

from app.db.seed import seed_categories
from app.models import (
    Account,
    AIConversation,
    AIMessage,
    Announcement,
    AuditLog,
    BillReminder,
    Budget,
    Category,
    EmailVerificationToken,
    ExpensePrediction,
    GoalContribution,
    Notification,
    PasswordResetToken,
    Receipt,
    RecurringTransaction,
    RefreshToken,
    SystemSetting,
    Transaction,
    Transfer,
    User,
    UserSettings,
)
from app.repositories.ownership import ResourceNotFound, require_owned
from tests.conftest import TODAY


def reject(db, record, *, code="23514"):
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        db.add(record)
        db.flush()
    assert error.value.orig.sqlstate == code


def test_normalized_identity_settings_and_utc(db):
    user = User(
        email="  A@EXAMPLE.TEST ",
        full_name="A",
        google_id="external",
        last_login_at=datetime(2026, 2, 10, 8, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        settings=UserSettings(),
    )
    db.add(user)
    db.flush()
    db.expire_all()
    assert isinstance(user.id, UUID) and user.created_at.utcoffset() == timedelta()
    assert user.last_login_at == datetime(2026, 2, 10, 2, 30, tzinfo=UTC)
    assert user.email == "a@example.test" and user.role == "USER"
    assert user.password_hash is None and user.settings.user is user
    assert not user.settings.ai_enabled
    assert user.settings.currency == "INR" and user.settings.timezone == "Asia/Kolkata"
    reject(db, UserSettings(user_id=user.id), code="23505")
    reject(db, User(email="A@example.test", full_name="B"), code="23505")
    reject(db, User(email="b@example.test", full_name="B", google_id="external"), code="23505")
    reject(db, User(email="c@example.test", full_name="C", password_hash=uuid4().hex))


def test_naive_timestamps_rejected(db):
    db.add(User(email="a@example.test", full_name="A", last_login_at=datetime(2026, 2, 1)))
    with pytest.raises(StatementError):
        db.flush()


@pytest.mark.parametrize("model", [RefreshToken, EmailVerificationToken, PasswordResetToken])
def test_token_security(db, ledger, model):
    values = dict(
        user_id=ledger.user, token_hash="a" * 64, expires_at=datetime.now(UTC) + timedelta(days=1)
    )
    db.add(model(**values))
    db.flush()
    reject(db, model(**values), code="23505")
    reject(db, model(**(values | {"token_hash": "raw"})))
    reject(
        db,
        model(
            **(
                values
                | {"token_hash": "b" * 64, "expires_at": datetime.now(UTC) - timedelta(days=1)}
            )
        ),
    )


def test_category_seed_is_scoped_and_idempotent(db, ledger):
    custom = Category(user_id=ledger.user, name="Gifts", category_type="INCOME")
    db.add(custom)
    db.flush()
    personal = set(db.scalars(select(Category.id)))
    assert len(personal) == 4
    assert seed_categories(db) == 30
    before = set(db.scalars(select(Category.id)))
    assert seed_categories(db) == 0
    assert set(db.scalars(select(Category.id))) == before
    assert set(db.scalars(select(Category.id).where(~Category.is_default))) == personal
    rows = db.scalars(select(Category).where(Category.is_default)).all()
    assert len(rows) == 30
    assert all(row.user_id is None and row.is_default and row.icon and row.color for row in rows)
    assert sum(row.category_type == "EXPENSE" for row in rows) == 20
    assert sum(row.name == "Gifts" for row in rows) == 2
    reject(db, Category(name=" GIFTS ", category_type="EXPENSE", is_default=True), code="23505")
    reject(db, Category(name="Invalid", category_type="INCOME"))


def test_category_uniqueness_and_global_access(db, ledger, entry):
    reject(db, Category(user_id=ledger.user, category_type="EXPENSE", name="BOOKS"), code="23505")
    db.add(Category(user_id=ledger.user, category_type="INCOME", name="Books"))
    global_category = Category(name="Books", category_type="EXPENSE", is_default=True)
    db.add(global_category)
    db.flush()
    db.add(Transaction(**(entry | {"category_id": global_category.id})))
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        global_category.category_type = "INCOME"
        db.flush()


@pytest.mark.parametrize("amount", [0, -1, Decimal("-0.01")])
def test_positive_transaction(db, entry, amount):
    reject(db, Transaction(**(entry | {"amount": amount})))


@pytest.mark.parametrize(
    "invalid", [1.25, Decimal("0.001"), Decimal("NaN"), Decimal("Infinity"), Decimal(10**17)]
)
def test_money_bind_validation(db, entry, invalid):
    db.add(Transaction(**(entry | {"amount": invalid})))
    with pytest.raises(StatementError) as error:
        db.flush()
    assert isinstance(error.value.orig, TypeError | ValueError)


def test_transaction_scope_type_and_idempotency(db, ledger, entry):
    reject(db, Transaction(**(entry | {"account_id": ledger.foreign})), code="23503")
    reject(db, Transaction(**(entry | {"category_id": ledger.private})))
    reject(db, Transaction(**(entry | {"category_id": ledger.income})))
    db.add(Transaction(**entry, idempotency_key="request"))
    db.flush()
    reject(db, Transaction(**entry, idempotency_key="request"), code="23505")


def test_archiving_preserves_history(db, ledger, entry):
    row = Transaction(**entry)
    db.add(row)
    db.flush()
    row.account.is_active = row.category.is_active = False
    db.flush()
    db.expire_all()
    assert row.account.transactions == row.category.transactions == [row]
    for parent in (row.account, row.category):
        with pytest.raises(IntegrityError), db.begin_nested():
            db.delete(parent)
            db.flush()
    assert db.get(Transaction, row.id)


@pytest.mark.parametrize("scope", ["overall", "category"])
def test_budget_uniqueness_and_ranges(db, ledger, scope):
    values = dict(
        user_id=ledger.user,
        month=12,
        year=2026,
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        period_type="MONTHLY",
        currency="INR",
        amount=100,
        category_id=ledger.expense if scope == "category" else None,
    )
    budget = Budget(**values)
    db.add(budget)
    db.flush()
    assert budget.alert_threshold == 80
    reject(db, Budget(**values), code="23505")
    for changes in (
        {"month": 0},
        {"month": 13},
        {"year": 0},
        {"alert_threshold": 101},
        {"alert_threshold": 0},
        {"amount": 0},
        {"category_id": ledger.income},
        {"category_id": ledger.private},
    ):
        reject(db, Budget(**(values | changes)))


def test_recurring_occurrence_and_schedule_ownership(db, entry, ledger):
    schedule = entry.copy()
    schedule.pop("transaction_date")
    schedule.update(start_date=TODAY, next_execution_date=TODAY, frequency="MONTHLY")
    reject(db, RecurringTransaction(**(schedule | {"category_id": ledger.private})))
    recurring = RecurringTransaction(**schedule)
    db.add(recurring)
    db.flush()
    occurrence = entry | dict(
        recurring_transaction_id=recurring.id, recurring_occurrence_date=TODAY
    )
    db.add(Transaction(**occurrence))
    db.flush()
    reject(db, Transaction(**occurrence), code="23505")
    reject(db, Transaction(**entry, recurring_transaction_id=recurring.id))
    reject(
        db,
        Transaction(
            **(
                occurrence
                | dict(
                    user_id=ledger.admin,
                    account_id=ledger.foreign,
                    category_id=ledger.private,
                    recurring_occurrence_date=TODAY + timedelta(days=1),
                )
            )
        ),
        code="23503",
    )
    assert len(recurring.transactions) == 1


def test_reminders_and_notifications(db, ledger):
    reminder = BillReminder(user_id=ledger.user, title="Bill", amount=1, due_date=TODAY)
    values = dict(
        user_id=ledger.user, title="Due", message="Reminder", notification_type="BILL_REMINDER"
    )
    notice = Notification(**values)
    db.add_all([reminder, notice])
    db.flush()
    assert notice.user.notifications == [notice]
    assert notice.user.bill_reminders == [reminder]
    assert not notice.is_read and not reminder.is_paid
    reject(db, Notification(**values, is_read=True))


def test_private_relationships_and_admin_isolation(db, ledger, entry):
    transaction = Transaction(**entry)
    conversation = AIConversation(user_id=ledger.user, title="Private")
    db.add_all([transaction, conversation])
    db.flush()
    receipt = dict(
        storage_key="private/doc",
        content_type="image/png",
        original_filename="doc.png",
        transaction_id=transaction.id,
    )
    message = dict(content="Question", role="USER", conversation_id=conversation.id)
    reject(db, Receipt(**receipt, user_id=ledger.admin), code="23503")
    reject(
        db,
        Receipt(**(receipt | {"storage_key": "https://example.test/receipt"}), user_id=ledger.user),
    )
    reject(db, AIMessage(**message, user_id=ledger.admin), code="23503")
    private = Receipt(**receipt, user_id=ledger.user, extracted_data={"lines": []})
    db.add_all([private, AIMessage(**message, user_id=ledger.user)])
    db.flush()
    for item in (transaction, transaction.account, private, conversation, conversation.messages[0]):
        with pytest.raises(ResourceNotFound):
            require_owned(db, type(item), ledger.admin, item.id)
    db.delete(conversation)
    db.flush()
    assert db.scalar(select(func.count()).select_from(AIMessage)) == 0


def test_predictions_and_scope(db, ledger):
    values = dict(
        user_id=ledger.user,
        predicted_amount=0,
        prediction_month=3,
        prediction_year=2026,
        confidence_score=Decimal("0.95"),
        model_version="test",
    )
    for changes in (
        {"predicted_amount": -1},
        {"confidence_score": Decimal("1.01")},
        {"category_id": ledger.income},
        {"category_id": ledger.private},
    ):
        reject(db, ExpensePrediction(**(values | changes)))
    for category in (None, ledger.expense):
        db.add(ExpensePrediction(**values, category_id=category))
        db.flush()
        reject(db, ExpensePrediction(**values, category_id=category), code="23505")


def test_admin_and_audit_restrictions(db, ledger):
    reject(db, Announcement(admin_id=ledger.user, title="Title", message="Notice"))
    reject(
        db,
        SystemSetting(updated_by=ledger.user, setting_key="maintenance_mode", setting_value=True),
    )
    reject(db, SystemSetting(updated_by=ledger.admin, setting_key="other", setting_value=True))
    reject(
        db,
        SystemSetting(
            updated_by=ledger.admin, setting_key="maintenance_mode", setting_value="unsafe"
        ),
    )
    reject(
        db,
        AuditLog(
            actor_user_id=ledger.admin,
            action="UPDATE",
            entity_type="USER",
            metadata_json={"private": "disallowed"},
        ),
    )
    db.add_all(
        [
            AuditLog(
                actor_user_id=ledger.admin,
                action="UPDATE",
                entity_type="SYSTEM_SETTING",
                metadata_json={"outcome": "SUCCESS"},
            ),
            Announcement(admin_id=ledger.admin, title="Title", message="Notice"),
            SystemSetting(
                updated_by=ledger.admin, setting_key="maintenance_mode", setting_value=True
            ),
        ]
    )
    db.flush()
    admin = db.get(User, ledger.admin)
    assert len(admin.announcements) == len(admin.updated_settings) == len(admin.audit_logs) == 1


def test_transfer_database_guards(db, ledger, transfer):
    usd = Account(user_id=ledger.user, account_type="BANK", currency="USD", name="Dollar")
    db.add(usd)
    db.flush()
    reject(db, Transfer(**(transfer | {"destination_account_id": ledger.foreign})), code="23503")
    reject(db, Transfer(**(transfer | {"destination_account_id": ledger.bank})))
    reject(db, Transfer(**(transfer | {"destination_account_id": usd.id})))
    reject(db, Transfer(**(transfer | {"amount": 0})))


def test_goal_database_guards(db, ledger, contribution):
    reject(db, GoalContribution(**(contribution | {"account_id": ledger.foreign})), code="23503")
    reject(db, GoalContribution(**(contribution | {"goal_id": ledger.other_goal})), code="23503")
    withdrawal = contribution | {"contribution_type": "WITHDRAWAL"}
    reject(db, GoalContribution(**withdrawal))
    deposit = GoalContribution(**contribution)
    db.add(deposit)
    db.flush()
    db.add(GoalContribution(**withdrawal))
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.delete(deposit)
        db.flush()
