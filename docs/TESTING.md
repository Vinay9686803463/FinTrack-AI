# Local verification

Use the pinned dependencies and system prerequisites in [setup](SETUP.md).
Install PostgreSQL 15+ server tools, DejaVu Sans or Noto Sans, and local Chrome
or the Playwright Chromium binary. Use the project virtual environment.

## Backend

From `backend/`:

```bash
.venv/bin/python -m pip check
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m pytest -v
.venv/bin/alembic heads
.venv/bin/alembic history
.venv/bin/python -m tests.postgres
```

`tests.postgres` uses private sockets and fresh databases. It runs upgrade,
schema comparison, downgrade to base, re-upgrade, another comparison and two
seed passes. The expected head is `0005_ledger_workflows` with 30 application
tables plus Alembic and 30 defaults (30 inserted, then zero). `test_database.py`
also checks an upgrade with a populated 0003 ledger.

`tests/test_workflows.py` covers date anchors and multipliers, local days and
trials, limits and retries on automatic processing, racing confirmations,
archived links, currency isolation, payment links, notification deduplication,
expired previews, duplicate and bulk decisions, rollback, authorization and
download limits. `test_reconciliation` checks actual ledger counts, summary
and analytics APIs, parsed CSV and extracted PDF text against both
[financial fixtures](FINANCIAL_CALCULATIONS.md#scheduled-and-imported-entries).

For the large-ledger measurement:

```bash
.venv/bin/python -m pytest -q -s tests/test_workflows.py::test_large_workflow_budget
```

The test inserts **10,000** transactions spread across 365 days in disposable
PostgreSQL, updates planner statistics and measures authenticated ASGI requests
through HTTPX. Output includes elapsed time, response bytes and SQLAlchemy
`before_cursor_execute` events (a driver batch counts as one execution).
Assertions cover result sizes, query budgets, oversize rejection, batch count
and final balance. Wall time includes validation and serialization, excludes
fixture generation and network latency and varies by host. See the
[Step 6 measurements](STEP_6_REPORT.md#17-performance-measurements).

## Frontend and browser

From `frontend/`, run the dedicated file before the full suite:

```bash
npm ls --depth=0
npm run lint
npm test
npm run build
npm run test:e2e -- e2e/step6.spec.js
npm run test:e2e
```

Vitest covers form behavior, decimal strings, confirmation, safe notification
links and report filters. `backend/tests/browser.py` provisions a separate
private cluster, a local mailbox, temporary receipts, an ephemeral loopback
API and Vite at `127.0.0.1:5184`. The browser signs up and verifies test users
through real requests. Run browser jobs sequentially because they share 5184.

The Step 6 browser scenarios cover payments and authorized replays, dashboard
and analytics, downloads, mapping and explicit duplicate decisions, tags,
bulk voids, URL persistence, navigation and session expiry. Layout checks run
at 360, 390, 768, 1024 and 1440 CSS pixels, with keyboard focus restoration,
dark/light mode, Axe on all eight new pages at 360 and 1440, and console and
network monitoring. The full suite also exercises welcome/auth, two-owner
finance, receipts and Step 5 analytics. Automated scans supplement manual
assistive-technology testing.

For a read-only development smoke check, open `http://localhost:5174` in a
fresh browser context. Direct visits to `/dashboard` and each protected
[workflow route](FINANCIAL_MANAGEMENT.md#protected-browser-routes) should
lead to `/login`. On `http://localhost:8001`, check `/docs`, `/openapi.json`,
`/api/v1/health` and `/api/v1/health/database`. Use disposable data for writes.
