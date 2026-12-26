# Reports and Exports

## Supported report types (PDF/preview)
- `monthly`, `annual`, `custom`, `statement`, `income`, `expenses`, `categories`, `accounts`, `transactions`, `cashflow`, `budgets`, `goals`, `forecast`, `anomalies`, `savings`, `commitments`

## Endpoints (authenticated, owner-scoped)
- `GET /api/v1/reports/preview?report=...` — JSON preview (totals + transaction rows, date/currency/filter scoped)
- `GET /api/v1/reports/pdf?report=...` — PDF download (`application/pdf`, attachment)
- `GET /api/v1/exports/{kind}` — CSV export (`transactions|income|expenses|subscriptions|bills|occurrences`)
- `GET /api/v1/exports-xlsx/{kind}` — XLSX export

## Filters
- `currency`, `account_id`, `category_id`, `start_date`/`date_from`, `end_date`/`date_to`, `month` (monthly). Invalid/custom ranges rejected.

## Safety / correctness
- Owner isolation enforced via repository ownership filters; no cross-user rows in exports/preview.
- Decimal values preserved as formatted decimal strings; currency shown in report/preview.
- CSV/XLSX formula-injection protection via spreadsheet-safe value escaping (`'=...` for dangerous leading chars).
- Unauthorized requests return 401/403.

## Frontend
- `frontend/src/pages/reports/Reports.jsx`: report selection, period/account/category/currency filters, preview summary cards, charts (Recharts), transaction table, PDF/CSV/XLSX downloads, loading/error/empty states.
- Routes: `/reports` (PDF/preview), `/exports` (CSV/XLSX).

## Validation
- `backend/tests/test_reports_exports.py` — parameterized PDF generation for 16 report types, CSV/XLSX/PDF/preview consistency, formula-injection checks, unauthorized/empty-state, owner isolation.
- `frontend/src/test/reports.test.jsx` — preview/table/export UI rendering.
- `frontend/e2e/reports.spec.js` — browser preview + PDF/CSV/XLSX download flow (synthetic data).

## Limitations / follow-up
- Preview currently returns totals + transaction rows; report-type-specific chart datasets can be expanded further.
- Full browser download-content parsing and viewport/theme matrix should be extended in final regression.
