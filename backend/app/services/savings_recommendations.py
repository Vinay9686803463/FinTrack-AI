"""Deterministic, explainable savings recommendations.

Recommendations are derived solely from the owner's ledger, active budgets,
subscriptions, goals and recurring schedules. They are advisory suggestions,
never automatic financial mutations. Identifiers are stable so review decisions
persist through the existing notification review store.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Category,
    GoalContribution,
    Notification,
    SavingsGoal,
    Subscription,
    Transaction,
)
from app.services import forecasting_service as forecast
from app.services import insight_reviews as reviews
from app.services import schedules
from app.services.financial_calculations import saved_amount

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PREFIX = "rec"
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
ESSENTIAL_KEYWORDS = (
    "rent",
    "mortgage",
    "grocery",
    "groceries",
    "utilit",
    "electric",
    "water",
    "gas",
    "health",
    "medical",
    "pharmacy",
    "insurance",
    "education",
    "school",
    "transport",
    "fuel",
    "debt",
    "loan",
    "tax",
)


@dataclass(frozen=True)
class Recommendation:
    id: str
    type: str
    priority: str
    title: str
    explanation: str
    estimated_potential_savings: Decimal | None
    calculation_methodology: str
    assumptions: tuple[str, ...]
    related_category: str | None
    entity_type: str
    entity_id: UUID | None
    action_url: str | None
    currency: str
    dedupe_key: str

    def as_dict(self, row: Notification | None = None) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "priority": self.priority,
            "title": self.title,
            "explanation": self.explanation,
            "estimated_potential_savings": (
                f"{self.estimated_potential_savings:.2f}"
                if self.estimated_potential_savings is not None
                else None
            ),
            "calculation_methodology": self.calculation_methodology,
            "assumptions": list(self.assumptions),
            "related_category": self.related_category,
            "entity_type": self.entity_type,
            "entity_id": str(self.entity_id) if self.entity_id else None,
            "action_url": self.action_url,
            "currency": self.currency,
            **reviews.review_state(row),
        }


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _recommendation(
    *,
    ident: str,
    kind: str,
    priority: str,
    title: str,
    explanation: str,
    savings: Decimal | None,
    methodology: str,
    assumptions: tuple[str, ...],
    category: str | None,
    entity_type: str,
    entity_id: UUID | None,
    action_url: str | None,
    currency: str,
) -> Recommendation:
    return Recommendation(
        id=ident,
        type=kind,
        priority=priority,
        title=title,
        explanation=explanation,
        estimated_potential_savings=_money(savings) if savings is not None else None,
        calculation_methodology=methodology,
        assumptions=assumptions,
        related_category=category,
        entity_type=entity_type,
        entity_id=entity_id,
        action_url=action_url,
        currency=currency,
        dedupe_key=reviews.dedupe_key(PREFIX, ident),
    )


def _monthly_expenses(db: Session, user_id: UUID, currency: str, today: date) -> list[dict]:
    """Return non-void, active-account expenses from the last 6 complete months."""
    end = today.replace(day=1) - timedelta(days=1)
    start = forecast._add_months(end.replace(day=1), -5)
    stmt = (
        select(
            Transaction.amount,
            Transaction.transaction_date,
            Transaction.category_id,
            Category.name,
        )
        .join(Account, Transaction.account_id == Account.id)
        .join(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            (Category.user_id == user_id) | (Category.user_id.is_(None)),
            Account.is_active.is_(True),
            Account.currency == currency,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= end,
        )
    )
    return [
        {"amount": row[0], "date": row[1], "category_id": row[2], "category": row[3]}
        for row in db.execute(stmt).all()
    ]


def recommend_subscription_savings(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Recommendation]:
    """Estimate monthly savings from active subscriptions that can be reviewed."""
    day = today or schedules.today(db, user_id)
    subs = db.scalars(
        select(Subscription).where(
            Subscription.user_id == user_id,
            Subscription.currency == currency,
            schedules.subscription_status(day) == "ACTIVE",
        )
    ).all()

    def monthly_cost(sub: Subscription) -> Decimal:
        return _money(schedules.annual_subscription_cost(sub.amount, sub.billing_cycle) / 12)

    return [
        _recommendation(
            ident=f"subscription:{sub.id}",
            kind="SUBSCRIPTION_REVIEW",
            priority="high" if monthly >= Decimal("500.00") else "medium",
            title=f"Review subscription: {sub.name}",
            explanation=(
                f"{sub.name} costs about {_money(monthly)} per month at its current "
                f"{sub.billing_cycle.lower()} billing cycle. Confirm it is still used or "
                "consider cancelling."
            ),
            savings=monthly,
            methodology="annualized subscription cost ÷ 12",
            assumptions=(
                "Subscription remains active at the current billing rate.",
                "Cancellation is optional and requires the owner's explicit action.",
            ),
            category=None,
            entity_type="SUBSCRIPTION",
            entity_id=sub.id,
            action_url=f"/subscriptions?id={sub.id}",
            currency=currency,
        )
        for sub in subs
        if (monthly := monthly_cost(sub)) > ZERO
    ]


def recommend_budget_adjustment(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Recommendation]:
    """Recommend realistic budget adjustments where projected spend exceeds the cap."""
    day = today or schedules.today(db, user_id)
    projections = forecast.forecast_budget_utilization(db, user_id, currency=currency)
    out: list[Recommendation] = []
    for item in projections:
        if item.get("projected_exhausted") is not True or not item.get("active", True):
            continue
        projected = Decimal(str(item.get("projected_period_end") or item["projected_month_end"]))
        limit = Decimal(str(item["limit"]))
        if projected <= limit:
            continue
        budget_id = UUID(str(item["budget_id"]))
        out.append(
            _recommendation(
                ident=f"budget:{budget_id}:{item.get('start_date', day.replace(day=1))}",
                kind="BUDGET_ADJUSTMENT",
                priority="high",
                title=f"Adjust budget: {item['name']}",
                explanation=(
                    f"{item['name']} is projected to reach {_money(projected)} against a "
                    f"{_money(limit)} cap this period. Reduce discretionary spend or "
                    "revise the budget to match actual patterns."
                ),
                savings=projected - limit,
                methodology="projected period spend minus the budget including rollover",
                assumptions=(
                    "Remaining days follow the spending pace so far this period.",
                    "The owner reviews and decides whether to cut spend or raise the cap.",
                ),
                category=str(item.get("category_name") or "") or None,
                entity_type="BUDGET",
                entity_id=budget_id,
                action_url=f"/budgets?id={budget_id}",
                currency=currency,
            )
        )
    return out


def recommend_savings_goal_related(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Recommendation]:
    """Suggest contribution pacing for active goals lacking recent deposits."""
    day = today or schedules.today(db, user_id)
    goals = db.scalars(
        select(SavingsGoal).where(
            SavingsGoal.user_id == user_id,
            SavingsGoal.currency == currency,
            SavingsGoal.is_archived.is_(False),
            SavingsGoal.status == "ACTIVE",
        )
    ).all()
    out: list[Recommendation] = []
    for goal in goals:
        recent = db.scalar(
            select(GoalContribution.id)
            .where(
                GoalContribution.user_id == user_id,
                GoalContribution.goal_id == goal.id,
                GoalContribution.contribution_type == "DEPOSIT",
                GoalContribution.contribution_date >= day - timedelta(days=90),
            )
            .limit(1)
        )
        if recent:
            continue
        remaining = goal.target_amount - saved_amount(db, user_id, goal.id)
        if remaining <= ZERO:
            continue
        months = 6
        pace = _money(remaining / Decimal(months))
        out.append(
            _recommendation(
                ident=f"goal:{goal.id}",
                kind="SAVINGS_GOAL_CONTRIBUTION",
                priority="medium",
                title=f"Fund goal: {goal.title}",
                explanation=(
                    f"No deposits were recorded for {goal.title} in the last 90 days. "
                    f"Contributing about {pace} per month over {months} months would "
                    f"cover the remaining {_money(remaining)}."
                ),
                savings=None,
                methodology="remaining target ÷ 6 months (no recent deposits)",
                assumptions=(
                    "The remaining target accounts for all deposits and withdrawals.",
                    "This is a pacing suggestion, not an automatic transfer.",
                ),
                category=None,
                entity_type="GOAL",
                entity_id=goal.id,
                action_url=f"/goals?id={goal.id}",
                currency=currency,
            )
        )
    return out


def recommend_discretionary_cutting(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Recommendation]:
    """Suggest a 10% reduction on the largest non-essential recent category."""
    day = today or schedules.today(db, user_id)
    rows = _monthly_expenses(db, user_id, currency, day)
    if not rows:
        return []
    by_category: dict[UUID, dict] = {}
    for row in rows:
        entry = by_category.setdefault(
            row["category_id"], {"name": row["category"], "total": ZERO, "months": set()}
        )
        entry["total"] += row["amount"]
        entry["months"].add(row["date"].replace(day=1))
    candidates = [
        (cat_id, entry)
        for cat_id, entry in by_category.items()
        if len(entry["months"]) >= 2
        and not any(word in entry["name"].lower() for word in ESSENTIAL_KEYWORDS)
    ]
    if not candidates:
        return []
    cat_id, entry = max(candidates, key=lambda pair: (pair[1]["total"], str(pair[0])))
    average = _money(entry["total"] / Decimal(len(entry["months"])))
    saving = _money(average * Decimal("0.10"))
    if saving < Decimal("100.00"):
        return []
    return [
        _recommendation(
            ident=reviews.aggregate_id(f"discretionary:{cat_id}:{day.replace(day=1)}", currency),
            kind="DISCRETIONARY_CUT",
            priority="low",
            title=f"Trim {entry['name']} spending",
            explanation=(
                f"{entry['name']} averaged {average} per month across "
                f"{len(entry['months'])} months. A 10% reduction would save about "
                f"{saving} per month."
            ),
            savings=saving,
            methodology="10% of trailing complete-month average for the category",
            assumptions=(
                "The category is treated as discretionary by name heuristics.",
                "Only complete calendar months with activity are averaged.",
            ),
            category=entry["name"],
            entity_type="CATEGORY",
            entity_id=cat_id,
            action_url=f"/transactions?category_id={cat_id}&currency={currency}",
            currency=currency,
        )
    ]


def generate_all_recommendations(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Recommendation]:
    """Return all deterministic recommendations, highest priority first."""
    day = today or schedules.today(db, user_id)
    items = (
        recommend_subscription_savings(db, user_id, currency, today=day)
        + recommend_budget_adjustment(db, user_id, currency, today=day)
        + recommend_savings_goal_related(db, user_id, currency, today=day)
        + recommend_discretionary_cutting(db, user_id, currency, today=day)
    )
    unique = {item.id: item for item in items}
    return sorted(unique.values(), key=lambda r: (PRIORITY_ORDER.get(r.priority, 99), r.id))


def list_recommendations(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    min_priority: str | None = None,
    today: date | None = None,
) -> dict:
    """Return recommendations merged with persisted review state."""
    items = generate_all_recommendations(db, user_id, currency, today=today)
    if min_priority and min_priority in PRIORITY_ORDER:
        items = [
            item for item in items if PRIORITY_ORDER[item.priority] <= PRIORITY_ORDER[min_priority]
        ]
    states = reviews.review_map(db, user_id, {item.dedupe_key for item in items})
    return {
        "items": [item.as_dict(states.get(item.dedupe_key)) for item in items],
        "total_count": len(items),
        "currency": currency,
    }


def _persist(db: Session, user_id: UUID, item: Recommendation) -> int:
    return reviews.persist(
        db,
        user_id,
        key=item.dedupe_key,
        notification_type="SYSTEM",
        title=item.title,
        message=item.explanation,
        entity_type=item.entity_type,
        entity_id=item.entity_id,
        action_url=item.action_url,
    )


def review_key(db: Session, user_id: UUID, ident: str, currency: str) -> str:
    """Persist only the reviewed recommendation, without generating inbox deliveries."""
    key = reviews.dedupe_key(PREFIX, ident)
    if reviews.resolve(db, user_id, key, lock=False) is None:
        for item in generate_all_recommendations(db, user_id, currency):
            if item.id == ident:
                _persist(db, user_id, item)
                break
    return key


def persist_recommendations(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> dict:
    """Persist new recommendations as reviewable rows without overwriting decisions."""
    items = generate_all_recommendations(db, user_id, currency, today=today)
    new_keys = []
    for item in items:
        if _persist(db, user_id, item):
            new_keys.append(item.dedupe_key)
    reviews.deliver(db, user_id, new_keys)
    created = len(new_keys)
    db.commit()
    return {"created": created, "total": len(items), "currency": currency}
