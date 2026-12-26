import csv
from collections import defaultdict
from decimal import Decimal
from io import StringIO

from sqlalchemy import func, select

from app.models import BillReminder as Bill
from app.models import (
    RecurringOccurrence,
    Subscription,
    Transaction,
    TransactionTag,
    TransactionTagLink,
)
from app.models import RecurringTransaction as Schedule
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.services import bills, schedules
from app.services import finance_service as finance
from app.services.imports import HEADERS

LIMIT = 10000


def safe_cell(value):
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, str) and (
        value.lstrip(" \t\n\r\v\f\ufeff").startswith(("=", "-", "+", "@", "＝", "＋", "－", "＠"))
        or value.startswith(("\t", "\r", "\n"))
    ):
        return "'" + value
    return value


def csv_bytes(headers, rows):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_cell(value) for value in row])
    return buffer.getvalue().encode("utf-8-sig")


def xlsx_bytes(headers, rows, *, sheet_name="Report"):
    from io import BytesIO

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = (sheet_name or "Report")[:31]
    ws.append([safe_cell(h) for h in headers])
    for row in rows:
        ws.append([safe_cell(value) for value in row])
    for column in ws.columns:
        width = min(max(len(str(cell.value or "")) for cell in list(column)[:200]), 40)
        ws.column_dimensions[column[0].column_letter].width = max(width + 2, 10)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def ledger(db, uid, filters, limit=LIMIT):
    data = finance.list_transactions(db, uid, **filters, page_size=limit)
    if data["total"] > limit:
        raise repo.FinanceError(f"Narrow the date range to at most {limit:,} entries.")
    return data["items"]


def obligations(db, uid, kind, filters):
    model, day = (
        (Bill, Bill.due_date) if kind == "bills" else (Subscription, Subscription.next_renewal_date)
    )
    if kind == "occurrences":
        model, day = Schedule, RecurringOccurrence.scheduled_date
        query = (
            select(
                Schedule,
                RecurringOccurrence,
                Transaction.amount,
                Transaction.title,
                Transaction.is_void,
            )
            .join_from(
                Schedule,
                RecurringOccurrence,
                RecurringOccurrence.recurring_transaction_id == Schedule.id,
            )
            .outerjoin(
                Transaction,
                (Transaction.id == RecurringOccurrence.transaction_id)
                & (Transaction.user_id == uid),
            )
            .where(Schedule.user_id == uid, RecurringOccurrence.user_id == uid)
        )
    else:
        query = owned(model, uid)
    for k in ("currency", "account_id", "category_id"):
        if value := getattr(filters, k):
            column = getattr(model, k)
            if kind == "occurrences" and k != "currency":
                column = func.coalesce(getattr(Transaction, k), column)
            query = query.where(column == value)
    if filters.date_from:
        query = query.where(day >= filters.date_from)
    if filters.date_to:
        query = query.where(day <= filters.date_to)
    query = query.order_by(day, model.id).limit(LIMIT + 1)
    today = schedules.today(db, uid)
    if kind == "occurrences":
        rows = [
            (
                o.scheduled_date,
                title or s.title,
                amount,
                s.currency,
                "VOID" if voided else o.status,
                o.transaction_id,
            )
            for s, o, amount, title, voided in db.execute(query)
        ]
    elif kind == "bills":
        rows = [
            (
                b.due_date,
                b.title,
                b.amount,
                b.currency,
                bills.view(b, today).status,
                b.payment_transaction_id or b.payment_transfer_id,
            )
            for b in db.scalars(query)
        ]
    else:
        rows = [
            (
                s.next_renewal_date,
                s.name,
                s.amount,
                s.currency,
                schedules.effective_status(s, today),
                s.billing_cycle,
            )
            for s in db.scalars(query)
        ]
    if len(rows) > LIMIT:
        raise repo.FinanceError("Narrow the range to 10,000 records.")
    return rows


def export_rows(db, uid, kind, filters):
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise repo.FinanceError("Check the date range.")
    if kind not in ("transactions", "income", "expenses"):
        if any(
            (
                filters.tag_id,
                filters.selected,
                filters.search,
                filters.kind,
                filters.source,
                filters.include_void,
                filters.void_only,
                filters.min_amount is not None,
                filters.max_amount is not None,
            )
        ):
            raise repo.FinanceError("Choose transaction export for ledger filters.")
        final = "billing_cycle" if kind == "subscriptions" else "payment_id"
        return (
            "date",
            "name",
            "amount",
            "currency",
            "status",
            final,
        ), obligations(db, uid, kind, filters)
    options = filters.model_dump()
    if kind != "transactions":
        options["kind"] = "INCOME" if kind == "income" else "EXPENSE"
    items = ledger(db, uid, options)
    tags = defaultdict(list)
    ids = [i.id for i in items if i.transaction_type != "TRANSFER"]
    for key, tag in db.execute(
        select(TransactionTagLink.transaction_id, TransactionTag.name)
        .join(TransactionTag, TransactionTag.id == TransactionTagLink.tag_id)
        .where(
            TransactionTagLink.user_id == uid,
            TransactionTag.user_id == uid,
            TransactionTagLink.transaction_id.in_(ids),
        )
        .order_by(TransactionTag.name)
    ):
        tags[key].append(tag)
    rows = (
        (
            i.transaction_date,
            i.transaction_type,
            i.amount,
            i.currency,
            i.description or i.title,
            i.account_name,
            i.category_name,
            i.reference_number,
            "|".join(tags[i.id]),
            i.title,
            i.destination_account_name,
            i.source,
            "VOID" if i.is_void else "ACTIVE",
        )
        for i in items
    )
    return (*HEADERS, "title", "destination", "source", "status"), rows


def export(db, uid, kind, filters):
    headers, rows = export_rows(db, uid, kind, filters)
    return csv_bytes(headers, rows)
