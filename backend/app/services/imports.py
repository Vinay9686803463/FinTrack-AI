"""Strict CSV preview. Confirmation takes only row decisions, never client ledger data."""

import csv
import hashlib
import io
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import or_, select

from app.models import (
    Account,
    Category,
    ImportBatch,
    ImportBatchRow,
    TransactionTag,
    TransactionTagLink,
)
from app.repositories import finance_repository as repo
from app.repositories.ownership import owned
from app.schemas.finance import TransactionCreate
from app.services import categorization_service as categorization
from app.services import duplicates
from app.services import finance_service as finance

REQUIRED = ("date", "type", "amount", "currency", "description", "account", "category")
HEADERS = (*REQUIRED, "reference", "tags")
MAX_BYTES = 512 * 1024
MAX_ROWS = 500


def parse(raw, filename, mapping):
    if (
        not filename
        or len(filename) > 150
        or PurePath(filename).name != filename
        or not filename.lower().endswith(".csv")
        or re.search(r"[\\:\x00-\x1f]", filename)
    ):
        raise repo.FinanceError("Choose a CSV filename without directory components.")
    if not 0 < len(raw) <= MAX_BYTES:
        raise repo.FinanceError("Choose a non-empty CSV up to 512 KiB.")
    try:
        text = raw.decode("utf-8-sig")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text):
            raise repo.FinanceError("CSV contains unsupported control characters.")
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        headers = [h.strip() for h in next(reader)]
        normalized = {h.lower(): i for i, h in enumerate(headers)}
        if (
            not 2 <= len(headers) <= 32
            or len(normalized) != len(headers)
            or any(not h or len(h) > 80 for h in headers)
        ):
            raise repo.FinanceError("Expected distinct column headers (2–32 columns).")
        indices = {h: normalized.get(mapping.columns.get(h, h).lower()) for h in HEADERS}
        mapped = [v for v in indices.values() if v is not None]
        if len(mapped) != len(set(mapped)) or set(mapping.columns) - set(HEADERS):
            raise repo.FinanceError("Map each column only once.")
        rows = []
        for number, row in enumerate(reader, 2):
            if not any(f.strip() for f in row):
                continue
            if len(rows) >= MAX_ROWS or any(len(f) > 500 for f in row):
                raise repo.FinanceError("Maximum 500 records and 500 characters per field.")
            fields = {
                k: row[i].strip() if i is not None and i < len(row) else ""
                for k, i in indices.items()
            }
            rows.append(
                dict(
                    number=number,
                    **fields,
                    error=None if len(row) == len(headers) else "Wrong number of columns.",
                )
            )
        if not rows:
            raise repo.FinanceError("The CSV has no records.")
        return headers, [h for h in REQUIRED if indices[h] is None], rows
    except (UnicodeError, csv.Error, StopIteration):
        raise repo.FinanceError("Use a well-formed UTF-8 CSV with a header.") from None


def lookup(items):
    names = defaultdict(list)
    by_id = {}
    for item in items:
        names[item.name.strip().casefold()].append(item)
        by_id[item.id] = item

    def resolve(name, overrides, label, kind=None):
        matches = (
            ([by_id[overrides[name]]] if overrides.get(name) in by_id else [])
            if name in overrides
            else names[name.casefold()]
        )
        if kind:
            matches = [m for m in matches if m.category_type == kind]
        if len(matches) != 1:
            raise repo.FinanceError(f"Choose a valid, unambiguous {label}.")
        return matches[0]

    return resolve


