# Development roadmap

**Current milestone: Step 10 production readiness and deployment preparation
(local preparation complete; not deployed).**
See the [Step 10 report](STEP_10_REPORT.md), [deployment guide](DEPLOYMENT_GUIDE.md)
and [deployment checklist](DEPLOYMENT_CHECKLIST.md). Steps 9A–9F are recorded
in the [Step 9 report](STEP_9_REPORT.md) and its checkpoints; 9G remains
pending. Neon, Vercel, Google, SMTP, Upstash, Gemini and object-storage
provisioning and live verification remain manual/unverified. Numbers in
parentheses refer to the [feature checklist](FEATURE_CHECKLIST.md). The
[architecture decisions](ARCHITECTURE.md#financial-data-decisions)
apply throughout. Add automated tests as features land; Step 14 consolidates
the release suite.

### Step 1 — Project initialization and architecture

Create the isolated Python 3.12 FastAPI API, Vite client, development settings,
offline migration scaffold, public health contract, welcome screen and
non-submitting auth layouts. Verify lint, format, tests, build, responsive
navigation and live browser connectivity without credentials.

### Step 2 — PostgreSQL foundation and ownership

Implemented lazy SQLAlchemy 2/Psycopg sessions, UUID keys, 22 mappings,
owner-scoped relationships, decimal INR calculations, transfer/goal services,
a database probe and an idempotent default-category command. Verified migration
`0001_fintrack`, rollback, schema comparison and concurrency on disposable
PostgreSQL. See the [Step 2 report](STEP_2_REPORT.md).

Pending: confirm the intended new Neon database with read-only preflight,
obtain explicit authorization, then migrate, seed and verify remotely.

### Step 3 — Authentication and recovery (1–5) — complete locally

Implemented registration and login with Argon2id, Google OAuth/OIDC plumbing,
15-minute JWT access tokens with rotating opaque refresh families, email
verification, password recovery and change, profile GET/PATCH, role checks,
session management, CSRF/Origin validation, strict CORS, rate limiting,
redacted errors and branded responsive protected routes. Migration
`0002_auth_sessions` extends the Step 2 token table without replacing rows.
See the historical [Step 3 report](STEP_3_REPORT.md). Live Google, SMTP, Upstash and Neon
verification is pending credentials and explicit authorization.

### Step 4 — Core financial management (6–13, 33)

Implemented the protected dashboard, accounts, income and expenses, unified
history, categories, transfers, receipt management and persisted workspace
theme. `0003_finance_management` extends existing tables. See
[financial management](FINANCIAL_MANAGEMENT.md) and the [local checks](STEP_4_REPORT.md).
Profile read/update APIs exist; a dedicated profile editor (32) remains future work.

### Step 5 — Dashboard and analytics — complete locally

Implemented authenticated dashboard and `/analytics` with real backend
aggregates: summary metrics/comparisons, income-vs-expenses, category
breakdown, spending/savings/net-worth trends, account distribution, daily
expense heatmap, URL-backed filters, responsive/light-dark reporting, and
owner-scoped security. See [Step 5 report](STEP_5_REPORT.md).

### Step 6 — Advanced transaction management (6A–6F)

Implemented recurring income and expenses, subscriptions and trials (6A);
bill payments, calendar, reminders and in-app notifications (6B); reviewed
CSV imports, duplicate checks and CSV/PDF downloads (6C); tags, atomic bulk
actions and advanced history (6D). Protected routes and dashboard projections
use the existing ledger, authentication and analytics services (6E).
See [verification and migration evidence](STEP_6_REPORT.md) for 6F.

### Step 7 — Budgets and goals (14–16)

Owner-local overall and category budgets (7A), category allocations, comparisons,
period history and capped rollover (7B), deduplicated budget alerts (7C),
and savings targets with replay-safe deposits and withdrawals (7D). The
protected workspace, dashboard, analytics and inbox share these records,
including upcoming deadlines and monthly contribution trends (7E).
See [verification, migrations and measurements](STEP_7_REPORT.md) for 7F.

### Step 8 — Scheduled money and reminders (17–18, 31) — delivered in Step 6

Local scheduling, reminders and notifications are covered by Step 6.
Running the worker on a production schedule is an operational task.

### Step 9 — Financial analytics (19–20) — delivered in Step 5

Core financial analytics and interactive charts were delivered locally in Step 5
(trends, categories, cash flow, comparisons, net worth, heatmap, filters,
accessible data tables). Any future Step 9 expansion should build on the same
owner-scoped ledger and verified calculations.

Step 9A authentication/session and 9B API security audits are recorded in the
[Step 9 report](STEP_9_REPORT.md). Step 9C benchmarked 15 database-backed
workloads on an isolated PostgreSQL 18.7 dataset with 12,000 ledger entries for
one owner. No query or index change was retained because the measured candidate
balance rewrite was slower. See [benchmark evidence](PERFORMANCE_BENCHMARKS.md)
and the [database audit](DATABASE_OPTIMIZATION.md). Steps 9D–9G remain pending.

### Step 10 — Reports and data portability (21–23)

PDF reports and CSV import/export were delivered in Step 6. Step 8H adds XLSX for six datasets and section previews for 16 PDF types. See [Reports and exports](REPORTS_AND_EXPORTS.md).

### Step 10A–10I — Production readiness and deployment preparation (local phase)

Prepared and locally verified in the 2026-12-27 checkpoint: dependency audits
and the reviewed Pillow CVE mitigation; production configuration guards and a
safe `config_check` CLI; Neon pooled/direct URL rules, SSL/timeouts/pooling and
isolated migration/seed verification; Vercel backend/frontend configs with the
same-site `/api` proxy, SPA fallback, security/cache headers and lazy routes;
mock-tested Google/SMTP/Upstash/Gemini configuration and domain guidance;
private S3-compatible receipt storage alongside local storage; an authenticated
idempotent scheduler trigger for Vercel Schedules; request-size limits, security
headers, redacted structured logs, minimal health/readiness and optional
monitoring guidance; and the path-safe `backend/scripts/verify_step10.sh` gate.
See [STEP_10_REPORT.md](STEP_10_REPORT.md). No Vercel/Neon/provider deployment
or credential configuration was performed; those remain manual steps in the
[deployment guide](DEPLOYMENT_GUIDE.md).

### Step 11 — Consent-based AI and receipt processing (24–26, 29–30)

Step 8J integrates the assistant, receipt extraction and deterministic insight tools. See [AI integration](AI_INTEGRATION.md). Scheduled monthly summaries and live provider verification remain pending.

### Step 12 — Predictive insights (27–28)

Use scikit-learn for expense prediction using machine learning and unusual
spending detection. Evaluate on held-out time periods, compare with simple
baselines, isolate each owner's history and explain uncertainty. Provide
useful behavior when history is insufficient.

### Step 13 — Platform administration (34–40)

Step 8I added the dashboard, aggregate analytics, announcements, scoped audit viewer and registration control. Remaining work includes user management and default category management. Verify
role boundaries, redaction and aggregate-only analytics. Platform admins
must never be able to inspect private transactions.

### Step 14 — Resilience and automation (41–43)

Verify the Upstash adapter against a configured service, expand automated
testing and extend the [existing GitHub Actions workflow](../.github/workflows/ci.yml). Require checks
for permissions, money invariants, concurrency, privacy, accessibility,
migrations, lint and builds. Exercise service failure and recovery.

### Step 15 — Vercel deployment (44)

Prepare Vercel deployment with independent frontend and backend builds,
environment-scoped secrets, explicit origins, migration controls and rollback
instructions. Validate preview routing, cold starts, health checks and
production smoke tests before release.
