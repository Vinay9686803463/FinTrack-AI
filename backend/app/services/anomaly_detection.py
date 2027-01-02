"""Explainable, deterministic unusual-spending detection.

Uses only the owner's non-void ledger on active accounts in one currency.
Findings are statistical signals, never confirmed fraud accusations. Identifiers
and dedupe keys are stable so review decisions persist across reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import mean, pstdev
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Budget, Category, Notification, Transaction
from app.services import insight_reviews as reviews
from app.services import schedules

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PREFIX = "anomaly"
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}

ANOMALY_LARGE_EXPENSE = "LARGE_EXPENSE"
ANOMALY_SPENDING_INCREASE = "SPENDING_INCREASE"
ANOMALY_UNUSUAL_MERCHANT = "UNUSUAL_MERCHANT"
ANOMALY_POTENTIAL_DUPLICATE = "POTENTIAL_DUPLICATE"
ANOMALY_UNUSUAL_FREQUENCY = "UNUSUAL_FREQUENCY"
ANOMALY_CATEGORY_SPENDING_SPIKE = "CATEGORY_SPENDING_SPIKE"
ANOMALY_BUDGET_DEVIATION = "BUDGET_DEVIATION"

ANOMALY_TYPES = [
    ANOMALY_LARGE_EXPENSE,
    ANOMALY_SPENDING_INCREASE,
    ANOMALY_UNUSUAL_MERCHANT,
    ANOMALY_POTENTIAL_DUPLICATE,
    ANOMALY_UNUSUAL_FREQUENCY,
    ANOMALY_CATEGORY_SPENDING_SPIKE,
    ANOMALY_BUDGET_DEVIATION,
]


@dataclass(frozen=True)
class Anomaly:
    id: str
    type: str
    severity: str
    title: str
    explanation: str
    historical_comparison: str
    suggested_review_action: str
    detection_date: date
    currency: str
    amount: Decimal | None
    entity_type: str
    entity_id: UUID | None
    action_url: str | None
    dedupe_key: str

    def as_dict(self, row: Notification | None = None) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "severity": self.severity,
            "title": self.title,
            "explanation": self.explanation,
            "historical_comparison": self.historical_comparison,
            "suggested_review_action": self.suggested_review_action,
            "detection_date": self.detection_date.isoformat(),
            "currency": self.currency,
            "amount": f"{self.amount:.2f}" if self.amount is not None else None,
            "entity_type": self.entity_type,
            "entity_id": str(self.entity_id) if self.entity_id else None,
            "action_url": self.action_url,
            **reviews.review_state(row),
        }


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def normalize_merchant(value: str | None) -> str:
    """Return lowercase alphanumeric words for stable merchant comparisons."""
    import re

    if not value:
        return ""
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", value.lower()).split())


def _expenses(db: Session, user_id: UUID, currency: str) -> list[dict]:
    """Load owner-scoped, non-void expenses on active accounts in one currency."""
    stmt = (
        select(
            Transaction.id,
            Transaction.title,
            Transaction.merchant_name,
            Transaction.amount,
            Transaction.transaction_date,
            Transaction.category_id,
            Transaction.account_id,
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
        )
        .order_by(Transaction.transaction_date, Transaction.id)
    )
    return [
        {
            "id": row[0],
            "title": row[1],
            "merchant": normalize_merchant(row[2] or row[1]),
            "amount": row[3],
            "date": row[4],
            "category_id": row[5],
            "account_id": row[6],
            "category_name": row[7],
        }
        for row in db.execute(stmt).all()
    ]


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _shift_month(day: date, months: int) -> date:
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def _complete_months(today: date, count: int) -> list[date]:
    """Return the last `count` complete calendar month starts, chronological."""
    current = _month_start(today)
    return [_shift_month(current, -offset) for offset in range(count, 0, -1)]


def _finding(
    *,
    ident: str,
    kind: str,
    severity: str,
    title: str,
    explanation: str,
    comparison: str,
    action: str,
    day: date,
    currency: str,
    amount: Decimal | None,
    entity_type: str,
    entity_id: UUID | None,
) -> Anomaly:
    key = reviews.dedupe_key(PREFIX, ident)
    return Anomaly(
        id=ident,
        type=kind,
        severity=severity,
        title=title,
        explanation=explanation,
        historical_comparison=comparison,
        suggested_review_action=action,
        detection_date=day,
        currency=currency,
        amount=_money(amount) if amount is not None else None,
        entity_type=entity_type,
        entity_id=entity_id,
        action_url=f"/transactions/{entity_id}" if entity_type == "TRANSACTION" else None,
        dedupe_key=key,
    )


def detect_large_expense(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
    threshold_multiplier: float = 2.0,
) -> list[Anomaly]:
    """Flag recent expenses well above the owner's historical distribution."""
    day = today or schedules.today(db, user_id)
    start = day - timedelta(days=30)
    rows = _expenses(db, user_id, currency)
    findings: list[Anomaly] = []
    for row in rows:
        if row["date"] < start or row["date"] > day:
            continue
        history = [
            prev["amount"]
            for prev in rows
            if prev["date"] < row["date"] and prev["category_id"] == row["category_id"]
        ]
        if len(history) < 5:
            history = [prev["amount"] for prev in rows if prev["date"] < row["date"]]
        if len(history) < 5:
            continue
        avg = mean(history)
        spread = pstdev(history)
        cutoff = avg + Decimal(str(threshold_multiplier)) * spread
        if row["amount"] <= cutoff or row["amount"] <= max(avg * 2, Decimal("500.00")):
            continue
        severity = "high" if row["amount"] > avg + Decimal(3) * spread else "medium"
        findings.append(
            _finding(
                ident=f"large:{row['id']}",
                kind=ANOMALY_LARGE_EXPENSE,
                severity=severity,
                title=f"Unusually large expense: {row['title']}",
                explanation=(
                    f"{row['title']} ({row['category_name']}) is above the usual range for "
                    f"this owner's history. Review the transaction to confirm it is expected."
                ),
                comparison=(
                    f"Amount {_money(row['amount'])} vs. historical average "
                    f"{_money(avg)} and cutoff {_money(Decimal(str(cutoff)))} "
                    f"across {len(history)} prior expenses."
                ),
                action="Compare with the receipt or merchant statement before taking action.",
                day=day,
                currency=currency,
                amount=row["amount"],
                entity_type="TRANSACTION",
                entity_id=row["id"],
            )
        )
    return findings


