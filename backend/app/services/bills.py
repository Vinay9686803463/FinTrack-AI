from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import case, func, select
from sqlalchemy.orm import joinedload

from app.models import BillReminder as Bill
from app.models import RecurringTransaction as Schedule
from app.models import Subscription
from app.repositories import finance_repository as repo
from app.repositories import workflows
from app.repositories.ownership import owned
from app.schemas.bills import BillView
from app.schemas.finance import TransactionCreate, TransferCreate
from app.services import finance_service as finance
from app.services import schedules


def status(day):
    return case(
        (Bill.is_paid, "PAID"),
        (Bill.status == "CANCELLED", "CANCELLED"),
        (Bill.due_date < day, "OVERDUE"),
        (Bill.due_date == day, "DUE_TODAY"),
        else_="UPCOMING",
    )


def view(bill, day):
    data = BillView.model_validate(bill)
    if not bill.is_paid and bill.status != "CANCELLED":
        data.status = (
            "OVERDUE"
            if bill.due_date < day
            else "DUE_TODAY"
            if bill.due_date == day
            else "UPCOMING"
        )
    return data


def validate(db, uid, data):
    if data.destination_account_id:
        workflows.active_account(db, uid, data.account_id, data.currency)
        dest = workflows.active_account(db, uid, data.destination_account_id, data.currency)
        if data.bill_type == "CREDIT_CARD" and dest.account_type != "CREDIT_CARD":
            raise repo.FinanceError("Choose a credit card for this repayment.")
    else:
        workflows.validate_links(db, uid, data)


def save(db, user, data, bill=None):
    validate(db, user.id, data)
    if bill is None:
        bill = Bill(user_id=user.id, series_id=uuid4())
        db.add(bill)
    elif bill.is_paid or bill.status == "CANCELLED":
        raise repo.Conflict("Only unpaid bills can be edited.")
    elif bill.series_id and data.due_date != bill.due_date:
        last = db.scalar(
            select(func.max(Bill.due_date)).where(
                Bill.user_id == user.id, Bill.series_id == bill.series_id, Bill.is_paid
            )
        )
        if last and data.due_date <= last:
            raise repo.Conflict("Choose a date after the previous paid bill.")
    if not bill.anchor_date or data.due_date != bill.due_date:
        bill.anchor_date = data.due_date
    for key, value in data.model_dump(exclude={"reminder_days"}).items():
        setattr(bill, key, value)
    bill.series_id = bill.series_id or uuid4()
    bill.reminder_days = ",".join(map(str, sorted(set(data.reminder_days))))
    bill.reminder_days_before = max(data.reminder_days, default=0)
    bill.next_due_date = (
        schedules.advance(bill.anchor_date, bill.due_date, bill.frequency)
        if bill.frequency
        else None
    )
    db.flush()
    return bill


def pay(db, user, bill, day):
    if bill.is_paid:
        return bill
    if bill.status == "CANCELLED":
        raise repo.Conflict("Cancelled bills cannot be paid.")
    validate(db, user.id, bill)
    if bill.destination_account_id:
        transfer = finance.create_transfer(
            db,
            user,
            TransferCreate(
                source_account_id=bill.account_id,
                destination_account_id=bill.destination_account_id,
                amount=bill.amount,
                transfer_date=day,
                description=bill.title,
                idempotency_key=f"bill:{bill.id}",
            ),
            bill_payment=True,
        )
        bill.payment_transfer_id = transfer.id
    else:
        entry = finance.create_transaction(
            db,
            user,
            TransactionCreate(
                account_id=bill.account_id,
                category_id=bill.category_id,
                amount=bill.amount,
                transaction_type="EXPENSE",
                transaction_date=day,
                title=bill.title,
                description=bill.notes,
            ),
        )
        entry.source = "BILL"
        bill.payment_transaction_id = entry.id
    bill.status = "PAID"
    bill.is_paid = True
    bill.paid_at = datetime.now(UTC)
    if bill.frequency and bill.next_due_date:
        fields = (
            "user_id",
            "series_id",
            "anchor_date",
            "title",
            "provider",
            "bill_type",
            "notes",
            "amount",
            "currency",
            "frequency",
            "account_id",
            "destination_account_id",
            "category_id",
            "reminder_days",
            "reminder_days_before",
        )
        db.add(
            Bill(
                **{k: getattr(bill, k) for k in fields},
                due_date=bill.next_due_date,
                next_due_date=schedules.advance(
                    bill.anchor_date, bill.next_due_date, bill.frequency
                ),
            )
        )
    db.flush()
    return bill


def upcoming(db, uid, currency):
    day = schedules.today(db, uid)
    bills = owned(Bill, uid).where(
        ~Bill.is_paid, Bill.status != "CANCELLED", Bill.currency == currency
    )
    overdue = db.scalar(
        select(func.count()).select_from(bills.where(Bill.due_date < day).subquery())
    )
    subs = (
        owned(Subscription, uid)
        .options(joinedload(Subscription.schedule))
        .where(Subscription.status.in_(["ACTIVE", "TRIAL"]), Subscription.currency == currency)
    )
    recurring = schedules.standalone(uid).where(Schedule.is_active, Schedule.currency == currency)
    return dict(
        overdue=overdue,
        bills=[view(b, day) for b in db.scalars(bills.order_by(Bill.due_date, Bill.id).limit(4))],
        subscriptions=[
            schedules.subscription_view(s, day)
            for s in db.scalars(
                subs.order_by(Subscription.next_renewal_date, Subscription.id).limit(4)
            )
        ],
        recurring=db.scalars(
            recurring.order_by(Schedule.next_execution_date, Schedule.id).limit(4)
        ).all(),
    )
