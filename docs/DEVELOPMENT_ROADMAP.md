# Development roadmap

**Steps 1–3 are complete locally. Neon activation and live external providers
are pending. Steps 4–15 are planned.** Numbers in parentheses
refer to the [feature checklist](FEATURE_CHECKLIST.md). The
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
Verified with 86 backend tests, 9 frontend unit tests and 8 Chrome E2E tests;
see the [Step 3 report](STEP_3_REPORT.md). Live Google, SMTP, Upstash and Neon
verification is pending credentials and explicit authorization.

### Step 4 — Personal workspace (6, 32–33)

Build the authenticated user dashboard, profile management and dark and
light modes. Start with useful empty states. Verify protected navigation,
preference persistence, keyboard access and mobile layouts.

### Step 5 — Accounts and transfers (12–13)

Support multiple financial accounts and atomic account transfers. Prove
balance conservation, rollback on failure and rejection of cross-owner
transfers. Exclude transfers from income and expense totals.

### Step 6 — Transaction ledger (7–11)

Deliver income management, expense management, transaction history,
transaction search and filtering, and custom categories. Validate decimal
amounts and account/category ownership. Reconcile edits and reversals with
balances and dashboard totals.

### Step 7 — Budgets and goals (14–16)

Add monthly budgets, budget alerts and savings goals. Verify period
boundaries, alert deduplication, progress calculations and category changes.

### Step 8 — Scheduled money and reminders (17–18, 31)

Add recurring transactions, bill reminders and notifications. Verify
time-zone handling, pause/resume, retry safety, uniqueness per scheduled
occurrence and private read/unread state.

### Step 9 — Financial analytics (19–20)

Build financial analytics and interactive charts for trends, categories and
cash flow. Provide keyboard-accessible data equivalents. Check that every
range agrees with the owner-scoped ledger, including periods with no data.

### Step 10 — Reports and data portability (21–23)

Provide PDF reports, Excel reports, and CSV import and export. Validate
private download access, safe spreadsheet cells, row-level import feedback,
duplicate handling and lossless decimal/date round trips.

### Step 11 — Consent-based AI and receipt processing (24–26, 29–30)

Add an AI financial assistant with Gemini, AI receipt scanning with OCR,
automatic expense categorization, personalized savings suggestions and AI
monthly summaries. Require informed consent before any external processing,
let the owner review suggestions and scanned values, and verify the opt-out
path sends no financial information.

### Step 12 — Predictive insights (27–28)

Use scikit-learn for expense prediction using machine learning and unusual
spending detection. Evaluate on held-out time periods, compare with simple
baselines, isolate each owner's history and explain uncertainty. Provide
useful behavior when history is insufficient.

### Step 13 — Platform administration (34–40)

Build the admin dashboard, user management, default category management,
platform analytics, announcements, audit logs and system settings. Verify
role boundaries, redaction and aggregate-only analytics. Platform admins
must never be able to inspect private transactions.

### Step 14 — Resilience and automation (41–43)

Implement Redis rate limiting via Upstash, expand automated testing across
services and browser workflows, and configure GitHub Actions. Require checks
for permissions, money invariants, concurrency, privacy, accessibility,
migrations, lint and builds. Exercise service failure and recovery.

### Step 15 — Vercel deployment (44)

Prepare Vercel deployment with independent frontend and backend builds,
environment-scoped secrets, explicit origins, migration controls and rollback
instructions. Validate preview routing, cold starts, health checks and
production smoke tests before release.