def detect_potential_duplicate(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
    window_days: int = 7,
) -> list[Anomaly]:
    """Flag repeated same-merchant, same-amount expenses in a short window."""
    day = today or schedules.today(db, user_id)
    start = day - timedelta(days=30)
    rows = _expenses(db, user_id, currency)
    findings: list[Anomaly] = []
    for row in rows:
        if row["date"] < start or row["date"] > day or not row["merchant"]:
            continue
        match = next(
            (
                prev
                for prev in rows
                if prev["id"] != row["id"]
                and prev["date"] < row["date"]
                and (row["date"] - prev["date"]).days <= window_days
                and prev["merchant"] == row["merchant"]
                and prev["amount"] == row["amount"]
            ),
            None,
        )
        if match is None:
            continue
        findings.append(
            _finding(
                ident=f"duplicate:{row['id']}",
                kind=ANOMALY_POTENTIAL_DUPLICATE,
                severity="medium",
                title=f"Possible duplicate: {row['title']}",
                explanation=(
                    "An expense with the same merchant and amount appeared within "
                    f"{window_days} days. This may be a repeat charge or a genuine second purchase."
                ),
                comparison=(
                    f"{_money(row['amount'])} on {row['date'].isoformat()} matches "
                    f"{match['title']} on {match['date'].isoformat()}."
                ),
                action="Check both entries and void the duplicate if one was recorded twice.",
                day=day,
                currency=currency,
                amount=row["amount"],
                entity_type="TRANSACTION",
                entity_id=row["id"],
            )
        )
    return findings


