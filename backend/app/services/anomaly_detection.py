"""Explainable financial anomaly detection.

Detects unusual spending patterns using deterministic statistical rules
and historical baselines. Never labels an unusual transaction as confirmed
fraud. Provides explanations and allows user acknowledgment/dismissal.

Anomaly types:
- LARGE_EXPENSE: Transaction amount significantly above user's historical average
- SPENDING_INCREASE: Sudden increase in spending rate vs. historical trend
- UNUSUAL_MERCHANT: Merchant not seen before or rarely seen for user
- POTENTIAL_DUPLICATE: Same merchant/amount as recent transaction
- UNUSUAL_FREQUENCY: Unusually many transactions in a short period
- CATEGORY_SPENDING_SPIKE: Category spending significantly above historical average
- RECURRING_CHARGE_CHANGE: Recurring transaction amount or frequency change
- BUDGET_DEVIATION: spending exceeds budget threshold
"""

from __future__ import annotations
from dataclasses import dataclass

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, Transaction, Transfer, UserSettings
from app.services.financial_calculations import (
    ZERO,
    budget_utilization,
    remaining_budget,
    savings_percentage,
)


# ---------------------------------------------------------------------------
# Anomaly result model
# ---------------------------------------------------------------------------

@dataclass
class Anomaly:
    id: str  # Unique anomaly identifier (computed)
    type: str  # One of the ANOMALY_TYPE constants
    severity: str  # "low", "medium", "high"
    explanation: str
    historical_comparison: str
    relevant_transaction: Optional[dict] = None
    detection_date: Optional[date] = None
    suggested_review_action: Optional[str] = None
    acknowledged: bool = False  # User has acknowledged/seen this anomaly
    dismissed: bool = False  # User has dismissed this anomaly as false positive


# ---------------------------------------------------------------------------
# Anomaly type constants
# ---------------------------------------------------------------------------

ANOMALY_LARGE_EXPENSE = "LARGE_EXPENSE"
ANOMALY_SPENDING_INCREASE = "SPENDING_INCREASE"
ANOMALY_UNUSUAL_MERCHANT = "UNUSUAL_MERCHANT"
ANOMALY_POTENTIAL_DUPLICATE = "POTENTIAL_DUPLICATE"
ANOMALY_UNUSUAL_FREQUENCY = "UNUSUAL_FREQUENCY"
ANOMALY_CATEGORY_SPENDING_SPIKE = "CATEGORY_SPENDING_SPIKE"
ANOMALY_RECURRING_CHARGE_CHANGE = "RECURRING_CHARGE_CHANGE"
ANOMALY_BUDGET_DEVIATION = "BUDGET_DEVIATION"

ANOMALY_TYPES = [
    ANOMALY_LARGE_EXPENSE,
    ANOMALY_SPENDING_INCREASE,
    ANOMALY_UNUSUAL_MERCHANT,
    ANOMALY_POTENTIAL_DUPLICATE,
    ANOMALY_UNUSUAL_FREQUENCY,
    ANOMALY_CATEGORY_SPENDING_SPIKE,
    ANOMALY_RECURRING_CHARGE_CHANGE,
    ANOMALY_BUDGET_DEVIATION,
]


# ---------------------------------------------------------------------------
# Helper: compute normalized merchant key
# ---------------------------------------------------------------------------

def normalize_merchant(value: str | None) -> str:
    if not value:
        return ""
    import re
    cleaned = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    return " ".join(cleaned.split())


# ---------------------------------------------------------------------------
# Core detection functions
# -------------------------------------------------------------------------__

