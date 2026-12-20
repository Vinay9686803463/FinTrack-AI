"""Read-only dashboard and drill-down resources."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import DB, Verified
from app.schemas import analytics as schema
from app.services.analytics_service import Report


def snapshot(db: DB):
    # Run before the authentication reads so every section sees the same ledger.
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})


def throttle(request: Request, user: Verified):
    request.app.state.limiter.take("analytics", str(user.id), 120, 60)


router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
    dependencies=[Depends(snapshot), Depends(throttle)],
    responses={
        400: {"description": "Invalid range, timezone or currency"},
        401: {"description": "Session required"},
        404: {"description": "Unknown filter"},
        429: {"description": "Analytics limit reached"},
    },
)


def report(db: DB, user: Verified, filters: Annotated[schema.Filters, Query()]):
    return Report(db, user.id, filters)


Read = Annotated[Report, Depends(report)]


@router.get("/dashboard", response_model=schema.Overview)
def dashboard(
    db: DB,
    user: Verified,
    filters: Annotated[schema.DashboardFilters, Query()],
):
    """Current local month, with all-time context and five recent ledger rows."""
    return Report(db, user.id, schema.Filters(**filters.model_dump())).overview(dashboard=True)


@router.get("/overview", response_model=schema.Overview)
def overview(read: Read):
    """All charts and comparisons. Custom ranges: up to 1,096 days, 366 for daily."""
    return read.overview()


@router.get("/income-expenses", response_model=list[schema.FlowPoint])
@router.get("/spending-trends", response_model=list[schema.FlowPoint])
@router.get("/savings", response_model=list[schema.FlowPoint])
def cash_flow(read: Read):
    """Aligned income, spending and cumulative savings for each calendar bucket."""
    return read.series()


@router.get("/expense-categories", response_model=schema.Spending)
def spending(read: Read):
    """Full category changes and the top five plus the remaining share."""
    return read.spending()


@router.get("/net-worth", response_model=list[schema.WorthPoint])
def worth(read: Read):
    """Account closes, independent of category. Null means unavailable history."""
    return read.worth()


@router.get("/accounts", response_model=list[schema.AccountStats])
def accounts(read: Read):
    """Account closes and filtered flows, most active first."""
    return read.accounts()


@router.get("/heatmap", response_model=list[schema.Day])
def heatmap(read: Read):
    """Calendar expense amounts and expense counts, including zero days."""
    return read.calendar()


@router.get("/comparison", response_model=schema.Comparison)
def comparison(read: Read):
    """Period totals, previous totals, absolute changes and available percentages."""
    return read.comparison()


@router.get("/top-expenses", response_model=list[schema.Entry])
def largest(read: Read):
    """The five largest matching expenses, most recent first on ties."""
    return read.top_expenses()