def detect_unusual_merchant(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Anomaly]:
    """Flag recent merchants absent from the owner's prior 180 days."""
    day = today or schedules.today(db, user_id)
    start = day - timedelta(days=30)
    rows = _expenses(db, user_id, currency)
    prior = [r for r in rows if r["date"] < start and r["date"] >= day - timedelta(days=210)]
    if len(prior) < 10:
        return []
    known = {r["merchant"] for r in prior if r["merchant"]}
    recent = [r for r in rows if start <= r["date"] <= day and r["merchant"] not in known]
    recent.sort(key=lambda r: r["amount"], reverse=True)
    return [
        _finding(
            ident=f"merchant:{row['id']}",
            kind=ANOMALY_UNUSUAL_MERCHANT,
            severity="low",
            title=f"First-time merchant: {row['title']}",
            explanation=(
                "This merchant has not appeared in the owner's recent spending history. "
                "Confirm the charge is recognized."
            ),
            comparison=f"Not seen in {len(prior)} prior expenses over the last 180 days.",
            action="Verify the merchant name on the statement if the charge is unexpected.",
            day=day,
            currency=currency,
            amount=row["amount"],
            entity_type="TRANSACTION",
            entity_id=row["id"],
        )
        for row in recent[:5]
    ]


def detect_unusual_frequency(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Anomaly]:
    """Flag a week with substantially more expenses than the trailing baseline."""
    day = today or schedules.today(db, user_id)
    week_start = day - timedelta(days=day.weekday())
    week_end = week_start + timedelta(days=6)
    baseline_start = week_start - timedelta(days=90)
    rows = _expenses(db, user_id, currency)
    current = [r for r in rows if week_start <= r["date"] <= min(week_end, day)]
    prior = [r for r in rows if baseline_start <= r["date"] < week_start]
    weekly_average = len(prior) / 13
    threshold = max(5, int(weekly_average * 2.5))
    if weekly_average < 1 or len(current) < threshold:
        return []
    total = sum((r["amount"] for r in current), ZERO)
    return [
        _finding(
            ident=reviews.aggregate_id(f"frequency:{week_start.isoformat()}", currency),
            kind=ANOMALY_UNUSUAL_FREQUENCY,
            severity="medium",
            title="Higher transaction frequency this week",
            explanation=(
                f"{len(current)} expenses were recorded this week, well above the usual pace. "
                "Review the list to confirm no entries are duplicated or mistaken."
            ),
            comparison=(
                f"{len(current)} expenses totalling {_money(total)} vs. a 90-day weekly "
                f"average of {weekly_average:.1f} expenses."
            ),
            action="Inspect this week's transactions and dismiss if the activity is expected.",
            day=day,
            currency=currency,
            amount=total,
            entity_type="TRANSACTION",
            entity_id=current[0]["id"],
        )
    ]


def _monthly_totals(rows: list[dict], months: list[date]) -> dict[date, Decimal]:
    totals = {month: ZERO for month in months}
    for row in rows:
        key = _month_start(row["date"])
        if key in totals:
            totals[key] += row["amount"]
    return totals


def detect_spending_increase(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Anomaly]:
    """Flag a complete month whose total spending jumps versus the prior three months."""
    day = today or schedules.today(db, user_id)
    months = _complete_months(day, 4)
    rows = _expenses(db, user_id, currency)
    totals = _monthly_totals(rows, months)
    latest = months[-1]
    baseline = mean([totals[m] for m in months[:-1]])
    if baseline < Decimal("500.00") or totals[latest] <= baseline * Decimal("1.4"):
        return []
    return [
        _finding(
            ident=reviews.aggregate_id(f"spending-increase:{latest.isoformat()}", currency),
            kind=ANOMALY_SPENDING_INCREASE,
            severity="medium",
            title=f"Spending increased in {latest.strftime('%B %Y')}",
            explanation=(
                "Total expenses for the last complete month rose sharply compared with "
                "the preceding three months. This is a signal to review, not a confirmed issue."
            ),
            comparison=(
                f"{_money(totals[latest])} vs. three-month average {_money(baseline)} "
                f"(+{_money(totals[latest] - baseline)})."
            ),
            action="Review the month's largest categories before adjusting budgets.",
            day=day,
            currency=currency,
            amount=totals[latest],
            entity_type="BUDGET",
            entity_id=None,
        )
    ]


