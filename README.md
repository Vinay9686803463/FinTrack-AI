# FinTrack-AI

**FinTrack AI – AI-Powered Personal Finance Management System**

FinTrack AI is a personal finance project for tracking spending, budgeting and
saving, with INR as the default currency and separate totals per currency.
It pairs a React web client with a versioned FastAPI
service. Verified users can manage accounts, transactions, transfers, categories
and private receipts, set budgets and savings goals, plan recurring payments,
and import and report on their data.
AI and machine learning features remain planned.

## Current status

- **Step 1** — responsive welcome page, original SVG branding, live API status
  and public health contract.
- **Step 2** — 22 SQLAlchemy models, PostgreSQL migrations, exact Decimal
  calculations, ownership controls and 30 default categories.
- **Step 3** — registration, Argon2id, email verification, JWT access tokens,
  rotating opaque refresh cookies, sessions, recovery, role checks, Google
  OAuth/OIDC, profile API, rate limiting, notifications and protected routes.
  External providers are not configured in this workspace.
- **Step 4** — authenticated accounts, income and expenses, unified history,
  custom categories, transfers, receipt management and theme preferences.
  Introduced `0003_finance_management`.
- **Step 5** — authenticated dashboard and `/analytics` with real backend
  aggregates: summary cards, comparisons, income-vs-expenses, category
  breakdown, trends, savings growth, net worth, account distribution, daily
  expense heatmap, URL-backed filters, and responsive/light-dark reporting.
- **Step 6** — recurring income and expenses, subscriptions, bill payments,
  reminders, notifications, CSV review, CSV/PDF downloads, tags, bulk actions
  and advanced history. [Local verification](docs/STEP_6_REPORT.md).
- **Step 7** — `/budgets` for limits, category allocations, alerts, comparisons
  and capped rollover; `/goals` for targets and reversible allocations of
  existing funds. Dashboard and analytics show spending against limits,
  category splits, period changes, goal deadlines and six months of
  contributions. Planning does not post transactions. Schema head:
  `0008_planning_integrity` (33 application tables, 30 global categories).
  [Verification and status](docs/STEP_7_REPORT.md).

The welcome page is a public preview. After `/register`, verify via the
local mailbox and sign in at `/login`. `/dashboard` starts empty and shows
owner-scoped balances per currency. `/admin` requires an administrator role.
See the [workspace routes](docs/FINANCIAL_MANAGEMENT.md) and
[Step 5 report](docs/STEP_5_REPORT.md).

## Run locally

Use Python 3.12, Node.js 22.13+ on the 22.x line and npm. Open two terminals
in the repository root; the path contains a space, so quote it.

**API with a private local PostgreSQL instance**

```bash
cd backend
.venv/bin/python --version
.venv/bin/python -m pip install -r requirements-dev.txt
[ -f .env ] || cp -n .env.example .env
[ -n "$(grep '^JWT_SECRET_KEY=.\+' .env)" ] || .venv/bin/python -m app.core.dev_secret
.venv/bin/python -m app.db.local
```

Keep `DATABASE_URL` and `DIRECT_DATABASE_URL` blank in `.env`: the launcher
programmatically resolves the canonical socket URLs for the ignored
`backend/.local-pg/` socket-only cluster, starts or reuses it idempotently after
verifying database/role/revision identity, and serves the API on
`127.0.0.1:8001` without access logs or proxy-header trust. On a fresh checkout,
run `.venv/bin/python -m app.db.local --init` once to initialize, migrate and
seed a **new** cluster; existing clusters are never re-initialized or migrated
automatically. Stop the API with `Ctrl+C`; the verified cluster stays available
for the next run and for a one-shot local recovery on the next request. It
refuses to run when `DATABASE_URL` or `DIRECT_DATABASE_URL` is configured. For
an explicitly configured external database, start the API with
`.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8001 --no-access-log --no-proxy-headers`
instead. See [local setup](docs/SETUP.md) and [database setup](docs/DATABASE_SETUP.md).