def detect_large_expense(
    db: Session,
    user_id: UUID,
    transaction: Transaction,
    *,
    threshold_multiplier: float = 2.0,
) -> Optional[Anomaly]:
    """Detect if a single transaction is unusually large compared to user's history.

    A transaction is flagged if its amount exceeds (mean + multiplier * stddev)
    of the user's historical expense amounts for similar categories.
    """
    from statistics import mean, stdev

    # Get user's historical expenses for same category type
    historical = db.execute(
        select(Transaction.amount)
        .join(Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Transaction.category_id == transaction.category_id,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.id != transaction.id,
            Transaction.transaction_date
            >= date.today() - timedelta(days=365),
        )
        .limit(30)
        .all()
    )
    amounts = [row[0] for row in historical if row[0] is not None]

    if len(amounts) < 3:
        return None  # Insufficient history

    avg = mean(amounts)
    std = stdev(amounts) if len(amounts) > 1 else Decimal("0")
    threshold = avg + Decimal(str(threshold_multiplier)) * std

    if transaction.amount > threshold:
        # Determine severity
        ratio = transaction.amount / avg if avg > 0 else Decimal("0")
        if ratio > 3:
            severity = "high"
        elif ratio > 2:
            severity = "medium"
        else:
            severity = "low"

        return Anomaly(
            id=f"large_expense_{transaction.id}",
            type=ANOMALY_LARGE_EXPENSE,
            severity=severity,
            explanation=(
                f"Transaction of {transaction.amount} is above your "
                f"historical average of {avg:.2f} for {transaction.category.name} "
                f"(ratio: {ratio:.1f}x)"
            ),
            historical_comparison=f"Historical average: {avg:.2f} (based on {len(amounts)} similar transactions)",
            relevant_transaction={
                "id": str(transaction.id),
                "amount": str(transaction.amount),
                "merchant": transaction.merchant_name or "—",
                "category": transaction.category.name,
                "date": transaction.transaction_date.isoformat(),
            },
            detection_date=date.today(),
            suggested_review_action=(
                "Review this transaction. Verify it's correct, or dismiss if it's a one-time occurrence."
            ),
        )

    return None


def detect_spending_increase(
    db: Session,
    user_id: UUID,
    *,
    window_months: int = 3,
    threshold_percentage: float = 50.0,
) -> List[Anomaly]:
    """Detect if user's spending rate has suddenly increased vs. historical trend.

    Compares the most recent window_months to the prior window_months.
    Flags if spending increase exceeds threshold_percentage.
    """
    from statistics import mean

    # Get monthly spending history
    history = db.execute(
        select(
            func.DATE_TRUNC("month", Transaction.transaction_date).label("m"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == "INR",
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
        )
        .group_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .order_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .all(),
    )

    if len(history) < 4:
        return []  # Insufficient history

    sorted_history = sorted(history, key=lambda r: r[0])
    # Split at midpoint
    mid = len(sorted_history) // 2
    prior = [Decimal(str(row.total)) for row in sorted_history[:mid]]
    recent = [Decimal(str(row.total)) for row in sorted_history[mid:]]

    if not prior or not recent:
        return []

    prior_avg = mean(prior) if prior else ZERO
    recent_avg = mean(recent) if recent else ZERO

    if prior_avg == 0:
        return []  # No prior spending

    increase_pct = ((recent_avg - prior_avg) / prior_avg) * 100

    if increase_pct > threshold_percentage:
        # Determine severity
        if increase_pct > 200:
            severity = "high"
        elif increase_pct > 100:
            severity = "medium"
        else:
            severity = "low"

        return [
            Anomaly(
                id=f"spending_increase_{len(history)}months",
                type=ANOMALY_SPENDING_INCREASE,
                severity=severity,
                explanation=(
                    f"Spending increased by {increase_pct:.1f}% "
                    f"vs. your historical average of {prior_avg:.2f}/month"
                ),
                historical_comparison=(
                    f"Prior {window_months}-month average: {prior_avg:.2f}/month\n"
                    f"Recent {window_months}-month average: {recent_avg:.2f}/month"
                ),
                detection_date=date.today(),
                suggested_review_action=(
                    "Review recent transactions. Determine if this is a sustained trend "
                    "or a temporary anomaly."
                ),
            )
        ]

    return []


def detect_unusual_merchant(
    db: Session,
    user_id: UUID,
    transaction: Transaction,
    *,
    months: int = 12,
) -> Optional[Anomaly]:
    """Detect if a merchant is unusual for the user (rare or first-time)."""

    # Get historical merchant counts
    historical = db.execute(
        select(Transaction.merchant_name, func.count(Transaction.id).label("cnt"))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
            Transaction.merchant_name.is_not(None),
        )
        .group_by(Transaction.merchant_name)
        .order_by(func.count(Transaction.id).desc())
        .limit(50)
        .all(),
    )

    if not historical:
        return None

    merchant_counts = {row[0]: row[1] for row in historical}
    total_transactions = sum(c for _, c in historical)

    # Check if this merchant is rare
    merchant_key = normalize_merchant(transaction.merchant_name)
    if not merchant_key:
        return None

    # Count transactions with similar merchant
    similar_count = 0
    for name, cnt in historical:
        if normalize_merchant(name) == merchant_key:
            similar_count = cnt
            break

    # Also check if merchant_name itself is new (not in history at all)
    is_completely_new = merchant_key not in {normalize_merchant(n) for n, _ in historical}

    if is_completely_new or similar_count < 3:
        # Determine severity
        if is_completely_new:
            severity = "high" if similar_count == 0 else "medium"
        else:
            severity = "medium" if similar_count < 3 else "low"

        return Anomaly(
            id=f"unusual_merchant_{transaction.id}",
            type=ANOMALY_UNUSUAL_MERCHANT,
            severity=severity,
            explanation=(
                f"Transaction with merchant '{transaction.merchant_name}' "
                f"is {'new to your history' if is_completely_new else 'rarely seen'} "
                f"({similar_count} previous transactions)"
            ),
            historical_comparison=(
                f"Your most common merchants: "
                f"{', '.join(name for name, _ in historical[:5])}"
            ),
            relevant_transaction={
                "id": str(transaction.id),
                "merchant": transaction.merchant_name or "—",
                "amount": str(transaction.amount),
                "category": transaction.category.name,
                "date": transaction.transaction_date.isoformat(),
            },
            detection_date=date.today(),
            suggested_review_action=(
                "Verify this transaction is correct. If it's a new merchant, "
                "consider adding a merchant preference for future categorization."
            ),
        )

    return None