def detect_category_spending_spike(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Anomaly]:
    """Flag categories whose last complete month exceeded their trailing baseline."""
    day = today or schedules.today(db, user_id)
    months = _complete_months(day, 4)
    rows = _expenses(db, user_id, currency)
    latest = months[-1]
    findings: list[Anomaly] = []
    for cat_id in {r["category_id"] for r in rows if _month_start(r["date"]) == latest}:
        prior = [
            sum(
                (
                    r["amount"]
                    for r in rows
                    if r["category_id"] == cat_id and _month_start(r["date"]) == m
                ),
                ZERO,
            )
            for m in months[:-1]
        ]
        if sum(1 for value in prior if value > ZERO) < 2:
            continue
        baseline = mean(prior)
        current = sum(
            (
                r["amount"]
                for r in rows
                if r["category_id"] == cat_id and _month_start(r["date"]) == latest
            ),
            ZERO,
        )
        if baseline < Decimal("200.00") or current <= baseline * Decimal("1.5"):
            continue
        name = next(r["category_name"] for r in rows if r["category_id"] == cat_id)
        findings.append(
            _finding(
                ident=reviews.aggregate_id(
                    f"category-spike:{latest.isoformat()}:{cat_id}", currency
                ),
                kind=ANOMALY_CATEGORY_SPENDING_SPIKE,
                severity="medium",
                title=f"{name} spending spike in {latest.strftime('%B %Y')}",
                explanation=(
                    f"Spending in {name} was substantially higher than recent months. "
                    "Check whether the increase reflects a one-off purchase."
                ),
                comparison=(
                    f"{_money(current)} vs. three-month average {_money(baseline)} in {name}."
                ),
                action="Compare the category's transactions with its budget for that month.",
                day=day,
                currency=currency,
                amount=current,
                entity_type="CATEGORY",
                entity_id=cat_id,
            )
        )
    return findings


