from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.dependencies import DB, Verified, csrf, workflow_limit
from app.models import Transaction
from app.repositories import finance_repository as repo
from app.schemas.tags import TagAssign, TagCreate, TagResponse, TagUpdate
from app.services import tag_service as tags

router = APIRouter(
    prefix="/tags", tags=["Tags"], dependencies=[Depends(csrf), Depends(workflow_limit)]
)


@router.get("", response_model=list[TagResponse])
def list_tags(user: Verified, db: DB, include_archived: bool = False):
    return tags.list_tags(db, owner_id=user.id, include_archived=include_archived)


@router.post("", response_model=TagResponse, status_code=201)
def create_tag(data: TagCreate, user: Verified, db: DB):
    tag = tags.save(db, user.id, data.model_dump())
    db.commit()
    return tag


@router.patch("/{tag_id}", response_model=TagResponse)
def update_tag(tag_id: UUID, data: TagUpdate, user: Verified, db: DB):
    tag = tags.save(db, user.id, data.model_dump(exclude_unset=True), tag_id)
    db.commit()
    return tag


@router.delete("/{tag_id}", status_code=204)
def delete_tag(tag_id: UUID, user: Verified, db: DB):
    tags.delete_tag(db, owner_id=user.id, tag_id=tag_id)
    db.commit()


@router.get("/transaction/{transaction_id}", response_model=list[TagResponse])
def transaction_tags(transaction_id: UUID, user: Verified, db: DB):
    return tags.list_tags(
        db, owner_id=user.id, transaction_id=transaction_id, include_archived=True
    )


@router.put("/transaction/{transaction_id}", response_model=list[TagResponse])
def set_transaction_tags(transaction_id: UUID, data: TagAssign, user: Verified, db: DB):
    if repo.record(db, Transaction, user.id, transaction_id, lock=True).is_void:
        raise repo.Conflict("Voided entries cannot be changed.")
    tags.assign(db, user, [transaction_id], data.tag_ids)
    db.commit()
    return transaction_tags(transaction_id, user, db)
