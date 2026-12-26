"""Draw text only. No HTML, URL fetches, user-controlled markup or files."""

from datetime import timedelta
from io import BytesIO
from pathlib import Path
from threading import Lock

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from app.repositories.finance_repository import FinanceError
from app.schemas.analytics import Filters
from app.schemas.portability import Export
from app.services import exports
from app.services.analytics_service import Report

TITLES = {
    "monthly": "Monthly financial report",
    "annual": "Annual financial summary",
    "custom": "Financial report",
    "statement": "Income and expense statement",
    "income": "Income report",
    "expenses": "Expense report",
    "categories": "Category spending",
    "accounts": "Account balances",
    "transactions": "Transaction statement",
    "cashflow": "Cash-flow report",
    "budgets": "Budget utilization report",
    "goals": "Savings goal progress report",
    "forecast": "Financial forecast summary",
    "anomalies": "Unusual spending report",
    "savings": "Smart savings recommendations report",
    "commitments": "Subscriptions and bills",
}
FONT = "FinTrackSans"
FONT_LOCK = Lock()


def register_font():
    with FONT_LOCK:
        if FONT in pdfmetrics.getRegisteredFontNames():
            return
        for path in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        ):
            if Path(path).is_file():
                pdfmetrics.registerFont(TTFont(FONT, path))
                return
        raise FinanceError("Install DejaVu Sans or Noto Sans on the report server.")