def detect_budget_deviation(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> list[Anomaly]:
    """Flag active budgets whose period spending crossed the effective limit threshold."""
    day = today or schedules.today(db, user_id)
    budgets = db.scalars(
        select(Budget).where(
            Budget.user_id == user_id,
            Budget.is_archived.is_(False),
            Budget.currency == currency,
            Budget.start_date <= day,
            Budget.end_date >= day,
        )
    ).all()
    rows = _expenses(db, user_id, currency)
    findings: list[Anomaly] = []
    for budget in budgets:
        spent = sum(
            (
                r["amount"]
                for r in rows
                if budget.start_date <= r["date"] <= day
                and (budget.category_id is None or r["category_id"] == budget.category_id)
            ),
            ZERO,
        )
        threshold = Decimal(max(budget.alert_threshold or 80, 1)) / Decimal(100)
        limit = budget.amount + (budget.rollover_amount or ZERO)
        if spent <= limit * threshold:
            continue
        findings.append(
            _finding(
                ident=f"budget:{budget.id}:{budget.start_date.isoformat()}",
                kind=ANOMALY_BUDGET_DEVIATION,
                severity="high" if spent > limit else "medium",
                title=f"Budget threshold reached: {budget.name}",
                explanation=(
                    f"Spending for {budget.name} passed its "
                    f"{budget.alert_threshold or 80}% alert threshold."
                ),
                comparison=(
                    f"{_money(spent)} spent of {_money(limit)} budget "
                    f"through {day.isoformat()} (period ends {budget.end_date.isoformat()})."
                ),
                action="Review remaining planned spending or adjust the budget deliberately.",
                day=day,
                currency=currency,
                amount=spent,
                entity_type="BUDGET",
                entity_id=budget.id,
            )
        )
    return findings


def detect_anomalies_for_transaction(
    db: Session,
    user_id: UUID,
    transaction: Transaction,
    *,
    currency: str | None = None,
    today: date | None = None,
) -> list[Anomaly]:
    """Return per-transaction findings for an owner-scoped, non-void expense."""
    day = today or schedules.today(db, user_id)
    if transaction.user_id != user_id or transaction.transaction_type != "EXPENSE":
        return []
    account = db.scalar(
        select(Account).where(
            Account.id == transaction.account_id,
            Account.user_id == user_id,
            Account.is_active.is_(True),
        )
    )
    if account is None or (currency and account.currency != currency):
        return []
    selected_currency = currency or account.currency
    findings = (
        detect_large_expense(db, user_id, selected_currency, today=day)
        + detect_potential_duplicate(db, user_id, selected_currency, today=day)
        + detect_unusual_merchant(db, user_id, selected_currency, today=day)
    )
    return [item for item in findings if item.entity_id == transaction.id]


def detect_all_user_anomalies(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> dict[str, list[Anomaly]]:
    """Compute all deterministic findings grouped by anomaly type."""
    day = today or schedules.today(db, user_id)
    detected = (
        detect_large_expense(db, user_id, currency, today=day)
        + detect_potential_duplicate(db, user_id, currency, today=day)
        + detect_unusual_merchant(db, user_id, currency, today=day)
        + detect_unusual_frequency(db, user_id, currency, today=day)
        + detect_spending_increase(db, user_id, currency, today=day)
        + detect_category_spending_spike(db, user_id, currency, today=day)
        + detect_budget_deviation(db, user_id, currency, today=day)
    )
    unique: dict[str, Anomaly] = {item.id: item for item in detected}
    grouped: dict[str, list[Anomaly]] = {kind: [] for kind in ANOMALY_TYPES}
    for item in sorted(unique.values(), key=lambda a: (SEVERITY_ORDER.get(a.severity, 99), a.id)):
        grouped[item.type].append(item)
    return grouped


def get_user_anomalies(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> dict:
    """Return grouped findings merged with persisted acknowledgment/dismissal state."""
    grouped = detect_all_user_anomalies(db, user_id, currency, today=today)
    items = [item for group in grouped.values() for item in group]
    states = reviews.review_map(db, user_id, {item.dedupe_key for item in items})
    return {
        "anomalies": {
            kind: [item.as_dict(states.get(item.dedupe_key)) for item in group]
            for kind, group in grouped.items()
        },
        "total_count": len(items),
        "currency": currency,
    }


def _persist(db: Session, user_id: UUID, item: Anomaly) -> int:
    return reviews.persist(
        db,
        user_id,
        key=item.dedupe_key,
        notification_type="UNUSUAL_SPENDING",
        title=item.title,
        message=f"{item.explanation} {item.historical_comparison}",
        entity_type=item.entity_type,
        entity_id=item.entity_id,
        action_url=item.action_url,
    )


def review_key(db: Session, user_id: UUID, ident: str, currency: str) -> str:
    """A first review may precede generation. Only materialize a current owner finding."""
    key = reviews.dedupe_key(PREFIX, ident)
    if reviews.resolve(db, user_id, key, lock=False) is None:
        groups = detect_all_user_anomalies(db, user_id, currency)
        for group in groups.values():
            for item in group:
                if item.id == ident:
                    _persist(db, user_id, item)
                    return key
    return key


def persist_user_anomalies(
    db: Session,
    user_id: UUID,
    currency: str = "INR",
    *,
    today: date | None = None,
) -> dict:
    """Persist new findings as reviewable notification rows without touching prior reviews."""
    grouped = detect_all_user_anomalies(db, user_id, currency, today=today)
    items = [item for group in grouped.values() for item in group]
    new_keys = []
    for item in items:
        if _persist(db, user_id, item):
            new_keys.append(item.dedupe_key)
    reviews.deliver(db, user_id, new_keys)
    created = len(new_keys)
    db.commit()
    return {"created": created, "total": len(items), "currency": currency}
