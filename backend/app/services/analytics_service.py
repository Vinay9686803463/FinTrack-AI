"""An owner-scoped report, computed once per request from one ledger snapshot."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, localcontext
from functools import cached_property
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account
from app.repositories import analytics_repository as queries
from app.repositories import finance_repository as repo
from app.schemas.analytics import Filters
from app.services import finance_service
from app.services import financial_calculations as calc
from app.services.analytics_periods import DAY, buckets, month_start, resolve
from app.services.financial_calculations import ZERO


def ratio(amount, base):
    with localcontext() as context:
        context.prec = 48
        return (Decimal(amount) / base).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compare(current, previous, *, observed=True):
    if current is None or previous is None:
        return dict(difference=None, percent=None, reason="Unavailable baseline")
    delta = current - previous
    if not observed:
        reason = "No prior activity"
    elif previous == 0:
        reason = "Zero baseline"
    elif previous < 0:
        reason = "Negative baseline"
    else:
        reason = None
    return dict(
        difference=delta, percent=None if reason else ratio(delta * 100, previous), reason=reason
    )


def metrics(days, start, end, position):
    income = sum((row.income for row in days), ZERO)
    expenses = sum((row.expenses for row in days), ZERO)
    transactions = sum(row.transactions for row in days)
    length = (end - start).days + 1
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    return dict(
        income=income,
        expenses=expenses,
        net_savings=calc.net_savings(income, expenses),
        savings_rate=calc.savings_percentage(income, expenses) if income else None,
        daily_expenses=ratio(expenses, length),
        monthly_expenses=ratio(expenses, months),
        monthly_income=ratio(income, months),
        transactions=transactions,
        daily_frequency=ratio(transactions, length),
        **position,
    )


def interval_totals(daily, start, end, interval):
    result = []
    for first, last in buckets(start, end, interval):
        income = expenses = ZERO
        day = first
        while day <= last:
            if row := daily.get(day):
                income += row.income
                expenses += row.expenses
            day += DAY
        result.append(dict(start=first, end=last, income=income, expenses=expenses))
    return result


class Report:
    def __init__(self, db: Session, owner: UUID, filters: Filters):
        self.db = db
        self.owner = owner
        settings = repo.settings(db, owner)
        accounts = db.scalars(
            select(Account).where(Account.user_id == owner).order_by(Account.name, Account.id)
        ).all()
        selected = next((a for a in accounts if a.id == filters.account_id), None)
        if filters.account_id and not selected:
            raise repo.NotFound("Account not found")
        if filters.category_id:
            repo.category(db, owner, filters.category_id)
        self.currencies = sorted({a.currency for a in accounts} or {settings.currency})
        default = settings.currency if settings.currency in self.currencies else self.currencies[0]
        currency = filters.currency or (selected.currency if selected else default)
        if currency not in self.currencies or (selected and selected.currency != currency):
            raise repo.FinanceError("Choose an available account currency")
        self.window = resolve(filters, settings.timezone, currency)
        self.scope = [
            a for a in accounts if a.currency == currency and (not selected or a.id == selected.id)
        ]
        zone = ZoneInfo(self.window.timezone)
        self.opened = {a.id: a.created_at.astimezone(zone).date() for a in self.scope}

    @cached_property
    def daily(self):
        return {row.day: row for row in self.db.execute(queries.daily(self.owner, self.window))}

    def calendar(self):
        day = self.window.start
        result = []
        while day <= self.window.end:
            row = self.daily.get(day)
            result.append(
                dict(day=day, expenses=row.expenses if row else ZERO, count=row.count if row else 0)
            )
            day += DAY
        return result

    def series(self):
        w = self.window
        current = interval_totals(self.daily, w.start, w.end, w.interval)
        prior = interval_totals(self.daily, w.previous_start, w.previous_end, w.interval)
        running = ZERO
        for index, point in enumerate(current):
            running += calc.net_savings(point["income"], point["expenses"])
            point["cumulative_savings"] = running
            for key in ("start", "end", "income", "expenses"):
                point[f"previous_{key}"] = prior[index][key] if index < len(prior) else None
        return current

    @cached_property
    def positions(self):
        """Apply openings only when recorded. Never infer an earlier opening date."""
        w = self.window
        cutoffs = [w.previous_end, *(end for _, end in buckets(w.start, w.end, w.interval))]
        events = defaultdict(list)
        unavailable = defaultdict(int)
        for account in self.scope:
            events[self.opened[account.id]].append((account.id, account.opening_balance))
        opening = {a.id: a.opening_balance for a in self.scope}
        first_seen = set()
        for row in self.db.execute(queries.balances(self.owner, w)):
            opened = self.opened[row.account]
            # A backdated entry is a valid flow, but its pre-opening balance is unknown.
            if row.account not in first_seen and row.first_day < opened:
                unavailable[row.first_day] += 1
                unavailable[opened] -= 1
            first_seen.add(row.account)
            events[max(opened, row.day)].append((row.account, opening[row.account] + row.movement))
        balances = {}
        assets = liabilities = ZERO
        missing = 0
        result = {}
        for day in sorted(set(cutoffs) | events.keys() | unavailable.keys()):
            if day > w.end:
                break
            missing += unavailable[day]
            for account_id, balance in events[day]:
                old = balances.get(account_id, ZERO)
                assets += max(balance, ZERO) - max(old, ZERO)
                liabilities += max(-balance, ZERO) - max(-old, ZERO)
                balances[account_id] = balance
            if day in cutoffs:
                if missing or (self.scope and not balances):
                    result[day] = dict(assets=None, liabilities=None, net_worth=None)
                else:
                    result[day] = dict(
                        assets=assets, liabilities=liabilities, net_worth=assets - liabilities
                    )
        return result, balances

    def worth(self):
        return [
            dict(end=end, **values)
            for end, values in self.positions[0].items()
            if end >= self.window.start
        ]

    def comparison(self):
        w = self.window
        positions = self.positions[0]

        def totals(start, end):
            rows = [row for day, row in self.daily.items() if start <= day <= end]
            return metrics(rows, start, end, positions[end])

        current = totals(w.start, w.end)
        previous = totals(w.previous_start, w.previous_end)
        changes = {
            key: compare(
                value,
                previous[key],
                observed=bool(previous["transactions"])
                if key not in positions[w.end]
                else bool(self.scope),
            )
            for key, value in current.items()
        }
        return dict(window=w, current=current, previous=previous, changes=changes)

    def spending(self):
        rows = self.db.execute(queries.category_totals(self.owner, self.window)).all()
        total = sum((row.amount for row in rows), ZERO)

        def item(identity, name, color, amount, previous):
            return dict(
                id=identity,
                name=name,
                color=color,
                amount=amount,
                previous=previous,
                share=ratio(amount * 100, total) if total else ZERO,
                change=compare(amount, previous),
            )

        categories = [item(*row) for row in rows]
        slices = [c for c in categories if c["amount"]]
        if len(slices) > 5:
            tail = slices[5:]
            slices = slices[:5] + [
                item(
                    None,
                    "Remaining categories",
                    None,
                    sum(c["amount"] for c in tail),
                    sum(c["previous"] for c in tail),
                )
            ]
        return dict(categories=categories, slices=slices)

    def accounts(self):
        rows = self.db.execute(queries.account_totals(self.owner, self.window))
        stats = {row.account_id: row for row in rows}
        balances = self.positions[1]
        result = []
        for a in self.scope:
            flow = stats.get(a.id)
            result.append(
                dict(
                    id=a.id,
                    name=a.name,
                    is_active=a.is_active,
                    account_type=a.account_type,
                    opened=self.opened[a.id],
                    balance=balances.get(a.id),
                    transactions=flow.transactions if flow else 0,
                    income=flow.income if flow else ZERO,
                    expenses=flow.expenses if flow else ZERO,
                )
            )
        return sorted(result, key=lambda item: -item["transactions"])

    def top_expenses(self):
        return self.db.execute(queries.top_expenses(self.owner, self.window)).mappings().all()

    def extras(self):
        w = self.window
        owner = self.owner
        rows = self.db.execute(queries.monthly(owner, w, month_start(w.today, -5))).all()
        months = {row.month: row for row in rows}
        monthly = []
        for offset in range(0, -6, -1):
            day = month_start(w.today, offset)
            row = months.get(day)
            income, expenses = (row.income, row.expenses) if row else (ZERO, ZERO)
            monthly.append(
                dict(
                    month=day.strftime("%Y-%m"),
                    income=income,
                    expenses=expenses,
                    net_savings=calc.net_savings(income, expenses),
                    savings_percentage=calc.savings_percentage(income, expenses),
                )
            )
        income = sum((row.income for row in rows), ZERO)
        expenses = sum((row.expenses for row in rows), ZERO)

        def breakdown(group):
            return finance_service.breakdowns(self.db, owner, w.currency, "EXPENSE", group)

        return dict(
            monthly=monthly,
            all_time_income=income,
            all_time_expenses=expenses,
            all_time_savings=calc.net_savings(income, expenses),
            all_time_accounts=breakdown("account"),
            all_time_categories=breakdown("category"),
            recent=self.db.execute(queries.recent(owner, w.currency)).mappings().all(),
        )

    def overview(self, *, dashboard=False):
        return dict(
            **self.comparison(),
            **self.spending(),
            currencies=self.currencies,
            accounts=self.accounts(),
            series=self.series(),
            worth=self.worth(),
            calendar=self.calendar(),
            top_expenses=self.top_expenses(),
            dashboard=self.extras() if dashboard else None,
        )