def validate_row(row, mapping, accounts, categories, tags):
    kind = row["type"].upper()
    if kind not in ("INCOME", "EXPENSE"):
        raise repo.FinanceError("Type must be INCOME or EXPENSE.")
    account = accounts(row["account"], mapping.accounts, "account")
    if account.currency != row["currency"]:
        raise repo.FinanceError("Currency must match the account.")
    category = categories(row["category"], mapping.categories, "category", kind)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]) or not re.fullmatch(
        r"\d{1,17}(\.\d{1,2})?", row["amount"]
    ):
        raise repo.FinanceError("Use YYYY-MM-DD and a positive decimal amount.")
    tag_ids = {
        str(tags(name.strip(), {}, "tag").id) for name in row["tags"].split("|") if name.strip()
    }
    if len(tag_ids) > 20 or len(row["reference"]) > 120:
        raise repo.FinanceError("Use at most 20 tags and 120 reference characters.")
    draft = TransactionCreate(
        account_id=account.id,
        category_id=category.id,
        transaction_type=kind,
        amount=row["amount"],
        transaction_date=row["date"],
        title=row["description"][:200],
        description=row["description"],
        reference_number=row["reference"] or None,
    )
    return draft, sorted(tag_ids)


def preview(db, uid, raw, filename, mapping):
    headers, missing, rows = parse(raw, filename, mapping)
    checksum = hashlib.sha256(raw).hexdigest()
    seen = (
        db.scalar(
            select(ImportBatch.id)
            .where(
                ImportBatch.user_id == uid,
                ImportBatch.file_checksum == checksum,
                ImportBatch.status == "CONFIRMED",
            )
            .limit(1)
        )
        is not None
    )
    if missing:
        return dict(id=None, headers=headers, missing=missing, rows=[], seen_file=seen)
    accounts = lookup(db.scalars(owned(Account, uid).where(Account.is_active)))
    categories = lookup(
        db.scalars(
            select(Category).where(
                Category.is_active, or_(Category.user_id == uid, Category.user_id.is_(None))
            )
        )
    )
    tags = lookup(db.scalars(owned(TransactionTag, uid).where(~TransactionTag.is_archived)))
    valid = []
    for row in rows:
        row["status"] = "INVALID"
        if row["error"]:
            continue
        try:
            draft, tag_ids = validate_row(row, mapping, accounts, categories, tags)
            row.update(draft=draft.model_dump(mode="json"), tag_ids=tag_ids)
            valid.append((row, draft))
        except repo.FinanceError as exc:
            row["error"] = str(exc)
        except ValidationError:
            row["error"] = "Check the date, description and positive amount."
    keys, refs = duplicates.matches(db, uid, [(d, r["currency"]) for r, d in valid])
    merchant_keys = {categorization.normalize_merchant(row["description"]) for row, _ in valid} - {
        ""
    }
    all_categories, preferences = categorization.preload_suggestion_context(
        db, uid, merchant_keys=merchant_keys
    )
    categories_by_type = {
        kind: {cid: c for cid, c in all_categories.items() if c.category_type == kind}
        for kind in ("INCOME", "EXPENSE")
    }
    for row, draft in valid:
        key = duplicates.fingerprint(draft, row["currency"])
        row["fingerprint"] = key
        row["status"] = (
            "EXACT" if draft.reference_number in refs else "POSSIBLE" if key in keys else "READY"
        )
        keys.add(key)
        if draft.reference_number:
            refs.add(draft.reference_number)
        suggestion = categorization.suggest_for_text_preloaded(
            categories=categories_by_type.get(row["type"].upper(), all_categories),
            preferences=preferences,
            merchant_name=None,
            description=row["description"],
        )
        if (
            suggestion
            and suggestion.category_id
            and str(suggestion.category_id) != str(draft.category_id)
        ):
            row["suggested_category_id"] = str(suggestion.category_id)
            row["suggested_category_name"] = suggestion.category_name
            row["suggestion_confidence"] = suggestion.confidence
            row["suggestion_explanation"] = suggestion.explanation
            row["suggestion_source"] = suggestion.source
    batch = ImportBatch(
        user_id=uid,
        file_name=filename,
        file_checksum=checksum,
        preview=rows,
        total_rows=len(rows),
        failed_rows=len(rows) - len(valid),
        duplicate_rows=sum(r["status"] in ("EXACT", "POSSIBLE") for r in rows),
    )
    db.add(batch)
    db.flush()
    return dict(id=batch.id, headers=headers, missing=[], rows=rows, seen_file=seen)


