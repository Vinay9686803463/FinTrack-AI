"""Deterministic expense categorization with user preferences, history and keyword rules."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AIMerchantPreference, Category, Transaction
from app.services.ai_service import AIService, AIUnavailable

MAX_BULK_IDS = 100


def normalize_merchant(value: str | None) -> str:
    """Normalize a merchant/description for matching: lowercase, alphanumerics only."""
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    return " ".join(cleaned.split())


# Deterministic keyword rules: (keywords, category name). The category name
# must match an existing owner-scoped category.
RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("swami", "kirana", "grocery", "groceries", "supermarket", "market"), "Groceries"),
    (("rent", "house"), "Housing"),
    (
        ("electricity", "power", "wifi", "internet", "water", "broadband"),
        "Utilities",
    ),
    (("bus", "uber", "ola", "train", "metro", "taxi", "fuel", "ride"), "Transport"),
    (("movie", "cinema", "park", "hobby", "gym", "entertainment"), "Entertainment"),
)


@dataclass
class Suggestion:
    transaction_id: UUID
    category_id: UUID | None = None
    category_name: str | None = None
    confidence: str | None = None
    explanation: str | None = None
    source: str | None = None


def _user_categories(db: Session, user_id: UUID) -> dict[UUID, Category]:
    return {
        category.id: category
        for category in db.scalars(
            select(Category).where(Category.user_id == user_id, Category.is_active.is_(True))
        ).all()
    }


def _preference(db: Session, user_id: UUID, merchant_key: str) -> AIMerchantPreference | None:
    return db.scalar(
        select(AIMerchantPreference).where(
            AIMerchantPreference.user_id == user_id,
            AIMerchantPreference.merchant_key == merchant_key,
        )
    )


def _history_counts(db: Session, user_id: UUID, transaction: Transaction) -> dict[UUID, int]:
    """Count past transactions of the same user that share the same merchant/description key."""
    key = normalize_merchant(transaction.merchant_name) or normalize_merchant(
        transaction.description
    )
    if not key:
        return {}
    rows = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.id != transaction.id,
            Transaction.category_id.is_not(None),
        )
    ).all()
    counts: dict[UUID, int] = {}
    for past in rows:
        past_key = normalize_merchant(past.merchant_name) or normalize_merchant(past.description)
        if past_key != key:
            continue
        if past.category_id is None:
            continue
        counts[past.category_id] = counts.get(past.category_id, 0) + 1
    return counts


def suggest(db: Session, user_id: UUID, transaction: Transaction) -> Suggestion | None:
    """Build a categorization suggestion for one transaction, or None.

    Precedence: user-approved merchant preferences > historical patterns >
    deterministic keyword rules. Suggestions never modify data.
    """
    categories = _user_categories(db, user_id)
    categories_by_name = {category.name: category for category in categories.values()}
    merchant_key = normalize_merchant(transaction.merchant_name)
    if not merchant_key:
        merchant_key = normalize_merchant(transaction.description)
    if merchant_key:
        preference = _preference(db, user_id, merchant_key)
        if preference is not None and preference.category_id in categories:
            category = categories[preference.category_id]
            return Suggestion(
                transaction_id=transaction.id,
                category_id=category.id,
                category_name=category.name,
                confidence="high",
                explanation=f"User-approved preference for merchant '{merchant_key}'.",
                source="preference",
            )
    counts = _history_counts(db, user_id, transaction)
    if counts:
        best_id = max(counts, key=lambda cid: counts[cid])
        category = db.get(Category, best_id)
        if category is not None and category.id in categories:
            count = counts[best_id]
            return Suggestion(
                transaction_id=transaction.id,
                category_id=category.id,
                category_name=category.name,
                confidence="medium",
                explanation=f"Matches {count} previous categorizations.",
                source="history",
            )
    tokens = set()
    for part in (
        normalize_merchant(transaction.merchant_name),
        normalize_merchant(transaction.description),
    ):
        tokens.update(part.split())
    for keywords, name in RULES:
        if tokens.intersection(keywords) and name in categories_by_name:
            category = categories_by_name[name]
            return Suggestion(
                transaction_id=transaction.id,
                category_id=category.id,
                category_name=category.name,
                confidence="medium",
                explanation=f"Matched keyword rule for '{name}'.",
                source="rule",
            )
    return None


class _AICategorySuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_name: str = Field(min_length=1, max_length=100)
    confidence: str = Field(pattern="^(low|medium|high)$")
    explanation: str = Field(min_length=1, max_length=300)


def ai_suggest(
    db: Session,
    ai: AIService,
    *,
    user_id: UUID,
    transaction: Transaction,
) -> Suggestion | None:
    """Optional Gemini fallback. Only call after deterministic methods return None."""
    categories = _user_categories(db, user_id)
    if not categories:
        return None
    allowed = {category.name for category in categories.values()}
    merchant = (transaction.merchant_name or "").strip()[:120]
    description = (transaction.description or "").strip()[:200]
    if not merchant and not description:
        return None
    prompt = (
        "Choose the best category for this transaction from the allowed list only. "
        "Return JSON with keys category_name, confidence, explanation. "
        "confidence must be one of low, medium, high.\n"
        f"Allowed categories: {json.dumps(sorted(allowed))}\n"
        f"Merchant: {merchant or 'unknown'}\n"
        f"Description: {description or 'none'}"
    )
    status = ai.status(db, user_id)
    if not status.consent_granted:
        raise AIUnavailable("AI data consent is required before using the assistant.")
    result = ai.generate_text(
        db=db,
        user_id=user_id,
        prompt=prompt,
        system=(
            "You categorize personal finance transactions. "
            "Use only the allowed categories. Never invent categories. "
            "Output JSON only."
        ),
        consented=status.consent_granted,
    )
    try:
        parsed = _AICategorySuggestion.model_validate_json(result.text)
    except Exception as exc:
        raise AIUnavailable("AI categorization response was invalid.") from exc
    if parsed.category_name not in allowed:
        raise AIUnavailable("AI categorization response was invalid.")
    category = next(
        category for category in categories.values() if category.name == parsed.category_name
    )
    return Suggestion(
        transaction_id=transaction.id,
        category_id=category.id,
        category_name=category.name,
        confidence=parsed.confidence,
        explanation=parsed.explanation[:300],
        source="ai",
    )


def suggest_with_fallback(
    db: Session,
    user_id: UUID,
    transaction: Transaction,
    *,
    ai: AIService | None = None,
) -> Suggestion | None:
    suggestion = suggest(db, user_id, transaction)
    if suggestion is not None or ai is None:
        return suggestion
    try:
        return ai_suggest(db, ai, user_id=user_id, transaction=transaction)
    except AIUnavailable:
        return None


def _suggest_from_preloaded(
    *,
    categories: dict[UUID, Category],
    preferences: dict[str, AIMerchantPreference],
    merchant_name: str | None,
    description: str | None,
) -> Suggestion | None:
    categories_by_name = {category.name: category for category in categories.values()}
    merchant_key = normalize_merchant(merchant_name)
    if not merchant_key:
        merchant_key = normalize_merchant(description)
    if merchant_key:
        preference = preferences.get(merchant_key)
        if preference is not None and preference.category_id in categories:
            category = categories[preference.category_id]
            return Suggestion(
                transaction_id=UUID(int=0),
                category_id=category.id,
                category_name=category.name,
                confidence="high",
                explanation=f"User-approved preference for merchant '{merchant_key}'.",
                source="preference",
            )
    tokens = set()
    for part in (normalize_merchant(merchant_name), normalize_merchant(description)):
        tokens.update(part.split())
    for keywords, name in RULES:
        if tokens.intersection(keywords) and name in categories_by_name:
            category = categories_by_name[name]
            return Suggestion(
                transaction_id=UUID(int=0),
                category_id=category.id,
                category_name=category.name,
                confidence="medium",
                explanation=f"Matched keyword rule for '{name}'.",
                source="rule",
            )
    return None


def preload_suggestion_context(
    db: Session, user_id: UUID, *, merchant_keys: set[str], category_type: str | None = None
) -> tuple[dict[UUID, Category], dict[str, AIMerchantPreference]]:
    categories = _user_categories(db, user_id)
    if category_type:
        categories = {cid: c for cid, c in categories.items() if c.category_type == category_type}
    preferences: dict[str, AIMerchantPreference] = {}
    keys = {k for k in merchant_keys if k}
    if keys:
        rows = db.scalars(
            select(AIMerchantPreference).where(
                AIMerchantPreference.user_id == user_id,
                AIMerchantPreference.merchant_key.in_(keys),
            )
        ).all()
        preferences = {row.merchant_key: row for row in rows}
    return categories, preferences


def suggest_for_text(
    db: Session,
    user_id: UUID,
    *,
    merchant_name: str | None,
    description: str | None,
    category_type: str | None = None,
) -> Suggestion | None:
    """Preview suggestion for unsaved transaction text (no DB mutation)."""
    merchant_key = normalize_merchant(merchant_name) or normalize_merchant(description)
    categories, preferences = preload_suggestion_context(
        db,
        user_id,
        merchant_keys={merchant_key} if merchant_key else set(),
        category_type=category_type,
    )
    return _suggest_from_preloaded(
        categories=categories,
        preferences=preferences,
        merchant_name=merchant_name,
        description=description,
    )


def suggest_for_text_preloaded(
    *,
    categories: dict[UUID, Category],
    preferences: dict[str, AIMerchantPreference],
    merchant_name: str | None,
    description: str | None,
) -> Suggestion | None:
    return _suggest_from_preloaded(
        categories=categories,
        preferences=preferences,
        merchant_name=merchant_name,
        description=description,
    )


def categorize_transactions(
    db: Session, user_id: UUID, transaction_ids: list[UUID]
) -> list[Suggestion | None]:
    """Return one suggestion (or None) per id, deduplicated and order preserved."""
    suggestions: list[Suggestion | None] = []
    for transaction_id in dict.fromkeys(transaction_ids):
        transaction = db.get(Transaction, transaction_id)
        if transaction is None or transaction.user_id != user_id:
            suggestions.append(None)
            continue
        suggestions.append(suggest(db, user_id, transaction))
    return suggestions


def accept_suggestion(db: Session, user_id: UUID, transaction_id: UUID) -> Suggestion:
    """Apply the suggestion for a transaction by setting its category."""
    transaction = db.get(Transaction, transaction_id)
    if transaction is None or transaction.user_id != user_id:
        raise LookupError("Transaction not found")
    suggestion = suggest(db, user_id, transaction)
    if suggestion is None or suggestion.category_id is None:
        raise LookupError("No categorization suggestion available")
    available = _user_categories(db, user_id)
    if suggestion.category_id not in available:
        raise LookupError("Suggested category is not available")
    transaction.category_id = suggestion.category_id
    db.commit()
    db.refresh(transaction)
    return suggestion


def get_preference(db: Session, user_id: UUID, merchant_key: str) -> AIMerchantPreference | None:
    return _preference(db, user_id, merchant_key)


def list_preferences(db: Session, user_id: UUID) -> list[AIMerchantPreference]:
    return list(
        db.scalars(
            select(AIMerchantPreference).where(AIMerchantPreference.user_id == user_id)
        ).all()
    )


def set_preference(
    db: Session, user_id: UUID, merchant: str, category_id: UUID
) -> AIMerchantPreference:
    merchant_key = normalize_merchant(merchant)
    if not merchant_key:
        raise ValueError("merchant must contain letters or numbers")
    available = _user_categories(db, user_id)
    if db.get(Category, category_id) is None or category_id not in available:
        raise ValueError("Category not available for this user")
    preference = _preference(db, user_id, merchant_key)
    if preference is None:
        preference = AIMerchantPreference(
            user_id=user_id, merchant_key=merchant_key, category_id=category_id
        )
        db.add(preference)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            preference = _preference(db, user_id, merchant_key)
            if preference is None:
                raise
            preference.category_id = category_id
            db.commit()
    else:
        preference.category_id = category_id
        db.commit()
    db.refresh(preference)
    return preference


def delete_preference(db: Session, user_id: UUID, merchant_key: str) -> None:
    preference = _preference(db, user_id, merchant_key)
    if preference is not None:
        db.delete(preference)
        db.commit()