def detect_potential_duplicate(
    db: Session,
    user_id: UUID,
    transaction: Transaction,
    *,
    window_days: int = 30,
) -> Optional[Anomaly]:
    """Detect if this transaction is potentially a duplicate of a recent one."""

    from sqlalchemy import select as sa_select

    recent = db.execute(
        sa_select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Transaction.transaction_type == transaction.transaction_type,
            Transaction.is_void.is_(False),
            Transaction.id != transaction.id,
            Transaction.transaction_date
            >= date.today() - timedelta(days=window_days),
            Transaction.merchant_name.ilike(f"%{transaction.merchant_name}%")
            if transaction.merchant_name
            else Transaction.description.ilike(f"%{transaction.description}%"),
            func.abs(Transaction.amount - transaction.amount) < Decimal("5.00"),
        )
        .limit(10)
        .all(),
    )

    if recent:
        return Anomaly(
            id=f"potential_duplicate_{transaction.id}",
            type=ANOMALY_POTENTIAL_DUPLICATE,
            severity="high",
            explanation=(
                f"This transaction may be a duplicate of a recent one. "
                f"Found {len(recent)} matching transactions in the last {window_days} days."
            ),
            historical_comparison=(
                f"Recent matching transactions in last {window_days} days: "
                f"{len(recent)} found"
            ),
            relevant_transaction={
                "id": str(transaction.id),
                "amount": str(transaction.amount),
                "merchant": transaction.merchant_name or "—",
                "category": transaction.category.name,
                "date": transaction.transaction_date.isoformat(),
            },
            detection_date=date.today(),
            suggested_review_action=(
                "Review for duplication. If this is a genuine new transaction, "
                "acknowledge this anomaly. If it's a duplicate, dismiss it."
            ),
        )

    return None


