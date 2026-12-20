"""Calendar windows use the owner's civil dates, including both endpoints."""

from datetime import date, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.repositories.finance_repository import FinanceError
from app.schemas.analytics import Filters, Window
from app.services.finance_service import local_date

DAY = timedelta(days=1)


def month_start(day: date, offset=0):
    year_offset, month = divmod(day.month - 1 + offset, 12)
    return date(day.year + year_offset, month + 1, 1)


def dates(period: str, today: date, start: date | None = None, end: date | None = None):
    if period == "custom":
        if not start or not end or not start <= end <= today:
            raise FinanceError("Choose a start and end date through today")
        if (end - start).days >= 1096:
            raise FinanceError("Select at most 1,096 calendar days")
    elif start or end:
        raise FinanceError("Dates require a custom period")
    elif period in ("this_month", "last_month", "last_3_months", "last_6_months"):
        months = {"last_3_months": 3, "last_6_months": 6}.get(period, 1)
        offset = -1 if period == "last_month" else 0
        start = month_start(today, offset + 1 - months)
        boundary = month_start(today, offset + 1)
        end = min(today, boundary - DAY)
        previous = month_start(start, -months)
        # Full calendar windows compare entire months, including February.
        stop = start - DAY if end == boundary - DAY else min(start - DAY, previous + (end - start))
        return start, end, previous, stop
    elif period in ("this_year", "last_year"):
        year = today.year - (period == "last_year")
        start = date(year, 1, 1)
        end = min(today, date(year, 12, 31))
        previous = date(year - 1, 1, 1)
        stop = (
            start - DAY if end == date(year, 12, 31) else min(start - DAY, previous + (end - start))
        )
        return start, end, previous, stop
    elif period in ("this_week", "last_week"):
        start = today - DAY * (today.weekday() + (7 if period == "last_week" else 0))
        end = min(today, start + 6 * DAY)
        return start, end, start - 7 * DAY, end - 7 * DAY
    else:
        end = today - DAY if period == "yesterday" else today
        start = end - DAY * {"last_7_days": 6, "last_30_days": 29}.get(period, 0)
    return start, end, start - (end - start) - DAY, start - DAY


def resolve(filters: Filters, zone: str, currency: str) -> Window:
    zone = filters.timezone or zone
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise FinanceError("Unknown timezone") from None
    today = local_date(zone)
    period = filters.period or (
        "custom" if filters.start_date or filters.end_date else "this_month"
    )
    start, end, previous, stop = dates(period, today, filters.start_date, filters.end_date)
    length = (end - start).days + 1
    interval = filters.interval or (
        "daily" if length <= 45 else "weekly" if length <= 120 else "monthly"
    )
    if interval == "daily" and length > 366:
        raise FinanceError("Use weekly, monthly or yearly for more than 366 days")
    return Window(
        start=start,
        end=end,
        previous_start=previous,
        previous_end=stop,
        today=today,
        interval=interval,
        timezone=zone,
        currency=currency,
        account_id=filters.account_id,
        category_id=filters.category_id,
    )


def buckets(start, end, interval):
    """Clip partial calendar buckets to the selected range."""
    while start <= end:
        if interval == "weekly":
            stop = start + DAY * (6 - start.weekday())
        elif interval == "monthly":
            stop = month_start(start, 1) - DAY
        elif interval == "yearly":
            stop = date(start.year, 12, 31)
        else:
            stop = start
        yield start, min(end, stop)
        start = stop + DAY
