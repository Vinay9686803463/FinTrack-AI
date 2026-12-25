from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base, Timestamps
from app.models.common import choice

if TYPE_CHECKING:
    from app.models import (
        Account,
        AIConversation,
        AIMessage,
        AIUsageDaily,
        Announcement,
        AuditLog,
        BillReminder,
        Budget,
        Category,
        EmailVerificationToken,
        ExpensePrediction,
        GoalContribution,
        ImportBatch,
        Notification,
        NotificationPreference,
        PasswordResetToken,
        Receipt,
        RecurringTransaction,
        RefreshToken,
        SavingsGoal,
        Subscription,
        SystemSetting,
        Transaction,
        TransactionTag,
        Transfer,
        UserSettings,
    )


class User(Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        choice("role", ("USER", "ADMIN")),
        CheckConstraint("email = lower(btrim(email)) AND email <> ''", name="normalized_email"),
        CheckConstraint("password_hash LIKE '$argon2id$%'", name="encoded_password"),
    )

    full_name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    profile_image_url: Mapped[str | None]
    phone_number: Mapped[str | None] = mapped_column(String(24))
    role: Mapped[str] = mapped_column(String(10), server_default="USER")
    is_active: Mapped[bool] = mapped_column(server_default=true())
    is_verified: Mapped[bool] = mapped_column(server_default=false())
    last_login_at: Mapped[datetime | None]

    @validates("email")
    def normalize_email(self, key: str, value: str) -> str:
        return value.strip().lower()

    settings: Mapped["UserSettings | None"] = relationship(
        back_populates="user", passive_deletes="all"
    )
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    email_verification_tokens: Mapped[list["EmailVerificationToken"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    accounts: Mapped[list["Account"]] = relationship(back_populates="user", passive_deletes="all")
    categories: Mapped[list["Category"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    transfers: Mapped[list["Transfer"]] = relationship(back_populates="user", passive_deletes="all")
    budgets: Mapped[list["Budget"]] = relationship(back_populates="user", passive_deletes="all")
    savings_goals: Mapped[list["SavingsGoal"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    contributions: Mapped[list["GoalContribution"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    recurring_transactions: Mapped[list["RecurringTransaction"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    bill_reminders: Mapped[list["BillReminder"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    transaction_tags: Mapped[list["TransactionTag"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    subscriptions: Mapped[list["Subscription"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    notification_preference: Mapped["NotificationPreference | None"] = relationship(
        back_populates="user", passive_deletes="all"
    )
    import_batches: Mapped[list["ImportBatch"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    receipts: Mapped[list["Receipt"]] = relationship(back_populates="user", passive_deletes="all")
    conversations: Mapped[list["AIConversation"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    messages: Mapped[list["AIMessage"]] = relationship(back_populates="user", passive_deletes="all")
    predictions: Mapped[list["ExpensePrediction"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    announcements: Mapped[list["Announcement"]] = relationship(
        back_populates="admin", passive_deletes="all"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="actor", passive_deletes="all"
    )
    updated_settings: Mapped[list["SystemSetting"]] = relationship(
        back_populates="editor", passive_deletes="all"
    )
    ai_usage_daily: Mapped[list["AIUsageDaily"]] = relationship(
        back_populates="user", passive_deletes="all"
    )