def detect_unusual_frequency(
    db: Session,
    user_id: UUID,
    *,
    window_days: int = 30,
    threshold: int = 10,
) -> List[Anomaly]:
    """Detect if user has an unusually high number of transactions in a period."""

    count = db.execute(
        select(func.count(Transaction.id))
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Transaction.is_void.is_(False),
            Transaction.transaction_date >= date.today() - timedelta(days=window_days),
        )
        .scalar(),
    )

    if count is None or count < threshold:
        return []

    # Determine severity
    if count > threshold * 3:
        severity = "high"
    elif count > threshold * 2:
        severity = "medium"
    else:
        severity = "low"

    return [
        Anomaly(
            id=f"unusual_frequency_{count}_{window_days}d",
            type=ANOMALY_UNUSUAL_FREQUENCY,
            severity=severity,
            explanation=(
                f"You had {count} transactions in the last {window_days} days, "
                f"which is above your typical frequency."
            ),
            historical_comparison=(
                f"Typical transactions in {window_days} days: varies by period; "
                f"this period has {count} transactions"
            ),
            detection_date=date.today(),
            suggested_review_action=(
                "Review recent transactions. This may be normal (e.g., month-end, "
                "payday) or warrant further attention."
            ),
        )
    ]


def detect_category_spending_spike(
    db: Session,
    user_id: UUID,
    category_id: UUID,
    *,
    current_amount: Decimal,
    window_months: int = 6,
    threshold_percentage: float = 100.0,
) -> Optional[Anomaly]:
    """Detect if spending in a category has spiked vs. historical average."""

    from statistics import mean

    # Get historical category spending
    history = db.execute(
        select(
            func.DATE_TRUNC("month", Transaction.transaction_date).label("m"),
            func.coalesce(func.sum(Transaction.amount), ZERO).label("total"),
        )
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Account.currency == "INR",
            Transaction.category_id == category_id,
            Transaction.transaction_type == "EXPENSE",
            Transaction.is_void.is_(False),
        )
        .group_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .order_by(func.DATE_TRUNC("month", Transaction.transaction_date))
        .all(),
    )

    if len(history) < 3:
        return None  # Insufficient history

    sorted_history = sorted(history, key=lambda r: r[0])
    amounts = [Decimal(str(row.total)) for row in sorted_history]
    historical_avg = mean(amounts) if amounts else ZERO

    if historical_avg == 0:
        return None  # No historical spending in this category

    ratio = (current_amount / historical_avg) if historical_avg > 0 else Decimal("0")

    if ratio > Decimal(str(threshold_percentage / 100)):
        # Determine severity
        if ratio > 3:
            severity = "high"
        elif ratio > 2:
            severity = "medium"
        else:
            severity = "low"

        # Get category name
        from app.models import Category
        cat = db.get(Category, category_id)
        cat_name = cat.name if cat else "unknown"

        return Anomaly(
            id=f"category_spending_spike_{category_id}",
            type=ANOMALY_CATEGORY_SPENDING_SPIKE,
            severity=severity,
            explanation=(
                f"Spending in '{cat_name}' category is {ratio:.1f}x your "
                f"historical average of {historical_avg:.2f}"
            ),
            historical_comparison=(
                f"Historical average: {historical_avg:.2f}/month "
                f"(based on {len(amounts)} months)"
            ),
            relevant_transaction={
                "id": None,
                "amount": str(current_amount),
                "category": cat_name,
            },
            detection_date=date.today(),
            suggested_review_action=(
                "Review category spending. This may be a one-time spike or a "
                "sustained trend. Consider adjusting your budget."
            ),
        )

    return None


