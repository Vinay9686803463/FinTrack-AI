from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import ValidationError

from app.api.dependencies import DB, Verified, csrf
from app.api.v1.endpoints.analytics import snapshot
from app.models import ImportBatch
from app.repositories import finance_repository as repo
from app.repositories import workflows
from app.repositories.ownership import owned
from app.schemas import portability as schema
from app.schemas.finance import Page
from app.services import exports, finance_service, imports, pdf_reports, report_sections


def throttle(request: Request, user: Verified):
    request.app.state.limiter.take("portability", str(user.id), 40, 60)


router = APIRouter(tags=["Imports and reports"], dependencies=[Depends(csrf), Depends(throttle)])
downloads = APIRouter(tags=["Exports"], dependencies=[Depends(snapshot), Depends(throttle)])
CSV = {200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}}


def download(name, data):
    return Response(
        data,
        media_type="text/csv" if name.endswith(".csv") else "application/pdf",
        headers={"Content-Disposition": f'attachment; filename="fintrack-{name}"'},
    )


@router.get("/imports/template", response_class=Response, responses=CSV)
def template():
    return download("template.csv", exports.csv_bytes(imports.HEADERS, []))


@router.post("/imports/preview", response_model=schema.Preview)
def preview(
    user: Verified,
    db: DB,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form(max_length=65536)] = "{}",
):
    try:
        options = schema.Mapping.model_validate_json(mapping)
    except ValidationError:
        raise repo.FinanceError("Invalid column or account mapping.") from None
    if file.content_type not in (
        "text/csv",
        "text/plain",
        "application/csv",
        "application/vnd.ms-excel",
        "application/octet-stream",
    ):
        raise repo.FinanceError("Choose a text CSV file.")
    result = imports.preview(
        db, user.id, file.file.read(imports.MAX_BYTES + 1), file.filename, options
    )
    db.commit()
    return result


@router.get("/imports", response_model=Page[schema.Batch])
def batches(user: Verified, db: DB, page: int = Query(1, ge=1, le=1000000)):
    from sqlalchemy.orm import defer

    query = (
        owned(ImportBatch, user.id)
        .options(defer(ImportBatch.preview))
        .order_by(ImportBatch.created_at.desc(), ImportBatch.id)
    )
    return workflows.paginate(db, query, page, 10)


@router.post("/imports/{key}/confirm", response_model=schema.Batch)
def confirm(user: Verified, db: DB, key: UUID, decisions: schema.Confirm):
    batch = imports.confirm(db, user, key, decisions)
    db.commit()
    return batch


@router.get("/imports/{key}/errors", response_class=Response, responses=CSV)
def errors(user: Verified, db: DB, key: UUID):
    batch = repo.record(db, ImportBatch, user.id, key)
    rows = (
        [(r["number"], r["status"], r["error"]) for r in batch.preview if r["status"] != "READY"]
        if batch.preview
        else [
            (r.row_number, r.status, r.error_message) for r in batch.rows if r.status != "IMPORTED"
        ]
    )
    return download("review.csv", exports.csv_bytes(("row", "status", "error"), sorted(rows)))


@downloads.get("/exports/{kind}", response_class=Response, responses=CSV)
def csv_export(
    user: Verified,
    db: DB,
    kind: Literal["transactions", "income", "expenses", "bills", "subscriptions", "occurrences"],
    filters: Annotated[schema.Export, Query()],
):
    return download(kind + ".csv", exports.export(db, user.id, kind, filters))


@downloads.get("/exports-xlsx/{kind}", response_class=Response)
def xlsx_export(
    user: Verified,
    db: DB,
    kind: Literal["transactions", "income", "expenses", "bills", "subscriptions", "occurrences"],
    filters: Annotated[schema.Export, Query()],
):
    headers, rows = exports.export_rows(db, user.id, kind, filters)
    data = exports.xlsx_bytes(headers, rows, sheet_name=kind[:31])
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="fintrack-{kind}.xlsx"'},
    )


def _report_preview(db, uid, filters):
    from app.schemas.analytics import Filters
    from app.services.analytics_service import Report

    options = filters.model_dump(exclude={"report"})
    if filters.report == "custom" and not filters.start_date:
        raise repo.FinanceError("Choose a custom date range.")
    report = Report(db, uid, Filters(**options))
    w = report.window
    totals = report.comparison()["current"]
    transactions = []
    scope = dict(
        currency=w.currency,
        date_from=w.start,
        date_to=w.end,
        category_id=w.category_id,
        account_id=w.account_id,
    )
    kind = (
        "INCOME"
        if filters.report == "income"
        else "EXPENSE"
        if filters.report == "expenses"
        else None
    )
    include_transfers = filters.report not in ("statement", "income", "expenses", "cashflow")
    items = []
    if filters.report in {
        "monthly",
        "annual",
        "custom",
        "cashflow",
        "statement",
        "transactions",
        "income",
        "expenses",
    }:
        items = finance_service.list_transactions(
            db, uid, **scope, include_transfers=include_transfers, kind=kind, page_size=100
        )["items"]
    for item in items:
        transactions.append(
            {
                "date": str(item.transaction_date),
                "type": item.transaction_type,
                "title": item.title,
                "account": item.account_name,
                "amount": f"{item.amount:.2f}",
                "currency": item.currency,
            }
        )
    return {
        "report": filters.report,
        "sections": report_sections.sections(db, uid, filters.report, report),
        "currency": w.currency,
        "start_date": str(w.start),
        "end_date": str(w.end),
        "totals": {
            k: (None if totals.get(k) is None else str(totals.get(k)))
            for k in (
                "income",
                "expenses",
                "net_savings",
                "savings_rate",
                "assets",
                "liabilities",
                "net_worth",
                "transactions",
            )
        },
        "transactions": transactions,
    }


@downloads.get("/reports/preview")
def report_preview(user: Verified, db: DB, filters: Annotated[schema.PdfFilters, Query()]):
    return _report_preview(db, user.id, filters)


@downloads.get(
    "/reports/pdf",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
def report(user: Verified, db: DB, filters: Annotated[schema.PdfFilters, Query()]):
    return download(filters.report + ".pdf", pdf_reports.generate(db, user.id, filters))
