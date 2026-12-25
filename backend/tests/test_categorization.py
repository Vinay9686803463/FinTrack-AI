from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Category, Transaction, UserSettings
from app.services import categorization_service as svc
from app.services.ai_service import AIService, AIUnavailable

CATEGORY_NAMES = ("Groceries", "Shopping", "Housing", "Transport", "Notes")


def _categories(db: Session, user_id) -> dict[str, Category]:
    db.add_all(
        [Category(user_id=user_id, name=name, category_type="EXPENSE") for name in CATEGORY_NAMES]
    )
    db.flush()
    rows = db.scalars(select(Category).where(Category.user_id == user_id)).all()
    return {category.name: category for category in rows}


def _transaction(
    db: Session,
    user_id,
    account_id,
    category_id,
    **kwargs,
) -> Transaction:
    values = dict(
        user_id=user_id,
        account_id=account_id,
        category_id=category_id,
        transaction_type="EXPENSE",
        title="Test",
        amount=Decimal("10.00"),
        transaction_date=date(2026, 1, 1),
    )
    values.update(kwargs)
    transaction = Transaction(**values)
    db.add(transaction)
    db.flush()
    return transaction


def test_normalize_merchant():
    assert svc.normalize_merchant("  Swami & Kirana!! ") == "swami kirana"
    assert svc.normalize_merchant("UBER - Ola") == "uber ola"
    assert svc.normalize_merchant(None) == ""
    assert svc.normalize_merchant("---") == ""


def test_keyword_rule_suggestion(db, ledger):
    categories = _categories(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Swami & Kirana!!!",
        description="Kirana weekly run",
    )
    suggestion = svc.suggest(db, ledger.user, transaction)
    assert suggestion is not None
    assert suggestion.source == "rule"
    assert suggestion.category_id == categories["Groceries"].id
    assert suggestion.category_name == "Groceries"
    assert suggestion.confidence == "medium"
    assert suggestion.explanation is not None
    # Suggestions never modify the transaction.
    assert transaction.category_id == categories["Notes"].id


def test_preference_overrides_rule(db, ledger):
    categories = _categories(db, ledger.user)
    svc.set_preference(db, ledger.user, "Swami & Kirana", categories["Shopping"].id)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="swami kirana",
    )
    suggestion = svc.suggest(db, ledger.user, transaction)
    assert suggestion is not None
    assert suggestion.source == "preference"
    assert suggestion.category_id == categories["Shopping"].id
    assert suggestion.confidence == "high"


def test_history_precedence_over_rule(db, ledger):
    categories = _categories(db, ledger.user)
    _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Shopping"].id,
        merchant_name="Swami & Kirana",
    )
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Swami & Kirana",
    )
    suggestion = svc.suggest(db, ledger.user, transaction)
    assert suggestion is not None
    assert suggestion.source == "history"
    assert suggestion.category_id == categories["Shopping"].id
    assert "previous categorizations" in (suggestion.explanation or "")


def test_unknown_merchant_has_no_suggestion(db, ledger):
    categories = _categories(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Widget",
        description="Zqx thing",
    )
    assert svc.suggest(db, ledger.user, transaction) is None


def test_preferences_are_owner_scoped(db, ledger):
    categories = _categories(db, ledger.user)
    svc.set_preference(db, ledger.user, "Swami & Kirana", categories["Shopping"].id)
    other_id = ledger.admin
    other_categories = _categories(db, other_id)
    transaction = _transaction(
        db,
        other_id,
        ledger.foreign,
        other_categories["Notes"].id,
        merchant_name="swami kirana",
    )
    suggestion = svc.suggest(db, other_id, transaction)
    assert suggestion is not None
    assert suggestion.source == "rule"
    assert suggestion.category_id == other_categories["Groceries"].id


def test_set_preference_rejects_foreign_category(db, ledger):
    _categories(db, ledger.user)
    with pytest.raises(ValueError):
        svc.set_preference(db, ledger.user, "Swami & Kirana", ledger.private)


def test_accept_suggestion_applies_category(db, ledger):
    categories = _categories(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Uber ride",
    )
    suggestion = svc.suggest(db, ledger.user, transaction)
    assert suggestion is not None
    assert suggestion.category_id == categories["Transport"].id
    applied = svc.accept_suggestion(db, ledger.user, transaction.id)
    assert applied.category_id == categories["Transport"].id
    db.refresh(transaction)
    assert transaction.category_id == categories["Transport"].id


