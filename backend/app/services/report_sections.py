"""Read-only, owner-scoped detail shared by preview and PDF."""

from app.schemas.portability import Export
from app.services import exports


def sections(db, uid, kind, report):
    w = report.window
    result = []

    def add(title, dimension, fields, entries, note="", trend=False):
        rows = []
        for label, *values in entries:
            row = {
                key: None if val is None else f"{val:.2f}"
                for key, val in zip(fields, values, strict=True)
            }
            rows.append({"label": str(label), **row})
        result.append(
            dict(title=title, dimension=dimension, fields=fields, rows=rows, note=note, trend=trend)
        )

    if kind in {
        "custom",
        "annual",
        "monthly",
        "cashflow",
        "statement",
        "income",
        "expenses",
        "transactions",
    }:
        fields = (
            ["Income"]
            if kind == "income"
            else ["Expenses"]
            if kind == "expenses"
            else ["Income", "Expenses", "Net"]
        )

        def series():
            for p in report.series():
                amounts = {
                    "Income": p["income"],
                    "Expenses": p["expenses"],
                    "Net": p["income"] - p["expenses"],
                }
                yield (p["start"], *(amounts[key] for key in fields))

        add(
            "Cash flow by period",
            "Period starting",
            fields,
            series(),
            "Recorded flows exclude transfers.",
            True,
        )
    if kind in {"categories", "monthly", "custom", "statement", "expenses"}:
        add(
            "Expenses by category",
            "Category",
            ["Spent"],
            ((p["name"], p["amount"]) for p in report.spending()["categories"] if p["amount"]),
        )
    if kind in {"accounts", "monthly", "custom"}:
        add(
            "Account balances",
            "Account",
            ["Balance"],
            ((p["name"], p["balance"]) for p in report.accounts()),
            "Balances include transfers and all categories.",
        )
    if kind in {"commitments", "monthly", "annual", "custom"}:
        scope = Export(
            currency=w.currency,
            date_from=w.start,
            date_to=w.end,
            category_id=w.category_id,
            account_id=w.account_id,
        )
        for dataset in ("bills", "subscriptions"):
            add(
                dataset.capitalize(),
                "Due or renewal date and name",
                ["Scheduled"],
                (
                    (f"{day} · {name} · {status}", amount)
                    for day, name, amount, _, status, _ in exports.obligations(
                        db, uid, dataset, scope
                    )
                ),
                "Scheduled amounts are for reference only.",
            )
    if kind not in {"monthly", "annual", "budgets", "goals", "forecast", "anomalies", "savings"}:
        return result
    # Whole-currency snapshots cannot truthfully describe a filtered account or category.
    whole = not (w.account_id or w.category_id)
    note = "Current currency snapshot across accounts. Up to 50 entries."
    if whole and kind in {"monthly", "annual", "budgets"}:
        from app.services import budget_service

        add(
            "Budget utilization",
            "Budget",
            ["Spent", "Limit"],
            (
                (p["name"], p["spent_amount"], p["effective_amount"])
                for p in budget_service.list_budgets(db, uid, currency=w.currency)
            ),
            note,
        )
    if whole and kind in {"monthly", "annual", "goals"}:
        from app.services import goal_service

        add(
            "Savings goal progress",
            "Goal",
            ["Saved", "Target"],
            (
                (p["title"], p["saved_amount"], p["target_amount"])
                for p in goal_service.list_goals(db, uid, currency=w.currency)
            ),
            note,
        )
    if kind in {"monthly", "annual", "forecast"}:
        from app.services.forecasting_service import forecast_cashflow

        projections = forecast_cashflow(
            db,
            uid,
            months=3,
            currency=w.currency,
            account_id=w.account_id,
            category_id=w.category_id,
        )
        add(
            "Financial forecast",
            "Month",
            ["Income", "Expenses", "Net"],
            ((day, v["income"], v["expenses"], v["net"]) for day, v in projections.items()),
            "Three monthly projections from recorded history. Estimates are not guarantees.",
            True,
        )
    if whole and kind in {"monthly", "annual", "anomalies"}:
        from app.services.anomaly_detection import detect_all_user_anomalies

        groups = detect_all_user_anomalies(db, uid, w.currency)
        findings = [a for group in groups.values() for a in group][:50]
        add(
            "Unusual spending",
            "Severity and signal",
            ["Amount"],
            ((f"{a.severity} · {a.title}", a.amount) for a in findings),
            note + " Signals are not confirmed fraud.",
        )
    if whole and kind in {"monthly", "annual", "savings"}:
        from app.services.savings_recommendations import generate_all_recommendations

        add(
            "Savings ideas",
            "Priority and action",
            ["Estimated savings"],
            (
                (f"{a.priority} · {a.title}", a.estimated_potential_savings)
                for a in generate_all_recommendations(db, uid, w.currency)[:50]
            ),
            note + " Estimates are not guarantees.",
        )
    return result
