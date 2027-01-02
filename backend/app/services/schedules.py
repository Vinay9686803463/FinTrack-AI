"""Calendar schedules. All writes participate in the caller's ledger transaction."""

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import case, func, select

from app.models import Account, Category, RecurringOccurrence, Subscription, Transaction
from app.models import RecurringTransaction as Schedule
from app.repositories import finance_repository as repo
from app.repositories import workflows
from app.repositories.ownership import owned
from app.schemas.finance import TransactionCreate
from app.schemas.schedules import ScheduleInput
from app.services import finance_service as finance

DAYS = {"DAILY": 1, "WEEKLY": 7, "BIWEEKLY": 14}
MONTHS = {"MONTHLY": 1, "QUARTERLY": 3, "HALF_YEARLY": 6, "YEARLY": 12}


def advance(anchor, current, frequency, count=1):
    if frequency in DAYS:
        return current + timedelta(days=DAYS[frequency] * count)
    year, month = divmod(current.month - 1 + MONTHS[frequency] * count, 12)
    year += current.year
    month += 1
    return date(year, month, min(anchor.day, monthrange(year, month)[1]))


def preview(schedule, count):
    if schedule.status != "ACTIVE":
        return []
    due = schedule.next_execution_date
    result = []
    while due and len(result) < count and (not schedule.end_date or due <= schedule.end_date):
        result.append(due)
        try:
            due = advance(schedule.start_date, due, schedule.frequency, schedule.interval_count)
        except (OverflowError, ValueError):
            break
    return result


def today(db, uid):
    return finance.local_date(repo.settings(db, uid).timezone)


def linked(db, s):
    return db.scalar(
        owned(Subscription, s.user_id).where(Subscription.linked_recurring_transaction_id == s.id)
    )


def standalone(uid):
    sub = select(Subscription.id).where(
        Subscription.user_id == uid, Subscription.linked_recurring_transaction_id == Schedule.id
    )
    return owned(Schedule, uid).where(~sub.exists())


def save(db, user, data, s=None, *, renewal=False):
    workflows.validate_links(db, user.id, data, data.transaction_type)
    zone = repo.settings(db, user.id).timezone
    if s is None:
        s = Schedule(
            user_id=user.id, is_active=True, status="ACTIVE", next_execution_date=data.start_date
        )
        db.add(s)
    else:
        if s.status not in ("ACTIVE", "PAUSED") or (not renewal and linked(db, s)):
            raise repo.Conflict("Edit an open schedule from its original page.")
        if s.last_execution_date and data.currency != s.currency:
            raise repo.Conflict("Keep the original currency or create a new schedule.")
        if data.start_date != s.start_date:
            if s.last_execution_date and not renewal:
                raise repo.Conflict("The anchor is fixed after processing. Create a new schedule.")
            if s.last_execution_date:
                raise repo.Conflict("Cannot change the renewal anchor after a payment.")
            s.next_execution_date = data.start_date
        elif s.last_execution_date and (s.frequency, s.interval_count) != (
            data.frequency,
            data.interval_count,
        ):
            s.next_execution_date = advance(
                s.start_date, s.last_execution_date, data.frequency, data.interval_count
            )
        if data.end_date and data.end_date < s.next_execution_date:
            raise repo.FinanceError("End date precedes the next occurrence. Cancel instead.")
    s.timezone = zone
    for key, value in data.model_dump().items():
        setattr(s, key, value)
    db.flush()
    return s


def subscription_status(day):
    return case(
        ((Subscription.status == "TRIAL") & (Subscription.trial_end_date <= day), "ACTIVE"),
        else_=Subscription.status,
    )


def effective_status(sub, day):
    if sub.status == "TRIAL" and sub.trial_end_date and sub.trial_end_date <= day:
        return "ACTIVE"
    return sub.status


def subscription_view(sub, day):
    from app.schemas.schedules import SubscriptionView

    view = SubscriptionView.model_validate(sub)
    view.status = effective_status(sub, day)
    return view


def subscribe(db, user, data, sub=None):
    s = None
    anchor = data.next_renewal_date
    if sub:
        s = repo.record(db, Schedule, user.id, sub.linked_recurring_transaction_id, lock=True)
        if s.next_execution_date == data.next_renewal_date:
            anchor = s.start_date
    else:
        sub = Subscription(user_id=user.id)
    draft = ScheduleInput(
        title=data.name,
        description=data.notes,
        transaction_type="EXPENSE",
        account_id=data.account_id,
        category_id=data.category_id,
        currency=data.currency,
        amount=data.amount,
        frequency=data.billing_cycle,
        mode=data.mode,
        start_date=anchor,
        reminder_days_before=data.reminder_days_before,
    )
    s = save(db, user, draft, s, renewal=True)
    if data.trial_end_date and data.trial_end_date > s.next_execution_date:
        raise repo.FinanceError("Trial ends after the next renewal.")
    for key, value in data.model_dump(exclude={"mode"}).items():
        setattr(sub, key, value)
    sub.next_renewal_date = s.next_execution_date
    sub.linked_recurring_transaction_id = s.id
    sub.status = s.status
    if s.is_active and sub.trial_end_date and sub.trial_end_date > today(db, user.id):
        sub.status = "TRIAL"
    db.add(sub)
    db.flush()
    return sub