def test_accept_without_suggestion_raises(db, ledger):
    categories = _categories(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Widget",
        description="Zqx thing",
    )
    with pytest.raises(LookupError):
        svc.accept_suggestion(db, ledger.user, transaction.id)


def test_preference_crud(db, ledger):
    categories = _categories(db, ledger.user)
    preference = svc.set_preference(db, ledger.user, "Swami & Kirana", categories["Shopping"].id)
    assert preference.merchant_key == "swami kirana"
    assert len(svc.list_preferences(db, ledger.user)) == 1
    updated = svc.set_preference(db, ledger.user, "swami   &   KIRANA", categories["Groceries"].id)
    assert updated.category_id == categories["Groceries"].id
    assert len(svc.list_preferences(db, ledger.user)) == 1
    svc.delete_preference(db, ledger.user, "swami kirana")
    assert svc.list_preferences(db, ledger.user) == []


def test_categorize_transactions_dedupes_and_skips_unknown(db, ledger):
    categories = _categories(db, ledger.user)
    first = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Uber ride",
    )
    second = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Widget",
    )
    results = svc.categorize_transactions(db, ledger.user, [second.id, first.id, first.id])
    assert len(results) == 2
    assert results[0] is None
    assert results[1] is not None
    assert results[1].category_name == "Transport"
    assert results[1].source == "rule"


class _DummyProvider:
    name = "mock"
    model = "mock-model"

    def __init__(self, text):
        self.text = text

    def generate(self, *, prompt, system, schema):
        from app.schemas.ai import AIResult, AIUsage

        return AIResult(
            text=self.text,
            model=self.model,
            provider=self.name,
            latency_ms=1,
            usage=AIUsage(prompt_tokens=1, response_tokens=1, total_tokens=2),
        )


class _FailProvider:
    name = "mock"
    model = "mock-model"

    def generate(self, *, prompt, system, schema):
        raise AIUnavailable("AI assistant is temporarily unavailable.")


def _grant_ai_consent(db, user_id):
    settings = db.get(UserSettings, user_id)
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
    settings.ai_enabled = True
    settings.ai_data_consent_at = datetime.now(UTC)
    db.commit()


def _ai_service(text="{}", fail=False):
    settings = Settings(_env_file=None, gemini_api_key="test-key")
    provider = _FailProvider() if fail else _DummyProvider(text)
    return AIService(settings, provider=provider)


def test_ai_fallback_returns_valid_category(db, ledger):
    categories = _categories(db, ledger.user)
    _grant_ai_consent(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Mart",
        description="mystery item",
    )
    ai = _ai_service(
        '{"category_name":"Groceries","confidence":"high","explanation":"Looks like groceries."}'
    )
    suggestion = svc.suggest_with_fallback(db, ledger.user, transaction, ai=ai)
    assert suggestion is not None
    assert suggestion.source == "ai"
    assert suggestion.category_id == categories["Groceries"].id


def test_ai_fallback_rejects_unknown_category_name(db, ledger):
    categories = _categories(db, ledger.user)
    _grant_ai_consent(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Mart",
        description="mystery item",
    )
    ai = _ai_service('{"category_name":"Nope","confidence":"high","explanation":"bad"}')
    # invalid category => service treats as unavailable and returns None
    assert svc.suggest_with_fallback(db, ledger.user, transaction, ai=ai) is None


def test_ai_fallback_provider_failure_returns_none(db, ledger):
    categories = _categories(db, ledger.user)
    _grant_ai_consent(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Mart",
        description="mystery item",
    )
    ai = _ai_service(fail=True)
    assert svc.suggest_with_fallback(db, ledger.user, transaction, ai=ai) is None


def test_ai_fallback_requires_consent(db, ledger):
    categories = _categories(db, ledger.user)
    transaction = _transaction(
        db,
        ledger.user,
        ledger.bank,
        categories["Notes"].id,
        merchant_name="Zqx Mart",
        description="mystery item",
    )
    ai = _ai_service(
        '{"category_name":"Groceries","confidence":"high","explanation":"Looks like groceries."}'
    )
    # no consent => AIUnavailable inside generate_text => fallback returns None
    assert svc.suggest_with_fallback(db, ledger.user, transaction, ai=ai) is None
