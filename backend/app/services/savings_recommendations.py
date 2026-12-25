"""Personalized, explainable savings recommendations.

Analyzes spending patterns, recurring expenses, category spending,
budget utilization, savings goals, and income/expense trends to generate
actionable recommendations with supporting financial data and calculation
methodology. Uses deterministic financial calculations. Does not guarantee
savings or automatically modify financial records.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, Category, SavingsGoal, Transaction

# --- Helper functions ---


def _monthly_spending_by_category(
    db: Session, user_id: UUID, *, currency: str = "INR", months: int = 6
) -> dict[str, Decimal]:
    first = date.today().replace(day=1) - timedelta(days=months * 31)
    first = date(first.year, first.month, 1)
    last = date.today().replace(day=1) - timedelta(days=1)
    last = date(last.year, last.month, 1)

    rows = db.execute(
        select(Category.name, func.coalesce(func.sum(Transaction.amount), ZERO).label("total"))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.category_id.is_not(None),
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= first,
            Transaction.transaction_date <= last,
        )
        .group_by(Category.name)
        .all(),
    )
    result: dict[str, Decimal] = {}
    for name, total in rows:
        result[name] = total if total else ZERO
    return result


def _monthly_income(
    db: Session, user_id: UUID, *, currency: str = "INR", months: int = 6
) -> Decimal:
    first = date.today().replace(day=1) - timedelta(days=months * 31)
    first = date(first.year, first.month, 1)
    last = date.today().replace(day=1) - timedelta(days=1)
    last = date(last.year, last.month, 1)

    total = db.execute(
        select(func.coalesce(func.sum(Transaction.amount), ZERO))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type == "INCOME",
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= first,
            Transaction.transaction_date <= last,
        )
        .scalar(),
    )
    return total if total else ZERO


def _recurring_expenses(
    db: Session, user_id: UUID, *, currency: str = "INR", months: int = 6
) -> list[dict[str, Any]]:
    first = date.today() - timedelta(days=months * 31)
    first = date(first.year, first.month, 1)

    rows = db.execute(
        select(
            Transaction.merchant_name,
            func.count(Transaction.id).label("count"),
            func.max(Transaction.transaction_date).label("last_date"),
            func.min(Transaction.transaction_date).label("first_date"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == currency,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= first,
        )
        .group_by(Transaction.merchant_name)
        .having(func.count(Transaction.id) >= 2)
        .order_by(func.count(Transaction.id).desc())
        .all(),
    )

    result = []
    for row in rows:
        merchant, count, last, first_, total = row[0], row[1], row[2], row[3], row[4]
        if not first_ or not last:
            continue
        span = (last - first_).days
        if span < 14:
            continue
        estimated_period = span / max(count - 1, 1)
        result.append(
            {
                "merchant": merchant or "—",
                "transaction_count": count,
                "span_days": span,
                "estimated_period_months": round(estimated_period, 1),
                "total_amount": float(total) if total else 0.0,
            }
        )
    return result


# --- Recommendation generators ---


def recommend_subscription_savings(
    db: Session, user_id: UUID, *, currency: str = "INR"
) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []

    recurring = _recurring_expenses(db, user_id, currency=currency)

    for item in recurring:
        period = item["estimated_period_months"]
        if period <= 0 or period > 12:
            continue
        annual_spend = (
            (Decimal("12") / period) * item["total_amount"] / max(item["transaction_count"], 1)
        )
        potential_savings = (annual_spend * Decimal("0.25")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if potential_savings > ZERO:
            recs.append(
                {
                    "id": f"save_subscription_{item['merchant']}",
                    "title": f"Cancel subscription: {item['merchant']}",
                    "explanation": f"You have {item['transaction_count']} transactions with {item['merchant']} over {item['span_days']} days (approx. {item['estimated_period_months']} month(s) between). Canceling this subscription could save approximately {annual_spend.quantize(Decimal('0.01'))}/year, with potential savings of {potential_savings}.",
                    "supporting_data": {
                        "transaction_count": item["transaction_count"],
                        "span_days": item["span_days"],
                        "estimated_period_months": item["estimated_period_months"],
                        "annual_projected_spend": float(annual_spend.quantize(Decimal("0.01"))),
                    },
                    "estimated_potential_savings": float(potential_savings),
                    "calculation_methodology": "Based on recurring transaction pattern analysis. Assumes 25% potential savings from cancellation, conservative estimate for one-time subscription review.",
                    "assumptions": "Transaction patterns continue at current rate. One-time cancellation may not prevent re-enrollment. Savings are potential, not guaranteed.",
                    "priority": "high" if item["transaction_count"] >= 6 else "medium",
                    "related_category": None,
                    "related_transaction_ids": [],
                    "is_consent_gated": False,
                }
            )

    return recs


def recommend_budget_adjustment(
    db: Session, user_id: UUID, *, currency: str = "INR"
) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    from app.models import Budget

    budgets = (
        db.execute(select(Budget).where(Budget.user_id == user_id, Budget.is_active.is_(True)))
        .scalars()
        .all()
    )
    spending_by_cat: dict[str, Decimal] = _monthly_spending_by_category(
        db, user_id, currency=currency, months=6
    )

    for budget in budgets:
        cat_name = budget.category.name if budget.category else "—"
        spent = spending_by_cat.get(cat_name, ZERO)
        allocated = budget.amount or ZERO

        if allocated > ZERO:
            pct = (spent / allocated) * 100
            if 80 <= pct <= 100:
                overage = spent - allocated
                potential_savings = (overage * Decimal("0.10")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                recs.append(
                    {
                        "id": f"budget_adjust_{budget.id}",
                        "title": f"Adjust {cat_name} budget",
                        "explanation": f"You've spent {spent} of your {cat_name} budget of {allocated} ({pct:.1f}%). Consider {'increasing your budget' if pct > 95 else 'reviewing your spending'}.",
                        "supporting_data": {
                            "current_spending": float(spent),
                            "allocated_budget": float(allocated),
                            "percentage_used": float(pct),
                        },
                        "estimated_potential_savings": float(potential_savings)
                        if pct > 95
                        else 0.0,
                        "calculation_methodology": "Based on budget vs. actual spending analysis. If spending exceeds budget, review and adjust allocation. If at 80-100%, consider reallocating from other categories.",
                        "assumptions": "Current 6-month spending trend continues. One-time overages may not reflect sustained pattern. Budget adjustments should be reviewed periodically.",
                        "priority": "high" if pct > 95 else "medium",
                        "related_category": cat_name,
                        "related_transaction_ids": [],
                        "is_consent_gated": False,
                    }
                )
            elif pct < 30:
                underspend = allocated - spent
                recs.append(
                    {
                        "id": f"budget_adjust_{budget.id}_underspend",
                        "title": f"Review {cat_name} budget",
                        "explanation": f"You've only spent {spent} of your {cat_name} budget of {allocated} ({pct:.1f}%). Consider whether the budget is appropriate or if funds could be reallocated.",
                        "supporting_data": {
                            "current_spending": float(spent),
                            "allocated_budget": float(allocated),
                            "percentage_used": float(pct),
                        },
                        "estimated_potential_savings": 0.0,
                        "calculation_methodology": "Based on budget vs. actual spending analysis. Low utilization may indicate over-budgeting. Reallocation could improve overall financial planning.",
                        "assumptions": "Spending patterns may change. Low utilization could also indicate avoided spending. Review before reallocating.",
                        "priority": "low",
                        "related_category": cat_name,
                        "related_transaction_ids": [],
                        "is_consent_gated": False,
                    }
                )

    return recs


def recommend_savings_goal_related(
    db: Session, user_id: UUID, *, currency: str = "INR"
) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []

    goals = (
        db.execute(
            select(SavingsGoal).where(
                SavingsGoal.user_id == user_id, SavingsGoal.is_active.is_(True)
            )
        )
        .scalars()
        .all()
    )

    for goal in goals:
        current_saved = (
            db.execute(
                select(func.coalesce(func.sum(GoalContribution.amount), ZERO)).where(
                    GoalContribution.user_id == user_id, GoalContribution.goal_id == goal.id
                )
            ).scalar()
            or ZERO
        )

        target = goal.target_amount
        progress = (current_saved / target * 100) if target > 0 else ZERO
        months_remaining = max(
            (goal.target_date.year - date.today().year) * 12
            + goal.target_date.month
            - date.today().month,
            1,
        )

        if progress > 0 and progress < 50:
            needed = (target - current_saved) / max(months_remaining, 1)
            monthly_contrib = (
                db.execute(
                    select(func.coalesce(func.sum(GoalContribution.amount), ZERO)).where(
                        GoalContribution.user_id == user_id, GoalContribution.goal_id == goal.id
                    )
                ).scalar()
                or ZERO
            )

            recs.append(
                {
                    "id": f"savings_goal_{goal.id}",
                    "title": f"Increase savings for: {goal.name}",
                    "explanation": f"You've saved {current_saved} of {target} ({progress:.1f}%) toward '{goal.name}'. To reach your goal by {goal.target_date.strftime('%b %Y')}, you need to contribute {needed.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}/month. Current rate: {monthly_contrib.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}/month.",
                    "supporting_data": {
                        "current_saved": float(current_saved),
                        "target": float(target),
                        "progress_percent": float(progress),
                        "months_remaining": months_remaining,
                        "current_monthly_contrib": float(monthly_contrib)
                        if monthly_contrib
                        else 0.0,
                        "needed_monthly_contrib": float(needed),
                    },
                    "estimated_potential_savings": (
                        (target - current_saved - monthly_contrib * months_remaining).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )
                        if target > current_saved + monthly_contrib * months_remaining
                        else 0.0
                    ),
                    "calculation_methodology": "Based on goal progress analysis. Projects required monthly contribution to reach target by deadline given current savings rate.",
                    "assumptions": "Goal target and deadline remain unchanged. Contribution patterns continue at current rate. No unexpected expenses interrupt savings.",
                    "priority": "high" if progress < 30 else "medium",
                    "related_category": None,
                    "related_transaction_ids": [],
                    "is_consent_gated": False,
                }
            )

    return recs


def recommend_discretionary_cutting(
    db: Session, user_id: UUID, *, currency: str = "INR"
) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []

    spending_by_cat: dict[str, Decimal] = _monthly_spending_by_category(
        db, user_id, currency=currency, months=6
    )

    essential_keywords = {
        "grocery",
        "house",
        "rent",
        "utilities",
        "power",
        "water",
        "internet",
        "transport",
        "bus",
        "uber",
        "ola",
        "fuel",
        "train",
        "metro",
        "entertainment",
        "gym",
        "movie",
        "cinema",
    }

    discretionary_cats: list[tuple[str, Decimal]] = []
    for cat_name, spent in spending_by_cat.items():
        lowered = cat_name.lower()
        if not any(kw in lowered for kw in essential_keywords):
            discretionary_cats.append((cat_name, spent))

    discretionary_cats.sort(key=lambda x: x[1], reverse=True)

    for cat_name, spent in discretionary_cats[:5]:
        cut_amount = (spent * Decimal("0.10")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if cut_amount > ZERO:
            recs.append(
                {
                    "id": f"discretionary_{cat_name}",
                    "title": f"Reduce {cat_name} spending",
                    "explanation": f"You spent {spent} on {cat_name} over the last 6 months. Consider reducing by 10% (approx. {cut_amount}) per period, which could free up funds for savings or other priorities.",
                    "supporting_data": {
                        "current_spending_6m": float(spent),
                        "proposed_cut_percent": 10,
                        "proposed_cut_amount": float(cut_amount),
                    },
                    "estimated_potential_savings": float(cut_amount),
                    "calculation_methodology": "Based on discretionive spending analysis. Identifies categories where reduced spending is plausible and estimates potential savings.",
                    "assumptions": "Current spending patterns continue. 10% cut is achievable without significant lifestyle impact. Savings can be redirected to goals or other priorities.",
                    "priority": "medium" if spent > Decimal("50") else "low",
                    "related_category": cat_name,
                    "related_transaction_ids": [],
                    "is_consent_gated": False,
                }
            )

    return recs


def generate_all_recommendations(
    db: Session, user_id: UUID, *, currency: str = "INR"
) -> list[dict[str, Any]]:
    all_recs: list[dict[str, Any]] = []

    subs = recommend_subscription_savings(db, user_id, currency=currency)
    all_recs.extend(subs)

    budget = recommend_budget_adjustment(db, user_id, currency=currency)
    all_recs.extend(budget)

    goal = recommend_savings_goal_related(db, user_id, currency=currency)
    all_recs.extend(goal)

    disc = recommend_discretionary_cutting(db, user_id, currency=currency)
    all_recs.extend(disc)

    # Sort by priority (high > medium > low) then by estimated savings (highest first)
    priority_order = {"high": 0, "medium": 1, "low": 2}
    all_recs.sort(
        key=lambda r: (
            priority_order.get(r.get("priority", "low"), 99),
            -(r.get("estimated_potential_savings") or 0),
        )
    )

    return all_recs


generate_recommendations = generate_all_recommendations
