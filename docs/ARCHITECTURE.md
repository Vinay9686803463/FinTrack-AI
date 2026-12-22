# Architecture

## Workspace runtime

FinTrack AI has two independently runnable processes. The browser and API
exchange liveness, authentication, profile and email-link state. The protected
workspace uses the [finance API](API_REFERENCE.md#financial-workspace).

```text
Browser: http://localhost:5174
  React Router → welcome / login / register / recovery / protected / admin
  Zustand (memory access token) → Axios → Bearer + CSRF + credentials
  Footer → TanStack Query → Axios → GET /api/v1/health
                                        │
                                        ▼
FastAPI: http://localhost:8001
  request ID & redacted errors → CORS/CSRF → v1 router → Pydantic responses
  /auth/* → Argon2id, JWT, rotating cookies, SMTP/Google/Upstash adapters
  /users/me → verified owner → lazy SQLAlchemy → Psycopg 3 → PostgreSQL
  /accounts, /categories, /transactions, /transfers, /finance → owner-scoped ledger
  /analytics/* → owner-scoped aggregates (Decimal SQL, comparisons, trends)
  /budgets, /goals → limits, history, thresholds and savings allocations
  /notifications → owner inbox, preferences and on-demand reminder checks
  /transactions/{id}/receipts, /receipts/* → owner checks → private storage
  Alembic CLI → direct connection → versioned DDL
```

Liveness is independent of database readiness. The local launcher starts a
private PostgreSQL cluster and migrates it on first initialization. Google
is disabled without credentials; development mail is captured privately;
Upstash uses a memory fallback only in development and test. The protected
dashboard and analytics use live owner-scoped aggregates. The public welcome illustration uses static whole-rupee strings
and normalized SVG coordinates; changing a time range selects artwork.

## Browser client

| Boundary | Responsibility |
| --- | --- |
| `src/main.jsx`, `App.jsx`, `routes/` | Browser history, query provider, error boundary, notifications, page titles, route fallbacks and focus management. |
| `components/layout`, `components/common` | Navigation, branded footer, connection state, native modal tour and shared fallbacks. |
| `components/dashboard` | Recharts curves and original SVG artwork for the public preview. |
| `pages/dashboard`, `analytics`, `accounts`, `transactions`, `categories`, `transfers` | Authenticated pages, URL-backed analytics filters, query states, server-side history controls and private receipt actions. |
| `pages/budgets`, `pages/goals`, `components/planning` | Planning forms, summaries, detail views, progress, charts and accessible data tables. |
| `pages/`, `hooks/`, `services/`, `store/` | Page composition, query lifecycle, HTTP transport and shared UI state respectively. |
| `styles/`, `utils/`, `public/` | Tailwind 4 theme tokens and component CSS, display formatting and original SVG mark. |

- Vite uses the Tailwind CSS Vite plugin and CSS `@theme` tokens. DM Sans is
  served locally. Responsive grids and container queries scale the illustration.
- React Router serves public `/`, `/login`, `/register` and recovery pages,
  the [protected workspace](FINANCIAL_MANAGEMENT.md), admin-only `/admin`, `/unauthorized`, and Google
  callback routes. `/sign-in` redirects to `/login`; unknown paths have a
  recovery link. Auth pages and the Framer Motion tour load on demand.
- React Hook Form and Zod validate auth forms. Financial forms use native
  controls, decimal strings and explicit writable fields.
  Passwords are never persisted in browser storage and are cleared after use.
- Axios reads the public `VITE_API_BASE_URL` prefix, sends credentials and a
  CSRF header on mutations, and uses a 12-second default timeout. Private 401s
  share one refresh request, retry once, and clear Zustand plus React Query on
  failure. `navigator.locks` serializes browser rotations where available.
  `BroadcastChannel` synchronizes explicit logout across tabs. A change in
  the cookie owner prevents replay of a private request.
- `useFinanceQuery` prefixes query keys with the owner ID. `useFinanceMutation`
  guards submissions and invalidates the owner's queries after successful writes.
  Transaction, transfer and goal contribution drafts reuse a request key for unchanged retries.
  Receipt previews use temporary object URLs, revoked on close or unmount.
- TanStack Query forwards cancellation to the footer health probe. Zustand
  holds the memory-only session and UI state; `ProtectedRoute` rechecks
  `/auth/me` every five minutes and on visibility changes. Connectivity
  failure does not block public navigation.
- Keyboard access includes a skip link, visible focus, a dismissible menu,
  labeled form fields, native controls, reduced motion and dialog focus return.

The empty domain folders reserve places for later work. A folder is not a
shipped feature.

## API boundary

`backend/main.py` exports `app` from `app/main.py`. The factory accepts a
settings object for tests. Lifespan logs startup and shutdown; importing the
application does not start workers, run migrations or contact providers.

| Package | Responsibility |
| --- | --- |
| `app/api/v1/endpoints`, `app/api/v1/router.py` | Versioned FastAPI endpoints and routing. Keep handlers thin. |
| `app/api/dependencies.py` | CSRF, bearer identity, active/verified-user and admin role dependencies. |
| `app/schemas`, `app/core` | Public Pydantic contracts, settings, Argon2id/JWT helpers, rate limiting, logging and exception redaction. |
| `app/middleware` | Request IDs, security headers, method, route template, status, elapsed time and redacted 500s. |
| `app/db`, `alembic/` | Lazy SQLAlchemy sessions, local cluster launcher, seed, admin promotion, preflight and versioned schema. |
| `app/models`, `repositories`, `services` | 33 typed mappings, locked writes, audit events, ownership-scoped reads, Decimal calculations, workflows, transfers, planning and mail/Google adapters. |
| `app/scheduler.py` | Explicit trusted worker, separate from ASGI processes. Locks each eligible owner; no public all-user trigger. |
| `app/ai`, `ml`, `tasks`, `utils` | Reserved for consent-aware integrations, local models, scheduled work and shared helpers. |

### Contract and operations

`GET /`, `GET /api/health` and `GET /api/v1/health` share the typed response:

```json
{"status":"healthy","service":"FinTrack AI API","version":"1.0.0"}
```

This establishes **liveness**, not database readiness. The application release
version and URL contract version are independent. Keep clients on `/api/v1`;
breaking contract changes require a new version. Swagger is at `/docs` and
the machine-readable contract is at `/openapi.json`.

- Pydantic Settings reads backend-only configuration. Optional integrations
  have no required credentials during initialization. Represent secrets with
  `SecretStr`; never serialize settings to the browser.
- The CORS allowlist is explicit, credentialed and limited to GET, POST, PUT, PATCH
  and DELETE. The default development origins are `http://localhost:5174` and
  `http://127.0.0.1:5174`. Mutations additionally require an exact `Origin` and
  `X-FinTrack-CSRF: 1`; CORS does not grant resource access.
- FastAPI validates typed requests. Errors use `error.code` and
  `error.message`. HTTP errors retain protocol headers; 422 responses identify
  field locations and types without returning the submitted values. Unexpected
  errors return a generic 500 message.
- `X-Request-ID` correlates responses with structured JSON application logs.
  Record only method, route template, duration, status and error type as
  applicable. Exclude secrets, raw URLs, payloads and private finance data.
  Local startup disables redundant Uvicorn access logs.
- `requirements.txt` is the runtime source for future Vercel packaging;
  `pyproject.toml` reads it dynamically. Deployment must treat frontend and
  backend environment scopes separately. Production requires HTTPS, secure
  cookies, a strong signing key, SMTP and Upstash configuration.

## Financial data decisions

The [database architecture](DATABASE.md) describes current enforcement and
the [field dictionary](DATABASE_SCHEMA.md) documents the eight revisions through
`0008_planning_integrity`. Identity
is now supplied by verified sessions rather than an arbitrary payload. Rules
concerning reports, automation and external processing also apply to future
steps; see [authentication](AUTHENTICATION.md) and [security](SECURITY.md).

| Decision | Current and future enforcement |
| --- | --- |
| Money is exact | Use Python `Decimal` and PostgreSQL `NUMERIC(19,2)`. Reject excess fractional digits at input. Responses serialize money as fixed-scale decimal strings. |
| Ledger integrity | Exclude voided entries from live balances and aggregates. Count transfers only in balances. Debt is negative; only a credit card can spend against its limit. See [calculations](FINANCIAL_CALCULATIONS.md). |
| Private files | PostgreSQL holds metadata and generated keys. Local storage is private and development-only; see [receipt storage](RECEIPT_STORAGE.md). |
| Currency is explicit | Default to `INR`, use `en-IN` grouping and the rupee sign (e.g. `₹1,23,456.78`). Preserve fixed-scale values through serialization. Apply currency-specific rounding only at a documented boundary. |
| Stable identifiers | Use UUID primary keys. A UUID is not proof of ownership. Never accept the acting owner from an untrusted payload. |
| Owner isolation | Scope every financial read, write, relation, aggregate, search, import, report, job and export to the authenticated owner. Check all referenced resources, including both accounts on a transfer. Test cross-user access denial. |
| Atomic transfers | Lock both owned accounts in UUID order and validate currency. One transfer row represents both legs. Roll back on failure. Exclude transfers from income, expenses, budget consumption and related analytics. |
| Idempotent recurrence | Derive a stable occurrence key from the owner, schedule and intended due occurrence. Enforce a unique constraint and record the occurrence and ledger entry in a single transaction. Retries and concurrent runs must not create duplicates. |
| Admin privacy | Never expose private transactions to platform admins, even via search, logs, announcements, diagnostics, reports or exports. Provide only operational metadata and privacy-preserving aggregate analytics. |
| AI consent | Never send financial data, receipts or derived details to external AI services without appropriate informed user consent for that purpose. Minimize and redact inputs, support withdrawal, and check consent again when running queued work. |

### Budget and goal planning

The verified `/budgets` and `/goals` API routers call `budget_service` and
`goal_service` in the request transaction. Budgets read the existing ledger
by owner, account currency, category and inclusive dates. A grouped query
computes spending independently of threshold and allocation rows. Only an
explicit rollover closes a period; dashboard and analytics reads are passive.
Goal totals and estimates come from signed contribution aggregates. Window
counts cover all non-archived goals before limiting the active preview. A
grouped read buckets deposits and withdrawals by month and retains an older
bucket for lifetime savings. No planning operation calls a ledger posting service.

The React routes share `usePlanning` for owner-keyed lists, UUID detail links,
archived records and currency summaries. `PlanningOverview` uses those same
summaries on the dashboard and analytics. Both reuse the selected budget's
comparison, the overall budget's splits and the bell's four-item unread
preview. A detail link does not fetch a hidden list. Account, date and category filters
on a historical report do not change the active plan window. Recharts uses
numeric coordinates; tooltips and table alternatives retain decimal strings.
The notification bell and inbox construct internal links from known entity
types and encoded IDs. See [API contracts](API_REFERENCE.md#budgets-and-savings-goals).

### Transaction workflows

`WorkspaceLayout` loads the private navigation and inbox. Lazy routes use the
same owner-keyed TanStack Query cache as the ledger. `useWorkflow` passes the
query abort signal to Axios. After a successful write, `useFinanceMutation`
cancels stale reads before refreshing active owner queries. Logout clears the
cache. The local generation guard also covers downloads and duplicate prompts.

The plan, subscription and bill services validate account currency and category
scope before storing a plan and again before payment. They call the ledger
services inside the caller's transaction. `app.scheduler` reuses those paths;
an occurrence savepoint separates expected financial failures from the
failure record. `reminders` writes batches using PostgreSQL conflict handling.
No dashboard read creates a payment. The dashboard reads `/upcoming` and
`/subscriptions/summary` separately from Step 5 actuals.

`imports` parses the bounded upload and stores normalized drafts in a private
preview. Confirmation locks the batch and owner, checks duplicates again,
then uses the finance service's shared validation, locked opening balances,
file-order deltas and batched ledger/audit inserts. No raw files or report
artifacts are served from static storage. Downloads use a repeatable-read
snapshot; CSV calls the filtered activity query and PDF also uses `Report`.

Psycopg 3 and Alembic are ready for Neon; remote setup is pending. Argon2id,
PyJWT, Upstash REST, SMTP and Google's authorization-code flow are implemented
with local/mocked verification. Gemini, receipt OCR, scikit-learn and report
writers remain future boundaries. See the [roadmap](DEVELOPMENT_ROADMAP.md).