def detect_budget_deviation(
    db: Session,
    user_id: UUID,
    *,
    threshold_percentage: float = 80.0,
) -> List[Anomaly]:
    """Detect if any category's spending has exceeded its budget threshold."""

    from app.models import Budget

    # Get user's budgets
    budgets = db.execute(
        select(Budget).where(Budget.user_id == user_id, Budget.is_active.is_(True))
    ).scalars().all()

    anomalies = []
    for budget in budgets:
        # Get spending in budget's category categories for the current period
        # Simplified: check if any category under this budget has exceeded
        # the threshold percentage of allocated amount
        category = db.get(Category, budget.category_id) if budget.category_id else None

        if not category:
            continue

        # Get recent spending in this category
        recent_spending = db.execute(
            select(func.coalesce(func.sum(Transaction.amount), ZERO))
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Transaction.user_id == user_id,
                Account.user_id == user_id,
                Account.currency == "INR",
                Transaction.category_id == category.id,
                Transaction.transaction_type == "EXPENSE",
                Transaction.is_void.is_(False),
                Transaction.transaction_date >= date.today() - timedelta(days=30),
            )
            .scalar(),
        )

        if recent_spending is None or recent_spending == ZERO:
            continue

        # Check against budget threshold
        budget_amount = budget.amount or ZERO
        if budget_amount > 0:
            pct = (recent_spending / budget_amount) * 100

            if pct >= threshold_percentage:
                severity = "high" if pct > 125 else "medium" if pct > 100 else "low"
                anomalies.append(
                    Anomaly(
                        id=f"budget_deviation_{budget.id}",
                        type=ANOMALY_BUDGET_DEVIATION,
                        severity=severity,
                        explanation=(
                            f"Your {category.name} spending of {recent_spending} "
                            f"is {pct:.1f}% of your {budget_amount} budget"
                        ),
                        historical_comparison=(
                            f"Budget: {budget_amount}, "
                            f"Current 30-day spending: {recent_spending}"
                        ),
                        detection_date=date.today(),
                        suggested_review_action=(
                            "Review your budget allocation. Consider increasing the budget, "
                            "reducing spending in this category, or setting up alerts."
                        ),
                    )
                )

    return anomalies


# ---------------------------------------------------------------------------
# Public API: run all detections for a transaction
# ---------------------------------------------------------------------------

def detect_anomalies_for_transaction(
    db: Session,
    user_id: UUID,
    transaction: Transaction,
) -> List[Anomaly]:
    """Run all anomaly detection rules against a transaction and return findings."""

    findings: List[Anomaly] = []

    # 1. Large expense
    large = detect_large_expense(db, user_id, transaction)
    if large:
        findings.append(large)

    # 2. Spending increase (needs historical context, run once per user)
    # Skip per-transaction; will be aggregated separately

    # 3. Unusual merchant
    unusual = detect_unusual_merchant(db, user_id, transaction)
    if unusual:
        findings.append(unusual)

    # 4. Potential duplicate
    duplicate = detect_potential_duplicate(db, user_id, transaction)
    if duplicate:
        findings.append(duplicate)

    # 5. Category spending spike (needs category_id)
    if transaction.category_id:
        spike = detect_category_spending_spike(
            db, user_id, transaction.category_id, current_amount=transaction.amount
        )
        if spike:
            findings.append(spike)

    return findings


# ---------------------------------------------------------------------------
# Aggregated detection: spending increase and budget deviation (user-level)
# ---------------------------------------------------------------------------

def get_user_anomalies(
    db: Session,
    user_id: UUID,
    *,
    include_spending_increase: bool = True,
    include_budget_deviation: bool = True,
) -> Dict[str, List[Anomaly]]:
    """Get all user-level anomalies.

    Returns a dict mapping anomaly type to list of anomalies.
    """
    results: Dict[str, List[Anomaly]] = {}

    # Spending increase
    if include_spending_increase:
        spending_inc = detect_spending_increase(db, user_id)
        if spending_inc:
            results[ANOMALY_SPENDING_INCREASE] = spending_inc

    # Budget deviation
    if include_budget_deviation:
        budget_dev = detect_budget_deviation(db, user_id)
        if budget_dev:
            results[ANOMALY_BUDGET_DEVIATION] = budget_dev

    return results


# ---------------------------------------------------------------------------
# Convenience: detect all anomalies for a user (aggregated)
# ---------------------------------------------------------------------------

