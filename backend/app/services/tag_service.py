from collections import defaultdict
from hashlib import sha256
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import BulkRequest, Transaction, TransactionTag, TransactionTagLink
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.schemas.finance import TransactionUpdate
from app.services import finance_service as finance


def list_tags(db: Session, *, owner_id: UUID, include_archived: bool = False, transaction_id=None):
    usage = (
        select(TransactionTagLink.tag_id, func.count().label("usage_count"))
        .where(TransactionTagLink.user_id == owner_id)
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
    if transaction_id:
        repo.record(db, Transaction, owner_id, transaction_id)
        stmt = stmt.where(
            TransactionTag.id.in_(
                select(TransactionTagLink.tag_id).where(
                    TransactionTagLink.user_id == owner_id,
                    TransactionTagLink.transaction_id == transaction_id,
                )
            )
        )
    rows = db.execute(stmt).all()
    result = []
    for tag, count in rows:
        tag.usage_count = int(count)
        result.append(tag)
    return result


def save(db, owner_id, changes, tag_id=None):
    tag = (
        repo.record(db, TransactionTag, owner_id, tag_id, lock=True)
        if tag_id
        else TransactionTag(user_id=owner_id)
    )
    if "name" in changes and db.scalar(
        owned(TransactionTag, owner_id).where(
            func.lower(TransactionTag.name) == func.lower(changes["name"]),
            TransactionTag.id != tag_id,
        )
    ):
        raise repo.Conflict("A tag with this name already exists.")
    for key, value in changes.items():
        setattr(tag, key, value)
    db.add(tag)
    db.flush()
    tag.usage_count = (
        db.scalar(
            select(func.count())
            .select_from(TransactionTagLink)
            .where(TransactionTagLink.tag_id == tag.id, TransactionTagLink.user_id == owner_id)
        )
        or 0
    )
    return tag


def delete_tag(db: Session, *, owner_id: UUID, tag_id: UUID):
    tag = repo.record(db, TransactionTag, owner_id, tag_id, lock=True)
    if db.scalar(
        select(TransactionTagLink.tag_id).where(
            TransactionTagLink.user_id == owner_id, TransactionTagLink.tag_id == tag_id
        )
    ):
        raise repo.Conflict("Archive a tag that is still in use.")
    db.delete(tag)


def assign(db, actor, ids, tag_ids, action="replace"):
    keys = set(tag_ids)
    rows = db.scalars(owned(TransactionTag, actor.id).where(TransactionTag.id.in_(keys))).all()
    if len(keys) != len(rows):
        raise repo.NotFound("Tag not found.")
    archived = {t.id for t in rows if t.is_archived}
    link = TransactionTagLink
    current = defaultdict(set)
    for key, tag in db.execute(
        select(link.transaction_id, link.tag_id).where(
            link.user_id == actor.id, link.transaction_id.in_(ids)
        )
    ):
        current[key].add(tag)
    for key in ids:
        old = current[key]
        final = old | keys if action == "add" else old - keys if action == "remove" else keys
        if len(final) > 20 or (final - old) & archived:
            raise repo.FinanceError("Use up to 20 tags. Archived tags cannot be added.")
        if old == final:
            continue
        if old - final:
            db.execute(
                delete(link).where(
                    link.user_id == actor.id,
                    link.transaction_id == key,
                    link.tag_id.in_(old - final),
                )
            )
        for tag in final - old:
            db.add(link(user_id=actor.id, transaction_id=key, tag_id=tag))
        finance.audit_transaction_update(db, actor, key)
    db.flush()


def bulk(db, user, data):
    digest = sha256(data.model_dump_json().encode()).hexdigest()
    prior = db.scalar(
        owned(BulkRequest, user.id).where(BulkRequest.request_key == data.request_key)
    )
    ids = data.transaction_ids
    if prior:
        if prior.digest != digest:
            raise repo.Conflict("This request was already used for a different selection.")
        return dict(count=len(ids), replay=True)
    entries = db.scalars(
        owned(Transaction, user.id)
        .where(Transaction.id.in_(ids))
        .order_by(Transaction.transaction_type, Transaction.id)
        .with_for_update()
    ).all()
    if len(entries) != len(ids):
        raise repo.NotFound("Select income and expense entries only.")
    if any(t.is_void for t in entries):
        raise repo.Conflict("Voided entries cannot be changed.")
    if data.action in ("add", "remove"):
        assign(db, user, ids, data.tag_ids, data.action)
    elif data.action == "category":
        patch = TransactionUpdate(category_id=data.category_id)
        for t in entries:
            finance.update_transaction(db, user, t.id, patch)
    else:
        # Release expenses before testing income reversals against available funds.
        for t in entries:
            finance.void_transaction(db, user, t.id)
    db.add(BulkRequest(user_id=user.id, request_key=data.request_key, digest=digest))
    return dict(count=len(ids), replay=False)
