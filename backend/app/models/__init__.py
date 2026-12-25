"""Import all application tables before configuring mappers or comparing metadata."""

from app.models.account import Account
from app.models.ai_conversation import AIConversation
from app.models.ai_merchant_preference import AIMerchantPreference
from app.models.ai_message import AIMessage
from app.models.ai_usage import AIUsageDaily
from app.models.announcement import Announcement
from app.models.audit_log import AuditLog
from app.models.bill_reminder import BillReminder
from app.models.budget import Budget, BudgetAllocation, BudgetPeriodRecord, BudgetThreshold
from app.models.category import Category
from app.models.email_verification_token import EmailVerificationToken
from app.models.expense_prediction import ExpensePrediction
from app.models.goal_contribution import GoalContribution
from app.models.import_batch import ImportBatch, ImportBatchRow
from app.models.notification import Notification
from app.models.password_reset_token import PasswordResetToken
from app.models.receipt import Receipt
from app.models.recurring_transaction import RecurringTransaction
from app.models.refresh_token import RefreshToken
from app.models.savings_goal import SavingsGoal
from app.models.scheduling import NotificationPreference, RecurringOccurrence, Subscription
from app.models.system_setting import SystemSetting
from app.models.transaction import BulkRequest, Transaction
from app.models.transaction_tag import TransactionTag, TransactionTagLink
from app.models.transfer import Transfer
from app.models.user import User
from app.models.user_settings import UserSettings

__all__ = [
    "AIUsageDaily",
    "AIMerchantPreference",
    "AIConversation",
    "AIMessage",
    "Account",
    "Announcement",
    "AuditLog",
    "BillReminder",
    "Budget",
    "BudgetAllocation",
    "BudgetPeriodRecord",
    "BudgetThreshold",
    "BulkRequest",
    "Category",
    "EmailVerificationToken",
    "ExpensePrediction",
    "GoalContribution",
    "ImportBatch",
    "ImportBatchRow",
    "NotificationPreference",
    "RecurringOccurrence",
    "Subscription",
    "Notification",
    "PasswordResetToken",
    "Receipt",
    "RecurringTransaction",
    "RefreshToken",
    "SavingsGoal",
    "SystemSetting",
    "Transaction",
    "TransactionTag",
    "TransactionTagLink",
    "Transfer",
    "User",
    "UserSettings",
]