def detect_all_user_anomalies(db: Session, user_id: UUID) -> Dict[str, List[Anomaly]]:
    """Detect all possible anomalies for a user.

    This is a comprehensive but potentially slow operation; use selectively.
    """
    from app.models import Category, Budget

    results: Dict[str, List[Anomaly]] = {}

    # Get all user transactions (non-void)
    transactions = db.execute(
        select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .where(
            Transaction.user_id == user_id,
            Account.user_id == user_id,
            Transaction.is_void.is_(False),
        )
        .order_by(Transaction.transaction_date.desc())
        .limit(50)
    ).scalars().all()

    # Per-transaction detections
    for tx in transactions:
        tx_findings = detect_anomalies_for_transaction(db, user_id, tx)
        for a in tx_findings:
            # Only add if not already present
            a_type = a.type
            if a_type not in results:
                results[a_type] = []
            if a not in results[a_type]:
                results[a_type].append(a)

    # User-level detections
    if include_spending_increase:
        spending_inc = detect_spending_increase(db, user_id)
        if spending_inc:
            results.setdefault(ANOMALY_SPENDING_INCREASE, []).extend(spending_inc)

    if include_budget_deviation:
        budget_dev = detect_budget_deviation(db, user_id)
        if budget_dev:
            results.setdefault(ANOMALY_BUDGET_DEVIATION, []).extend(budget_dev)

    # Category spending spikes - check each category the user has
    user_categories = db.execute(
        select(Category.id, Category.name).where(
            Category.user_id == user_id, Category.is_active.is_(True)
        )
    ).all()

    for cat_id, cat_name in user_categories:
        # Get recent total spending in this category
        recent_total = db.execute(
            select(func.coalesce(func.sum(Transaction.amount), ZERO))
            .join(Account, Transaction.account_id == Account.id)
            .where(
                Transaction.user_id == user_id,
                Account.user_id == user_id,
                Account.currency == "INR",
                Transaction.category_id == cat_id,
                Transaction.transaction_type == "EXPENSE",
                Transaction.is_void.is_(False),
                Transaction.transaction_date >= date.today() - timedelta(days=30),
            )
            .scalar(),
        )

        if recent_total and recent_total > ZERO:
            # Get historical average for this category
            hist = db.execute(
                select(func.DATE_TRUNC("month", Transaction.transaction_date).label("m"),
                       func.coalesce(func.sum(Transaction.amount), ZERO).label("total"))
                .join(Account, Transaction.account_id == Account.id)
                .where(
                    Transaction.user_id == user_id,
                    Account.user_id == user_id,
                    Account.currency == "INR",
                    Transaction.category_id == cat_id,
                    Transaction.transaction_type == "EXPENSE",
                    Transaction.is_void.is_(False),
                )
                .group_by(func.DATE_TRUNC("month", Transaction.transaction_date))
                .all()
            )

            if len(hist) >= 3:
                hist_amounts = [Decimal(str(row.total)) for row in hist]
                hist_avg = sum(hist_amounts) / len(hist_amounts)
                if hist_avg > ZERO:
                    ratio = recent_total / hist_avg
                    if ratio > 2:  # 2x historical average
                        severity = "high" if ratio > 5 else "medium" if ratio > 3 else "low"
                        results.setdefault(ANOMALY_CATEGORY_SPENDING_SPIKE, []).append(
                            Anomaly(
                                id=f"cat_spike_{cat_id}",
                                type=ANOMALY_CATEGORY_SPENDING_SPIKE,
                                severity=severity,
                                explanation=(
                                    f"Spending in '{cat_name}' is {ratio:.1f}x your "
                                    f"historical average"
                                ),
                                historical_comparison=(
                                    f"Historical average: {hist_avg:.2f}/month "
                                    f"(based on {len(hist)} months)"
                                ),
                                detection_date=date.today(),
                                suggested_review_action=(
                                    "Review category spending. This may be a one-time spike "
                                    "or a sustained trend."
                                ),
                            )
                        )

    return results