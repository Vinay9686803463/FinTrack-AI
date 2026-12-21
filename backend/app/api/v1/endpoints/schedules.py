from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import joinedload

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.models import RecurringOccurrence, Subscription
from app.models import RecurringTransaction as Schedule
from app.repositories import finance_repository as repo
from app.repositories import workflows
from app.repositories.ownership import owned
from app.schemas import schedules as schema
from app.schemas.finance import Page
from app.services import schedules as service

router = APIRouter(tags=["Schedules"], dependencies=[Depends(csrf), Depends(workflow_limit)])
Filters = Annotated[schema.Listing, Query()]


@router.get("/recurring", response_model=Page[schema.ScheduleView])
def schedules(db: DB, user: Verified, filters: Filters):
    query = workflows.listing(
        service.standalone(user.id),
        Schedule,
        filters,
        Schedule.title,
        Schedule.next_execution_date,
        Schedule.status,
    )
    return workflows.paginate(db, query, filters.page, filters.page_size)


@router.post("/recurring", response_model=schema.ScheduleView, status_code=201)
def create(db: DB, user: Verified, data: schema.ScheduleInput):
    item = service.save(db, user, data)
    db.commit()
    return item


@router.get("/recurring/{key}", response_model=schema.ScheduleView)
def schedule(db: DB, user: Verified, key: UUID):
    return repo.record(db, Schedule, user.id, key)


@router.put("/recurring/{key}", response_model=schema.ScheduleView)
def replace(db: DB, user: Verified, key: UUID, data: schema.ScheduleInput):
    item = service.save(db, user, data, repo.record(db, Schedule, user.id, key, lock=True))
    db.commit()
    return item


@router.get("/recurring/{key}/preview", response_model=list[date])
def preview(db: DB, user: Verified, key: UUID, count: int = Query(6, ge=1, le=24)):
    return service.preview(repo.record(db, Schedule, user.id, key), count)


@router.get("/recurring/{key}/occurrences", response_model=Page[schema.OccurrenceView])
def history(db: DB, user: Verified, key: UUID, page: int = Query(1, ge=1, le=1000000)):
    repo.record(db, Schedule, user.id, key)
    query = owned(RecurringOccurrence, user.id).where(
        RecurringOccurrence.recurring_transaction_id == key
    )
    return workflows.paginate(
        db, query.order_by(RecurringOccurrence.scheduled_date.desc()), page, 20
    )


@router.post("/recurring/{key}/occurrences", response_model=schema.OccurrenceView)
def process(db: DB, user: Verified, key: UUID, data: schema.OccurrenceInput):
    event = service.process(db, user, key, data.scheduled_date, skip=data.skip)
    db.commit()
    return event


@router.post("/recurring/{key}/{action}", response_model=schema.ScheduleView)
def change(db: DB, user: Verified, key: UUID, action: Literal["pause", "resume", "cancel"]):
    item = service.transition(db, user, repo.record(db, Schedule, user.id, key, lock=True), action)
    db.commit()
    return item


@router.get("/subscriptions", response_model=Page[schema.SubscriptionView])
def subscriptions(db: DB, user: Verified, filters: Filters):
    day = service.today(db, user.id)
    query = workflows.listing(
        owned(Subscription, user.id).options(joinedload(Subscription.schedule)),
        Subscription,
        filters,
        Subscription.name,
        Subscription.next_renewal_date,
        service.subscription_status(day),
    )
    result = workflows.paginate(db, query, filters.page, filters.page_size)
    result["items"] = [service.subscription_view(s, day) for s in result["items"]]
    return result


@router.get("/subscriptions/summary", response_model=dict[str, schema.Costs])
def costs(db: DB, user: Verified):
    return service.costs(db, user.id)


@router.post("/subscriptions", response_model=schema.SubscriptionView, status_code=201)
def subscribe(db: DB, user: Verified, data: schema.SubscriptionInput):
    item = service.subscribe(db, user, data)
    db.commit()
    return item


@router.put("/subscriptions/{key}", response_model=schema.SubscriptionView)
def revise(db: DB, user: Verified, key: UUID, data: schema.SubscriptionInput):
    item = service.subscribe(db, user, data, repo.record(db, Subscription, user.id, key, lock=True))
    db.commit()
    return item
