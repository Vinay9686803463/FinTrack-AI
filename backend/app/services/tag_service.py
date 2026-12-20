from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Transaction, TransactionTag, TransactionTagLink
from app.repositories.finance_repository import FinanceError
from app.repositories.ownership import ResourceNotFound


def list_tags(db: Session, *, owner_id: UUID, include_archived: bool = False):
    usage = (
        select(TransactionTagLink.tag_id, func.count().label("usage_count"))
        .group_by(TransactionTagLink.tag_id)
        .subquery()
    )
    stmt = (
        select(TransactionTag, func.coalesce(usage.c.usage_count, 0))
        .outerjoin(usage, usage.c.tag_id == TransactionTag.id)
        .where(TransactionTag.user_id == owner_id)
        .order_by(TransactionTag.name.asc())
    )
    if not include_archived:
        stmt = stmt.where(TransactionTag.is_archived.is_(False))
    rows = db.execute(stmt).all()
    result = []
    for tag, count in rows:
        tag.usage_count = int(count)
        result.append(tag)
    return result


def create_tag(db: Session, *, owner_id: UUID, name: str, color: str | None):
    tag = TransactionTag(user_id=owner_id, name=name, color=color)
    db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise FinanceError(409, "conflict", "A tag with this name already exists.") from None
    db.refresh(tag)
    tag.usage_count = 0
    return tag


def get_tag(db: Session, *, owner_id: UUID, tag_id: UUID) -> TransactionTag:
    tag = db.scalar(
        select(TransactionTag).where(
            TransactionTag.id == tag_id, TransactionTag.user_id == owner_id
        )
    )
    if not tag:
        raise ResourceNotFound("Tag not found.")
    return tag


def update_tag(db: Session, *, owner_id: UUID, tag_id: UUID, **changes):
    tag = get_tag(db, owner_id=owner_id, tag_id=tag_id)
    for key, value in changes.items():
        if value is not None or key == "is_archived":
            setattr(tag, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise FinanceError(409, "conflict", "A tag with this name already exists.") from None
    db.refresh(tag)
    tag.usage_count = (
        db.scalar(
            select(func.count())
            .select_from(TransactionTagLink)
            .where(TransactionTagLink.tag_id == tag.id)
        )
        or 0
    )
    return tag


def delete_tag(db: Session, *, owner_id: UUID, tag_id: UUID):
    tag = get_tag(db, owner_id=owner_id, tag_id=tag_id)
    db.delete(tag)
    db.commit()


def set_transaction_tags(db: Session, *, owner_id: UUID, transaction_id: UUID, tag_ids: list[UUID]):
    tx = db.scalar(
        select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == owner_id)
    )
    if not tx:
        raise ResourceNotFound("Transaction not found.")
    unique = list(dict.fromkeys(tag_ids))
    if unique:
        found = db.scalars(
            select(TransactionTag.id).where(
                TransactionTag.user_id == owner_id, TransactionTag.id.in_(unique)
            )
        ).all()
        if len(set(found)) != len(unique):
            raise ResourceNotFound("One or more tags were not found.")
    db.query(TransactionTagLink).filter(
        TransactionTagLink.user_id == owner_id, TransactionTagLink.transaction_id == transaction_id
    ).delete()
    for tag_id in unique:
        db.add(TransactionTagLink(user_id=owner_id, transaction_id=transaction_id, tag_id=tag_id))
    db.commit()
    return list_tags_for_transaction(db, owner_id=owner_id, transaction_id=transaction_id)


def list_tags_for_transaction(db: Session, *, owner_id: UUID, transaction_id: UUID):
    rows = db.scalars(
        select(TransactionTag)
        .join(TransactionTagLink, TransactionTagLink.tag_id == TransactionTag.id)
        .where(
            TransactionTagLink.transaction_id == transaction_id, TransactionTag.user_id == owner_id
        )
        .order_by(TransactionTag.name.asc())
    ).all()
    for t in rows:
        t.usage_count = 0
    return rows