def transition(db, user, s, action):
    allowed = {"pause": ("ACTIVE",), "resume": ("PAUSED",), "cancel": ("ACTIVE", "PAUSED")}
    target = {"pause": "PAUSED", "resume": "ACTIVE", "cancel": "CANCELLED"}[action]
    if s.status == target:
        return s
    if s.status not in allowed[action] or (action == "resume" and not s.next_execution_date):
        raise repo.Conflict("This schedule cannot make that change.")
    sub = linked(db, s)
    s.status = target
    s.is_active = target == "ACTIVE"
    if target == "CANCELLED":
        s.next_execution_date = None
    if sub:
        day = today(db, user.id)
        sub.status = target
        if action == "cancel":
            sub.cancellation_date = day
            sub.next_renewal_date = None
        if s.is_active and sub.trial_end_date and sub.trial_end_date > day:
            sub.status = "TRIAL"
    db.flush()
    return s


def process(db, user, key, due, *, skip=False):
    """Lock and compare a specific day, never 'the next one' on a replay."""
    s = repo.record(db, Schedule, user.id, key, lock=True)
    event = db.scalar(
        owned(RecurringOccurrence, user.id).where(
            RecurringOccurrence.recurring_transaction_id == key,
            RecurringOccurrence.scheduled_date == due,
        )
    )
    if event and event.status in ("PROCESSED", "SKIPPED"):
        return event
    day = today(db, user.id)
    if (
        s.status != "ACTIVE"
        or not s.is_active
        or due != s.next_execution_date
        or (s.end_date and due > s.end_date)
    ):
        raise repo.Conflict("The schedule has changed. Refresh and check the due date.")
    if not skip and due > day:
        raise repo.FinanceError("This occurrence is not due yet.")
    sub = linked(db, s)
    if not event:
        event = RecurringOccurrence(
            user_id=user.id, recurring_transaction_id=key, scheduled_date=due
        )
        db.add(event)
    event.processed_at = datetime.now(UTC)
    event.error_message = None
    if skip:
        event.status = "SKIPPED"
    else:
        try:
            with db.begin_nested():
                workflows.validate_links(db, user.id, s, s.transaction_type)
                entry = finance.create_transaction(
                    db,
                    user,
                    TransactionCreate(
                        account_id=s.account_id,
                        category_id=s.category_id,
                        title=s.title,
                        transaction_type=s.transaction_type,
                        amount=s.amount,
                        transaction_date=due,
                        payment_method=s.payment_method,
                        description=s.description,
                    ),
                )
                entry.recurring_transaction_id = s.id
                entry.recurring_occurrence_date = due
                entry.source = "SUBSCRIPTION" if sub else "RECURRING"
                event.transaction_id = entry.id
                event.status = "PROCESSED"
        except repo.FinanceError as exc:
            event.status = "FAILED"
            event.error_message = str(exc)
            db.flush()
            return event
    following = preview(s, 2)[1:]
    s.last_execution_date = due
    s.next_execution_date = following[0] if following else None
    if not following:
        s.is_active = False
        s.status = "COMPLETED"
    if sub:
        sub.next_renewal_date = s.next_execution_date
        if not sub.trial_end_date or day >= sub.trial_end_date:
            sub.status = "ACTIVE"
    db.flush()
    return event


def annual_subscription_cost(amount: Decimal, cycle: str) -> Decimal:
    """Keep the unrounded annual cost until the requested reporting unit is known."""
    return amount * 365 / DAYS[cycle] if cycle in DAYS else amount * 12 / MONTHS[cycle]


def costs(db, uid):
    # Group before normalizing to avoid rounding individual weekly/monthly prices.
    rows = db.execute(
        select(
            Subscription.currency,
            Category.name,
            Subscription.billing_cycle,
            func.count(),
            func.sum(Subscription.amount),
        )
        .outerjoin(Category, Subscription.category_id == Category.id)
        .where(Subscription.user_id == uid, subscription_status(today(db, uid)) == "ACTIVE")
        .group_by(Subscription.currency, Category.name, Subscription.billing_cycle)
    )
    totals = {}

    def group_for(currency):
        return totals.setdefault(
            currency, dict(active=0, annual=Decimal(0), categories={}, paid={})
        )

    for currency, category, cycle, count, amount in rows:
        group = group_for(currency)
        group["active"] += count
        annual = annual_subscription_cost(amount, cycle)
        group["annual"] += annual
        parts = group["categories"]
        parts[category or "Other"] = parts.get(category or "Other", 0) + annual
    paid = db.execute(
        select(Account.currency, Category.name, func.sum(Transaction.amount))
        .select_from(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .join(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == uid,
            Account.user_id == uid,
            ~Transaction.is_void,
            Transaction.source == "SUBSCRIPTION",
            Transaction.transaction_type == "EXPENSE",
        )
        .group_by(Account.currency, Category.name)
    )
    for currency, name, amount in paid:
        group_for(currency)["paid"][name] = amount
    for group in totals.values():
        group["monthly"] = (group["annual"] / 12).quantize(Decimal(".01"), ROUND_HALF_UP)
        group["annual"] = group["annual"].quantize(Decimal(".01"), ROUND_HALF_UP)
    return totals
