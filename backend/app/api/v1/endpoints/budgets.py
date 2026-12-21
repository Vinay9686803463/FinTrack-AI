from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.schemas.budgets import (
    BudgetAllocationResponse,
    BudgetAllocationUpdate,
    BudgetCreate,
    BudgetPeriodRecordResponse,
    BudgetResponse,
    BudgetSummary,
    BudgetUpdate,
    Comparison,
    Rollover,
)
from app.services import budget_service as budgets

router = APIRouter(
    prefix="/budgets", tags=["Budgets"], dependencies=[Depends(csrf), Depends(workflow_limit)]
)


@router.get("", response_model=list[BudgetResponse])
def list_budgets(
    user: Verified,
    db: DB,
    include_archived: bool = False,
    currency: Annotated[str | None, Query(pattern="^[A-Z]{3}$")] = None,
    page: int = Query(1, ge=1, le=1000),
    page_size: int = Query(50, ge=1, le=100),
):
    return budgets.list_budgets(
        db,
        user.id,
        include_archived=include_archived,
        currency=currency,
        page=page,
        page_size=page_size,
    )


@router.get("/summary", response_model=BudgetSummary)
def budget_summary(user: Verified, db: DB, currency: str = Query("INR", pattern="^[A-Z]{3}$")):
    return budgets.summary(db, user.id, currency=currency.upper())


@router.post("", response_model=BudgetResponse, status_code=201)
def create_budget(data: BudgetCreate, user: Verified, db: DB):
    result = budgets.create_budget(db, user, data)
    db.commit()
    return result


@router.get("/{budget_id}", response_model=BudgetResponse)
def get_budget(budget_id: UUID, user: Verified, db: DB):
    return budgets.get_budget(db, user.id, budget_id)


@router.patch("/{budget_id}", response_model=BudgetResponse)
def update_budget(budget_id: UUID, data: BudgetUpdate, user: Verified, db: DB):
    result = budgets.update_budget(db, user, budget_id, data)
    db.commit()
    return result


@router.post("/{budget_id}/archive", response_model=BudgetResponse)
def archive_budget(budget_id: UUID, user: Verified, db: DB):
    result = budgets.archive_budget(db, user, budget_id, archived=True)
    db.commit()
    return result


@router.post("/{budget_id}/restore", response_model=BudgetResponse)
def restore_budget(budget_id: UUID, user: Verified, db: DB):
    result = budgets.archive_budget(db, user, budget_id, archived=False)
    db.commit()
    return result


@router.get("/{budget_id}/periods", response_model=list[BudgetPeriodRecordResponse])
def list_budget_periods(
    budget_id: UUID, user: Verified, db: DB, page: int = Query(1, ge=1, le=1000)
):
    return budgets.list_periods(db, user.id, budget_id, page=page)


@router.get("/{budget_id}/comparison", response_model=Comparison)
def comparison(budget_id: UUID, user: Verified, db: DB):
    return budgets.comparison(db, user.id, budget_id)


@router.get("/{budget_id}/allocations", response_model=list[BudgetAllocationResponse])
def list_allocations(budget_id: UUID, user: Verified, db: DB):
    return budgets.list_allocations(db, user.id, budget_id)


@router.put("/{budget_id}/allocations", response_model=list[BudgetAllocationResponse])
def set_allocations(budget_id: UUID, data: BudgetAllocationUpdate, user: Verified, db: DB):
    result = budgets.set_allocations(
        db, user, budget_id, [a.model_dump() for a in data.allocations]
    )
    db.commit()
    return result


@router.post("/{budget_id}/rollover", response_model=BudgetResponse)
def rollover_budget(budget_id: UUID, data: Rollover, user: Verified, db: DB):
    result = budgets.apply_rollover(db, user, budget_id, data.period_end)
    db.commit()
    return result
