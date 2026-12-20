# Architecture

## Step 3 runtime

FinTrack AI has two independently runnable processes. The browser and API
exchange liveness, authentication, profile and email-link state; financial
ledger routes remain internal until Step 4.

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
  Internal financial services → ownership queries → transaction / row locks
  Alembic CLI → direct connection → versioned DDL
```

Liveness is independent of database readiness. The local launcher starts a
private PostgreSQL cluster and applies migration head before serving. Google
is disabled without credentials; development mail is captured privately;
Upstash uses a memory fallback only in development and test. Financial
services are internal, with no public ledger routes, background schedules or
external AI requests. The welcome dashboard uses static whole-rupee strings
and normalized SVG coordinates; changing a time range selects artwork.

## Browser client

| Boundary | Responsibility |
| --- | --- |
| `src/main.jsx`, `App.jsx`, `routes/` | Browser history, query provider, error boundary, notifications, page titles, route fallbacks and focus management. |
| `components/layout`, `components/common` | Navigation, branded footer, connection state, native modal tour and shared fallbacks. |
| `components/dashboard` | Recharts curves and original SVG artwork for the labeled preview. No ledger queries. |
| `pages/`, `hooks/`, `services/`, `store/` | Page composition, query lifecycle, HTTP transport and shared UI state respectively. |
| `styles/`, `utils/`, `public/` | Tailwind 4 theme tokens and component CSS, display formatting and original SVG mark. |

- Vite uses the Tailwind CSS Vite plugin and CSS `@theme` tokens. DM Sans is
  served locally. Responsive grids and container queries scale the illustration.
- React Router serves public `/`, `/login`, `/register` and recovery pages,
  protected `/dashboard`, admin-only `/admin`, `/unauthorized`, and Google
  callback routes. `/sign-in` redirects to `/login`; unknown paths have a
  recovery link. Auth pages and the Framer Motion tour load on demand.
- React Hook Form and Zod provide local feedback; forms submit to the real API.
  Passwords are never persisted in browser storage and are cleared after use.
- Axios reads the public `VITE_API_BASE_URL` prefix, sends credentials and a
  CSRF header on mutations, and uses a 12-second default timeout. Private 401s
  share one refresh request, retry once, and clear Zustand plus React Query on
  failure. `navigator.locks` serializes browser rotations where available.
  `BroadcastChannel` synchronizes explicit logout across tabs.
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
| `app/models`, `repositories`, `services` | 22 typed mappings, locked token writes, audit events, ownership-scoped reads, Decimal calculations, transfers and mail/Google adapters. |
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
- The CORS allowlist is explicit, credentialed and limited to GET, POST, PATCH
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
the [field dictionary](DATABASE_SCHEMA.md) documents both revisions. Identity
is now supplied by verified sessions rather than an arbitrary payload. Rules
concerning reports, automation and external processing also apply to future
steps; see [authentication](AUTHENTICATION.md) and [security](SECURITY.md).

| Decision | Current and future enforcement |
| --- | --- |
| Money is exact | Use Python `Decimal` and PostgreSQL `NUMERIC(19,2)`. Reject excess fractional digits at input. Never use floating-point arithmetic for stored money. Future APIs should serialize amounts as decimal strings. |
| Currency is explicit | Default to `INR`, use `en-IN` grouping and the rupee sign (e.g. `₹1,23,456.78`). Preserve fixed-scale values through serialization. Apply currency-specific rounding only at a documented boundary. |
| Stable identifiers | Use UUID primary keys. A UUID is not proof of ownership. Never accept the acting owner from an untrusted payload. |
| Owner isolation | Scope every financial read, write, relation, aggregate, search, import, report, job and export to the authenticated owner. Check all referenced resources, including both accounts on a transfer. Test cross-user access denial. |
| Atomic transfers | Lock both owned accounts in UUID order and validate currency. One transfer row represents both legs. Roll back on failure. Exclude transfers from income, expenses, budget consumption and related analytics. |
| Idempotent recurrence | Derive a stable occurrence key from the owner, schedule and intended due occurrence. Enforce a unique constraint and record the occurrence and ledger entry in a single transaction. Retries and concurrent runs must not create duplicates. |
| Admin privacy | Never expose private transactions to platform admins, even via search, logs, announcements, diagnostics, reports or exports. Provide only operational metadata and privacy-preserving aggregate analytics. |
| AI consent | Never send financial data, receipts or derived details to external AI services without appropriate informed user consent for that purpose. Minimize and redact inputs, support withdrawal, and check consent again when running queued work. |

Psycopg 3 and Alembic are ready for Neon; remote setup is pending. Argon2id,
PyJWT, Upstash REST, SMTP and Google's authorization-code flow are implemented
with local/mocked verification. Gemini, receipt OCR, scikit-learn and report
writers remain future boundaries. See the [roadmap](DEVELOPMENT_ROADMAP.md).
