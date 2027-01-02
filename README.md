# FinTrack-AI
 
**FinTrack AI – AI-Powered Personal Finance Management System**

FinTrack AI is a personal finance project for tracking spending, budgeting and
saving, with INR as the default currency and separate totals per currency.
It pairs a React web client with a versioned FastAPI
service. Verified users can manage accounts, transactions, transfers, categories
and private receipts, set budgets and savings goals, plan recurring payments,
and import and report on their data. Consent-based AI assistant, receipt
extraction and categorization features run against a mock provider in local
tests and require a server-side Gemini key for live use. Machine-learning
forecasting remains under the roadmap.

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
  contributions. Planning does not post transactions.
  [Verification and status](docs/STEP_7_REPORT.md).
- **Steps 8–9** — advanced workflows, reports/exports, notifications,
  administration, AI integration with consent/privacy controls, and the
  authentication/API/PostgreSQL/AI security and performance audits are recorded
  in [reports and exports](docs/REPORTS_AND_EXPORTS.md),
  [AI integration](docs/AI_INTEGRATION.md),
  [Step 9 report](docs/STEP_9_REPORT.md) and
  [AI security and privacy](docs/AI_SECURITY_AND_PRIVACY.md). Schema head is
  `0011_receipt_hash_and_extraction` (35 application tables, 30 categories).
- **Step 10 (local preparation complete; not deployed)** — production
  configuration validation, Neon pooled/direct database rules and isolated
  migration verification, Vercel FastAPI/React configs with same-site `/api`
  proxy and SPA fallback, configurable private S3 receipt storage, authenticated
  idempotent scheduled-task trigger, defensive headers/log redaction/health
  readiness, dependency audits and the path-safe
  `backend/scripts/verify_step10.sh` gate. See the
  [Step 10 report](docs/STEP_10_REPORT.md),
  [deployment guide](docs/DEPLOYMENT_GUIDE.md) and
  [deployment checklist](docs/DEPLOYMENT_CHECKLIST.md). No live provider,
  database migration or deployment was performed.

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

Sign in separately in each tab. Reloading keeps the current session; a new tab
asks you to sign in again, even with **Remember me in this tab** selected.
**Sign Out** signs out all FinTrack tabs in this browser. See
[tab sessions and browser limitations](docs/AUTHENTICATION.md#client-session-behavior).

Authentication endpoints are under `/api/v1/auth`; see the
[API reference](docs/API_REFERENCE.md). With no SMTP host, development mail is
captured as private `.eml` files in ignored `backend/.mail/`. No external email
is sent. Private receipt files use ignored `backend/.receipts/` locally;
production/serverless use is configured with the private S3-compatible adapter
(`RECEIPT_STORAGE_BACKEND=s3`, see [storage setup](docs/STORAGE_SETUP.md)).

## Development checks

Run the complete Step 10 local release gate from the repository root (quotes
required because the path contains a space):

```bash
backend/scripts/verify_step10.sh
```

It uses the existing backend virtualenv, disposable test databases, no
secrets/deployment/commit/push, and fails on skipped tests. Individual commands:

```bash
# From backend/
.venv/bin/python -m pip check
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m app.core.config_check --env-file .env.example
.venv/bin/python -m pytest -v tests/test_step10.py
.venv/bin/python -m pytest -v
.venv/bin/python -m alembic heads
.venv/bin/python -m alembic history
.venv/bin/python -m tests.postgres
.venv/bin/python -m tests.browser

# From frontend/
npm ls --depth=0
npm run lint
npm test
npm run build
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
| [`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) | Authorized deployment sequence and manual provider setup |
| [`docs/DEPLOYMENT_CHECKLIST.md`](docs/DEPLOYMENT_CHECKLIST.md) | Local release gate and post-deploy manual smoke checks |
| [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) | Backend/frontend configuration reference and validation CLI |
| [`docs/NEON_SETUP.md`](docs/NEON_SETUP.md) | Pooled/direct Neon URLs, preflight, migration and seed guidance |
| [`docs/VERCEL_SETUP.md`](docs/VERCEL_SETUP.md) | Backend/frontend projects, same-site proxy, schedules and headers |
| [`docs/STORAGE_SETUP.md`](docs/STORAGE_SETUP.md) | Private S3-compatible receipt bucket setup |
| [`docs/PRODUCTION_SECURITY.md`](docs/PRODUCTION_SECURITY.md) | Hardening, log redaction, monitoring guidance and residual risk |
| [`docs/ROLLBACK_GUIDE.md`](docs/ROLLBACK_GUIDE.md) | Application/config/database/storage recovery runbook |
| [`docs/STEP_10_REPORT.md`](docs/STEP_10_REPORT.md) | Step 10A–10I evidence, statuses and remaining manual work |
| [`docs/ER_DIAGRAM.md`](docs/ER_DIAGRAM.md) | Mermaid relationship diagram |
| [`docs/MIGRATIONS.md`](docs/MIGRATIONS.md) | Revisions, verification, seed, backup and recovery |
| [`docs/DEVELOPMENT_ROADMAP.md`](docs/DEVELOPMENT_ROADMAP.md) | All 15 development steps |
| [`docs/FEATURE_CHECKLIST.md`](docs/FEATURE_CHECKLIST.md) | Delivery status of all 44 planned features and Step 10 checkpoint |
| [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Backend, frontend and dependent browser regression jobs on pushes and pull requests to `main` |

## License

Selection is pending. See [LICENSE](LICENSE).
