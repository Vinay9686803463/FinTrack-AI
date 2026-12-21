from calendar import monthrange
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.models import BillReminder as Bill
from app.repositories import finance_repository as repo
from app.repositories import workflows
from app.repositories.ownership import owned
from app.schemas.bills import BillInput, BillView, Upcoming
from app.schemas.finance import Currency, Page
from app.schemas.schedules import Listing
from app.services import bills, schedules

router = APIRouter(tags=["Bills"], dependencies=[Depends(csrf), Depends(workflow_limit)])


@router.get("/upcoming", response_model=Upcoming)
def upcoming(db: DB, user: Verified, currency: Currency = "INR"):
    return bills.upcoming(db, user.id, currency)


@router.get("/bills", response_model=Page[BillView])
def listing(db: DB, user: Verified, filters: Annotated[Listing, Query()]):
    day = schedules.today(db, user.id)
    query = workflows.listing(
        owned(Bill, user.id), Bill, filters, Bill.title, Bill.due_date, bills.status(day)
    )
    result = workflows.paginate(db, query, filters.page, filters.page_size)
    result["items"] = [bills.view(b, day) for b in result["items"]]
    return result


@router.get("/bills/calendar", response_model=dict[date, int])
def calendar(db: DB, user: Verified, month: date):
    start = month.replace(day=1)
    end = month.replace(day=monthrange(month.year, month.month)[1])
    rows = db.execute(
        select(Bill.due_date, func.count())
        .where(
            Bill.user_id == user.id, Bill.due_date.between(start, end), Bill.status != "CANCELLED"
        )
        .group_by(Bill.due_date)
    )
    return {day: count for day, count in rows}


def finish(db, user, item):
    result = bills.view(item, schedules.today(db, user.id))
    db.commit()
    return result


@router.post("/bills", response_model=BillView, status_code=201)
def create(db: DB, user: Verified, data: BillInput):
    return finish(db, user, bills.save(db, user, data))


@router.put("/bills/{key}", response_model=BillView)
def edit(db: DB, user: Verified, key: UUID, data: BillInput):
    return finish(
        db, user, bills.save(db, user, data, repo.record(db, Bill, user.id, key, lock=True))
    )


@router.delete("/bills/{key}", response_model=BillView)
def cancel(db: DB, user: Verified, key: UUID):
    bill = repo.record(db, Bill, user.id, key, lock=True)
    if bill.is_paid:
        raise repo.Conflict("Paid bills stay in history.")
    bill.status = "CANCELLED"
    bill.next_due_date = None
    return finish(db, user, bill)


@router.post("/bills/{key}/pay", response_model=BillView)
def pay(db: DB, user: Verified, key: UUID):
    bill = repo.record(db, Bill, user.id, key, lock=True)
    return finish(db, user, bills.pay(db, user, bill, schedules.today(db, user.id)))
