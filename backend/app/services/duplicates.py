import hashlib
import json

from sqlalchemy import or_, select

from app.models import Account, ImportBatchRow, Transaction
from app.repositories.finance_repository import Conflict


class PossibleDuplicate(Conflict):
    code = "possible_duplicate"


def fingerprint(data, currency):
    label = " ".join((data.description or data.title).casefold().split())
    fields = [
        str(data.account_id),
        str(data.transaction_date),
        f"{data.amount:.2f}",
        currency,
        data.transaction_type,
        label,
    ]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def matches(db, uid, drafts, exclude=None):
    """Check both the current ledger and the original fingerprints of imported rows."""
    days = {d.transaction_date for d, _ in drafts}
    references = {d.reference_number for d, _ in drafts if d.reference_number}
    wanted = {fingerprint(d, c) for d, c in drafts}
    existing = set()
    exact = set()
    query = (
        select(Transaction, Account.currency)
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == uid,
            Account.user_id == uid,
            or_(
                Transaction.transaction_date.in_(days), Transaction.reference_number.in_(references)
            ),
        )
    )
    if exclude:
        query = query.where(Transaction.id != exclude)
    for item, currency in db.execute(query.execution_options(yield_per=500)):
        key = fingerprint(item, currency)
        if key in wanted:
            existing.add(key)
        if item.reference_number in references:
            exact.add(item.reference_number)
    prior = select(ImportBatchRow.fingerprint, ImportBatchRow.external_reference).where(
        ImportBatchRow.user_id == uid,
        ImportBatchRow.status == "IMPORTED",
        or_(
            ImportBatchRow.fingerprint.in_(wanted),
            ImportBatchRow.external_reference.in_(references),
        ),
    )
    if exclude:
        prior = prior.where(ImportBatchRow.transaction_id.is_distinct_from(exclude))
    for key, ref in db.execute(prior.distinct()):
        existing.add(key)
        if ref:
            exact.add(ref)
    return existing, exact


def check_manual(db, uid, data, currency, confirm, original=None):
    from app.repositories.ownership import owned

    if (
        not original
        and data.idempotency_key
        and db.scalar(
            owned(Transaction, uid).where(Transaction.idempotency_key == data.idempotency_key)
        )
    ):
        return
    if original and fingerprint(original, currency) == fingerprint(data, currency):
        if original.reference_number == data.reference_number:
            return
        confirm = True
    keys, refs = matches(db, uid, [(data, currency)], original.id if original else None)
    if data.reference_number and data.reference_number in refs:
        raise Conflict("That external reference has already been recorded.")
    if not confirm and fingerprint(data, currency) in keys:
        raise PossibleDuplicate("A similar transaction already exists. Save another?")
