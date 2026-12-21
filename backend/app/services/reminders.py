"""A dismissal leaves the deduplication key in place."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.models import BillReminder as Bill
from app.models import Notification, NotificationPreference, RecurringOccurrence, Subscription
from app.models import RecurringTransaction as Schedule
from app.repositories.ownership import owned
from app.schemas.notifications import Preferences
from app.services import budget_service, schedules


def preferences(db, uid):
    row = db.scalar(owned(NotificationPreference, uid))
    return Preferences.model_validate(row, from_attributes=True) if row else Preferences()


def generate(db, uid):
    pref = preferences(db, uid)
    if not pref.in_app_enabled:
        return 0
    day = schedules.today(db, uid)
    rows = []
    total = 0

    def deliver():
        nonlocal total
        if rows:
            stmt = (
                insert(Notification)
                .values(rows)
                .on_conflict_do_nothing(
                    index_elements=["user_id", "dedupe_key"],
                    index_where=Notification.dedupe_key.is_not(None),
                )
            )
            total += len(db.scalars(stmt.returning(Notification.id)).all())
            rows.clear()

    def add(kind, path, item, due, label, offset=0):
        name = item.name if path == "subscriptions" else item.title
        rows.append(
            dict(
                user_id=uid,
                title=label,
                message=f"{name} · {due.isoformat()}",
                notification_type=kind,
                entity_type=path,
                entity_id=item.id,
                action_url=f"/{path}?id={item.id}",
                dedupe_key=f"{path}:{item.id}:{due}:{label}:{offset}",
            )
        )
        if len(rows) >= 100:
            deliver()

    if pref.bill_reminders_enabled:
        query = owned(Bill, uid).where(
            ~Bill.is_paid, Bill.status != "CANCELLED", Bill.due_date <= day + timedelta(days=365)
        )
        for b in db.scalars(query.execution_options(yield_per=100)):
            delta = (b.due_date - day).days
            if b.reminder_days and (delta < 0 or str(delta) in b.reminder_days.split(",")):
                label = (
                    "Bill overdue"
                    if delta < 0
                    else "Bill due today"
                    if not delta
                    else "Upcoming bill"
                )
                add("BILL_REMINDER", "bills", b, b.due_date, label, max(delta, 0))
    if pref.subscription_reminders_enabled:
        query = owned(Subscription, uid).where(Subscription.status.in_(["ACTIVE", "TRIAL"]))
        for s in db.scalars(query.execution_options(yield_per=100)):
            for due, label in [
                (s.trial_end_date, "Trial expires"),
                (s.next_renewal_date, "Subscription renewal"),
            ]:
                if due and (due - day).days in (0, s.reminder_days_before):
                    add("SUBSCRIPTION_RENEWAL", "subscriptions", s, due, label, (due - day).days)
    if pref.recurring_reminders_enabled:
        query = schedules.standalone(uid).where(
            Schedule.is_active, Schedule.next_execution_date.between(day, day + timedelta(days=365))
        )
        for s in db.scalars(query.execution_options(yield_per=100)):
            delta = (s.next_execution_date - day).days
            if delta in (0, s.reminder_days_before):
                add(
                    "RECURRING_TRANSACTION",
                    "recurring",
                    s,
                    s.next_execution_date,
                    "Recurring transaction",
                    delta,
                )
    if pref.recurring_reminders_enabled or pref.subscription_reminders_enabled:
        query = (
            select(Schedule, Subscription)
            .join_from(
                Schedule,
                RecurringOccurrence,
                RecurringOccurrence.recurring_transaction_id == Schedule.id,
            )
            .outerjoin(
                Subscription,
                (Subscription.linked_recurring_transaction_id == Schedule.id)
                & (Subscription.user_id == uid),
            )
            .where(
                Schedule.user_id == uid,
                Schedule.is_active,
                RecurringOccurrence.user_id == uid,
                RecurringOccurrence.scheduled_date == Schedule.next_execution_date,
                RecurringOccurrence.status == "FAILED",
            )
        )
        for s, sub in db.execute(query.execution_options(yield_per=100)):
            if (sub and pref.subscription_reminders_enabled) or (
                not sub and pref.recurring_reminders_enabled
            ):
                add(
                    "RECURRING_FAILED",
                    "subscriptions" if sub else "recurring",
                    sub or s,
                    s.next_execution_date,
                    "Payment failed — review and retry",
                )
    deliver()
    if getattr(pref, "budget_alerts_enabled", True):
        total += budget_service.generate_budget_alerts(db, uid)
    return total
