from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DB, Verified, csrf
from app.repositories import finance_repository as repo
from app.schemas.finance import CategoryCreate, CategoryResponse, CategoryUpdate
from app.services import finance_service as finance

router = APIRouter(prefix="/categories", tags=["Categories"], dependencies=[Depends(csrf)])


@router.get("", response_model=list[CategoryResponse])
def list_categories(
    user: Verified,
    db: DB,
    kind: Annotated[str | None, Query(pattern="^(INCOME|EXPENSE)$")] = None,
    include_archived: bool = False,
):
    return finance.list_categories(db, user.id, kind=kind, include_archived=include_archived)


@router.post("", response_model=CategoryResponse, status_code=201)
def create_category(data: CategoryCreate, user: Verified, db: DB):
    category = finance.create_category(db, user, data)
    db.commit()
    db.refresh(category)
    return finance.category_payload(category, 0)


@router.get("/{category_id}", response_model=CategoryResponse)
def get_category(category_id: UUID, user: Verified, db: DB):
    category = repo.category(db, user.id, category_id)
    counts = repo.usage_counts(db, user.id, [category.id])
    return finance.category_payload(category, counts.get(category.id, 0))


@router.patch("/{category_id}", response_model=CategoryResponse)
def update_category(category_id: UUID, data: CategoryUpdate, user: Verified, db: DB):
    category = finance.update_category(db, user, category_id, data)
    db.commit()
    db.refresh(category)
    counts = repo.usage_counts(db, user.id, [category.id])
    return finance.category_payload(category, counts.get(category.id, 0))


@router.post("/{category_id}/archive", response_model=CategoryResponse)
def archive_category(category_id: UUID, user: Verified, db: DB):
    category = finance.set_category_status(db, user, category_id, active=False)
    db.commit()
    db.refresh(category)
    counts = repo.usage_counts(db, user.id, [category.id])
    return finance.category_payload(category, counts.get(category.id, 0))


@router.post("/{category_id}/restore", response_model=CategoryResponse)
def restore_category(category_id: UUID, user: Verified, db: DB):
    category = finance.set_category_status(db, user, category_id, active=True)
    db.commit()
    db.refresh(category)
    counts = repo.usage_counts(db, user.id, [category.id])
    return finance.category_payload(category, counts.get(category.id, 0))