def confirm(db, user, key, decisions):
    batch = repo.record(db, ImportBatch, user.id, key, lock=True)
    if batch.status == "CONFIRMED":
        return batch
    if not batch.preview or batch.created_at < datetime.now(UTC) - timedelta(days=1):
        raise repo.Conflict("Preview expired. Upload again.")
    rows = batch.preview
    skipped = set(decisions.skip)
    accepted = set(decisions.import_possible)
    if (
        skipped & accepted
        or skipped - {r["number"] for r in rows}
        or accepted - {r["number"] for r in rows if r["status"] == "POSSIBLE"}
    ):
        raise repo.FinanceError("Invalid duplicate decisions.")
    selected = []
    overrides = decisions.category_overrides or {}
    if set(overrides) - {r["number"] for r in rows}:
        raise repo.FinanceError("Invalid category override.")
    for row in rows:
        n = row["number"]
        status = row["status"]
        if status in ("POSSIBLE", "EXACT", "INVALID") and n not in skipped | accepted:
            raise repo.FinanceError("Review all errors and duplicates before confirmation.")
        if n not in skipped:
            draft_data = dict(row["draft"])
            if n in overrides:
                category = db.scalar(
                    select(Category).where(
                        Category.id == overrides[n],
                        or_(Category.user_id == user.id, Category.user_id.is_(None)),
                        Category.is_active.is_(True),
                        Category.category_type == draft_data["transaction_type"],
                    )
                )
                if category is None:
                    raise repo.FinanceError("Invalid category override.")
                draft_data["category_id"] = str(category.id)
            selected.append((row, TransactionCreate.model_validate(draft_data)))
    keys, refs = duplicates.matches(db, user.id, [(d, r["currency"]) for r, d in selected])
    needed = {UUID(k) for r, _ in selected for k in r["tag_ids"]}
    if needed != set(
        db.scalars(
            select(TransactionTag.id).where(
                TransactionTag.user_id == user.id,
                ~TransactionTag.is_archived,
                TransactionTag.id.in_(needed),
            )
        )
    ):
        raise repo.Conflict("Tags changed. Preview again.")
    for row, draft in selected:
        n = row["number"]
        if draft.reference_number in refs or (row["fingerprint"] in keys and n not in accepted):
            raise repo.Conflict(f"Duplicate at row {n}. Preview again.")
        keys.add(row["fingerprint"])
        if draft.reference_number:
            refs.add(draft.reference_number)
    posted = finance.import_transactions(db, user, selected)
    links = [
        dict(user_id=user.id, transaction_id=posted[row["number"]], tag_id=UUID(tag))
        for row, _ in selected
        for tag in row["tag_ids"]
    ]
    if links:
        db.execute(TransactionTagLink.__table__.insert(), links)
    outcomes = []
    for row in rows:
        n = row["number"]
        status = (
            "IMPORTED"
            if n in posted
            else "FAILED"
            if row["error"]
            else "DUPLICATE"
            if row["status"] in ("EXACT", "POSSIBLE")
            else "SKIPPED"
        )
        outcomes.append(
            dict(
                user_id=user.id,
                batch_id=key,
                row_number=n,
                status=status,
                error_message=row["error"],
                transaction_id=posted.get(n),
                fingerprint=row.get("fingerprint"),
                external_reference=row["reference"][:120] or None,
            )
        )
    db.execute(ImportBatchRow.__table__.insert(), outcomes)
    batch.status = "CONFIRMED"
    batch.preview = None
    batch.imported_rows = len(posted)
    batch.summary = f"{len(posted)} imported · {len(rows) - len(posted)} skipped"
    db.flush()
    return batch
