from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.dependencies import DB, Verified, csrf
from app.schemas.tags import TagAssign, TagCreate, TagResponse, TagUpdate
from app.services import tag_service as tags

router = APIRouter(prefix="/tags", tags=["Tags"], dependencies=[Depends(csrf)])


@router.get("", response_model=list[TagResponse])
def list_tags(user: Verified, db: DB, include_archived: bool = False):
    return tags.list_tags(db, owner_id=user.id, include_archived=include_archived)


@router.post("", response_model=TagResponse, status_code=201)
def create_tag(data: TagCreate, user: Verified, db: DB):
    return tags.create_tag(db, owner_id=user.id, name=data.name, color=data.color)


@router.patch("/{tag_id}", response_model=TagResponse)
def update_tag(tag_id: UUID, data: TagUpdate, user: Verified, db: DB):
    return tags.update_tag(
        db, owner_id=user.id, tag_id=tag_id, **data.model_dump(exclude_unset=True)
    )


@router.delete("/{tag_id}", status_code=204)
def delete_tag(tag_id: UUID, user: Verified, db: DB):
    tags.delete_tag(db, owner_id=user.id, tag_id=tag_id)


@router.get("/transaction/{transaction_id}", response_model=list[TagResponse])
def transaction_tags(transaction_id: UUID, user: Verified, db: DB):
    return tags.list_tags_for_transaction(db, owner_id=user.id, transaction_id=transaction_id)


@router.put("/transaction/{transaction_id}", response_model=list[TagResponse])
def set_transaction_tags(transaction_id: UUID, data: TagAssign, user: Verified, db: DB):
    return tags.set_transaction_tags(
        db, owner_id=user.id, transaction_id=transaction_id, tag_ids=data.tag_ids
    )