For an existing local cluster, follow the [backup and upgrade procedure](docs/MIGRATIONS.md)
before using Step 7. PDF generation requires DejaVu Sans or Noto Sans on the API host.
With the local launcher running, `.venv/bin/python -m app.scheduler --local --limit 50`
from `backend/` posts due automatic entries and generates reminders. This command
changes the ledger. See [scheduler and payment rules](docs/FINANCIAL_MANAGEMENT.md#scheduled-money).

**Web**

```bash
cd frontend
npm ci
npm run dev
```

Open [FinTrack AI](http://localhost:5174) and
[Swagger UI](http://localhost:8001/docs). FinTrack owns ports **5174** and
**8001**; ports 5173 and 8000 are reserved for another project.

| GET route | Purpose |
| --- | --- |
| [`/`](http://localhost:8001/) | API identification and liveness |
| [`/api/health`](http://localhost:8001/api/health) | Unversioned liveness |
| [`/api/v1/health`](http://localhost:8001/api/v1/health) | Client connectivity check |
| [`/api/v1/health/database`](http://localhost:8001/api/v1/health/database) | Connected database (200) or disconnected (503) |

All liveness routes return:

```json
{"status":"healthy","service":"FinTrack AI API","version":"1.0.0"}
```

Authentication endpoints are under `/api/v1/auth`; see the
[API reference](docs/API_REFERENCE.md). With no SMTP host, development mail is
captured as private `.eml` files in ignored `backend/.mail/`. No external email
is sent. Private receipt files use ignored `backend/.receipts/` locally;
serverless use requires a durable private storage adapter.

## Development checks

```bash
# From backend/
.venv/bin/python -m pip check
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m pytest -v tests/test_budgets_goals.py
.venv/bin/python -m pytest -v
.venv/bin/python -m alembic heads
.venv/bin/python -m alembic history
.venv/bin/python -m tests.postgres

# From frontend/
npm ls --depth=0
npm run lint
npm test
npm run build
npm run test:e2e -- e2e/step7.spec.js
npm run test:e2e
```

Tests provision disposable PostgreSQL clusters; they never use SQLite or the
persistent development database. Browser tests use an independent cluster,
temporary mailbox, private receipt directory, loopback API and web port 5184.
See [testing](docs/TESTING.md) and the [Step 7 report](docs/STEP_7_REPORT.md) for results.

## Project guide

| Path | Contents |
| --- | --- |
| [`frontend/`](frontend/) | React, Vite, Tailwind, React Router, TanStack Query, Zustand and Axios |
| [`backend/`](backend/) | FastAPI, Pydantic Settings, SQLAlchemy 2, Psycopg 3, Alembic and Pytest |
| [`docs/SETUP.md`](docs/SETUP.md) | Prerequisites, environment, startup and verification |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Runtime boundaries, money, privacy and ownership rules |
| [`docs/AUTHENTICATION.md`](docs/AUTHENTICATION.md) | Identity, password, token, session and Google flows |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Implemented controls and deployment requirements |
| [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) | Endpoints, request fields and status codes |
| [`docs/FINANCIAL_MANAGEMENT.md`](docs/FINANCIAL_MANAGEMENT.md) | Workspace routes and workflows |
| [`docs/FINANCIAL_CALCULATIONS.md`](docs/FINANCIAL_CALCULATIONS.md) | Balance, liability and savings rules |
| [`docs/RECEIPT_STORAGE.md`](docs/RECEIPT_STORAGE.md) | Private file validation, storage and limitations |
| [`docs/GOOGLE_OAUTH_SETUP.md`](docs/GOOGLE_OAUTH_SETUP.md) | Google Cloud configuration |
| [`docs/EMAIL_SETUP.md`](docs/EMAIL_SETUP.md) | SMTP and local mail capture |
| [`docs/REDIS_SETUP.md`](docs/REDIS_SETUP.md) | Upstash REST rate limiting |
| [`docs/DATABASE.md`](docs/DATABASE.md) | Sessions, financial calculations and security boundaries |
| [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) | All 33 tables and fields across revisions |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Runtime, migration and scheduler requirements |
| [`docs/ER_DIAGRAM.md`](docs/ER_DIAGRAM.md) | Mermaid relationship diagram |
| [`docs/MIGRATIONS.md`](docs/MIGRATIONS.md) | Revisions, verification, seed, backup and recovery |
| [`docs/DEVELOPMENT_ROADMAP.md`](docs/DEVELOPMENT_ROADMAP.md) | All 15 development steps |
| [`docs/FEATURE_CHECKLIST.md`](docs/FEATURE_CHECKLIST.md) | Delivery status of all 44 planned features |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Backend, frontend and dependent browser regression jobs on pushes and pull requests to `main` |

## License

Selection is pending. See [LICENSE](LICENSE).
