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
    "custom": "Financial report",
    "statement": "Income and expense statement",
    "categories": "Category spending",
    "accounts": "Account balances",
    "transactions": "Transaction statement",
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
    if filters.report in ("monthly", "custom", "transactions", "statement"):
        doc.line("Transactions", heading=True)
        for item in exports.ledger(
            db, uid, dict(**scope, include_transfers=filters.report != "statement"), 1000
        ):
            doc.line(
                f"{item.transaction_date}   {item.transaction_type}   "
                f"{item.title} · {item.account_name}",
                money(item.amount),
            )
            if item.description and item.description != item.title:
                doc.line(item.description)
    if filters.report in ("monthly", "custom", "commitments"):
        for kind in ("bills", "subscriptions"):
            doc.line(kind.capitalize() + " · due or next renewal in period", heading=True)
            doc.line("Schedule amounts are shown for reference only.")
            for day, name, amount, _, status, _ref in exports.obligations(
                db, uid, kind, Export(**scope)
            ):
                doc.line(f"{day}   {status}   {name}", money(amount))
    doc.canvas.save()
    return doc.buffer.getvalue()