class Document:
    def __init__(self, title, window):
        register_font()
        self.buffer = BytesIO()
        self.canvas = Canvas(self.buffer, pagesize=A4)
        self.canvas.setTitle("FinTrack AI · " + title)
        self.title = title
        self.window = window
        self.open_page()

    def open_page(self):
        c = self.canvas
        w = self.window
        c.setFillColorRGB(0.07, 0.13, 0.26)
        c.rect(0, 735, A4[0], 110, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(FONT, 12)
        c.drawString(38, 811, "FinTrack AI")
        c.setFont(FONT, 19)
        c.drawString(38, 780, self.title)
        c.setFont(FONT, 10)
        c.drawString(
            38, 754, f"{w.start}  –  {w.end}     /     {w.currency}     /     Generated {w.today}"
        )
        c.setFillColorRGB(0.25, 0.31, 0.44)
        c.setFont(FONT, 9)
        c.drawString(38, 28, "Private   /   FinTrack AI")
        c.drawRightString(554, 28, f"Page {c.getPageNumber()}")
        self.y = 705

    def line(self, text, value="", *, heading=False):
        c = self.canvas
        size = 12 if heading else 9
        width = 505 - pdfmetrics.stringWidth(value, FONT, size)
        text = " ".join(text.split()) or "—"
        while text:
            if self.y < (85 if heading else 54):
                c.showPage()
                self.open_page()
            start, end = 1, len(text)
            while start < end:
                mid = (start + end + 1) // 2
                if pdfmetrics.stringWidth(text[:mid], FONT, size) <= width:
                    start = mid
                else:
                    end = mid - 1
            if heading:
                self.y -= 7
                c.setFillColorRGB(0.9, 0.94, 1)
                c.rect(34, self.y - 6, 525, 22, fill=1, stroke=0)
            c.setFillColorRGB(0.07, 0.22, 0.5) if heading else c.setFillColorRGB(0.1, 0.15, 0.23)
            c.setFont(FONT, size)
            c.drawString(40, self.y, text[:start])
            c.drawRightString(554, self.y, value)
            self.y -= 25 if heading else 16
            text, value = text[start:], ""


def generate(db, uid, filters):
    options = filters.model_dump(exclude={"report"})
    if filters.report == "custom" and not filters.start_date:
        raise FinanceError("Choose a custom date range.")
    report = Report(db, uid, Filters(**options))
    w = report.window
    totals = report.comparison()["current"]
    doc = Document(TITLES[filters.report], w)
    symbol = {"INR": "₹", "USD": "$", "GBP": "£", "EUR": "€", "JPY": "¥"}.get(
        w.currency, w.currency + " "
    )

    def money(value):
        return "Unavailable" if value is None else f"{symbol}{value:,.2f}"

    doc.line("Recorded activity", heading=True)
    if w.previous_end == w.start - timedelta(days=1):
        opening = report.positions[0][w.previous_end]["net_worth"]
    else:
        # A partial prior month comparison does not necessarily end on the eve of this one.
        prior = w.start - timedelta(days=1)
        opening = Report(
            db,
            uid,
            Filters(currency=w.currency, account_id=w.account_id, start_date=prior, end_date=prior),
        ).comparison()["current"]["net_worth"]
    doc.line("Opening balance", money(opening))
    for key in (
        "income",
        "expenses",
        "net_savings",
        "savings_rate",
        "assets",
        "liabilities",
        "net_worth",
    ):
        value = totals[key]
        formatted = (
            money(value)
            if key != "savings_rate"
            else "Unavailable"
            if value is None
            else f"{value:.2f}%"
        )
        doc.line(
            "Closing balance / Net worth"
            if key == "net_worth"
            else key.replace("_", " ").capitalize(),
            formatted,
        )
    doc.line("Balances include transfers and all categories. Flows exclude voids and projections.")
    doc.line("Historical balances require known openings. Values reflect the current ledger.")
    if not totals["transactions"]:
        doc.line("No income or expenses recorded in this period.")
    if filters.report in ("monthly", "custom", "categories", "statement"):
        doc.line("Expenses by category", heading=True)
        for row in report.spending()["categories"]:
            if row["amount"]:
                doc.line(row["name"], money(row["amount"]))
    if filters.report in ("monthly", "custom", "accounts"):
        doc.line("Account balances", heading=True)
        for row in report.accounts():
            doc.line(row["name"], money(row["balance"]))

    scope = dict(
        currency=w.currency,
        date_from=w.start,
        date_to=w.end,
        category_id=w.category_id,
        account_id=w.account_id,
    )
    if filters.report in (
        "monthly",
        "annual",
        "custom",
        "transactions",
        "statement",
        "income",
        "expenses",
        "cashflow",
    ):
        doc.line("Transactions", heading=True)
        kind = (
            "INCOME"
            if filters.report == "income"
            else "EXPENSE"
            if filters.report == "expenses"
            else None
        )
        include_transfers = filters.report not in ("statement", "income", "expenses", "cashflow")
        for item in exports.ledger(
            db, uid, dict(**scope, include_transfers=include_transfers, kind=kind), 1000
        ):
            doc.line(
                f"{item.transaction_date}   {item.transaction_type}   "
                f"{item.title} · {item.account_name}",
                money(item.amount),
            )
            if item.description and item.description != item.title:
                doc.line(item.description)
    if filters.report in (
        "monthly",
        "annual",
        "custom",
        "cashflow",
        "statement",
        "income",
        "expenses",
    ):
        doc.line("Cash flow", heading=True)
        doc.line("Income", money(totals["income"]))
        doc.line("Expenses", money(totals["expenses"]))
        doc.line("Net savings", money(totals["net_savings"]))
    if filters.report in ("monthly", "annual", "custom", "budgets"):
        doc.line("Budget utilization", heading=True)
        from app.services import budget_service

        try:
            for row in budget_service.list_budgets(db, uid, currency=w.currency):
                doc.line(
                    f"{row.get('name', 'Budget')} · {row.get('status', '')}",
                    f"spent {money(row.get('spent_amount'))} / {money(row.get('amount'))}",
                )
        except Exception:
            doc.line("Budget data unavailable for this report.")
    if filters.report in ("monthly", "annual", "custom", "goals"):
        doc.line("Savings goal progress", heading=True)
        from app.services import goal_service

        try:
            for row in goal_service.list_goals(db, uid):
                if w.currency and row.get("currency") != w.currency:
                    continue
                doc.line(
                    f"{row.get('title', 'Goal')} · {row.get('status', '')}",
                    f"{money(row.get('current_amount'))} / {money(row.get('target_amount'))}",
                )
        except Exception:
            doc.line("Goal data unavailable for this report.")
    if filters.report in ("monthly", "annual", "custom", "forecast"):
        doc.line("Financial forecast summary", heading=True)
        doc.line("Forecasts are estimates based on historical records, not guarantees.")
        from app.services import forecasting_service as fs

        try:
            result = fs.generate_forecast(db, uid, currency=w.currency, months_ahead=3)
            for p in result.get("projections", []):
                doc.line(
                    f"{p['projection_month']} · {p['projection_label']}",
                    "expenses "
                    f"{money(p['projected_expenses'])} / savings {money(p['projected_savings'])}",
                )
        except Exception:
            doc.line("Forecast unavailable for the selected data.")
    if filters.report in ("monthly", "annual", "custom", "anomalies"):
        doc.line("Unusual spending summary", heading=True)
        doc.line("Signals are not confirmed fraud.")
        from app.services import anomaly_detection as ad

        try:
            items = []
            for fn in (
                ad.detect_large_expense,
                ad.detect_spending_increase,
                ad.detect_unusual_merchant,
                ad.detect_potential_duplicate,
                ad.detect_unusual_frequency,
            ):
                try:
                    items.extend(fn(db, uid, w.currency))
                except TypeError:
                    try:
                        items.extend(fn(db, uid))
                    except Exception:
                        pass
                except Exception:
                    pass
            for item in items[:50]:
                severity = getattr(item, "severity", "info")
                title = getattr(item, "title", "Signal")
                amount = getattr(item, "amount", None)
                doc.line(f"{str(severity).upper()} · {title}", money(amount))
        except Exception:
            doc.line("Unusual spending data unavailable for this report.")
    if filters.report in ("monthly", "annual", "custom", "savings"):
        doc.line("Smart savings recommendations", heading=True)
        doc.line("Estimates are not guarantees.")
        from app.services import savings_recommendations as sr

        try:
            items = sr.generate_all_recommendations(db, uid, w.currency)
            for item in items[:50]:
                priority = getattr(item, "priority", "info")
                title = getattr(item, "title", "Recommendation")
                amount = getattr(item, "estimated_potential_savings", None)
                doc.line(f"{str(priority).upper()} · {title}", money(amount))
        except Exception:
            doc.line("Savings recommendation data unavailable for this report.")
    if filters.report in ("monthly", "annual", "custom", "commitments"):
        for kind in ("bills", "subscriptions"):
            doc.line(kind.capitalize() + " · due or next renewal in period", heading=True)
            doc.line("Schedule amounts are shown for reference only.")
            for day, name, amount, _, status, _ref in exports.obligations(
                db, uid, kind, Export(**scope)
            ):
                doc.line(f"{day}   {status}   {name}", money(amount))
    doc.canvas.save()
    return doc.buffer.getvalue()
