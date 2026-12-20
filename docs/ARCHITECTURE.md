# Architecture

## Step 1 runtime

FinTrack AI has two independently runnable processes. The only data exchanged
between them is a liveness response.

```text
Browser: http://localhost:5174
  React Router → welcome / sign-in / registration
  Footer → TanStack Query → Axios → GET /api/v1/health
                                        │
                                        ▼
FastAPI: http://localhost:8001
  request ID & logging → CORS → v1 router → Pydantic health response
```

Neither process opens a database connection. There are no financial records,
accounts, credentials, applied migrations, cloud dependencies or AI requests.
The dashboard uses static whole-rupee strings and normalized SVG drawing
coordinates. Changing a time range selects artwork. Nothing is saved.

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
- React Router serves `/`, `/sign-in` and `/register`; `/login` redirects to
  `/sign-in`. Unknown paths have a recovery link. Authentication layouts and
  the Framer Motion tour are loaded on demand.
- React Hook Form and Zod provide local form feedback. Submission is disabled;
  the forms do not transmit, persist or log input.
- Axios reads the public `VITE_API_BASE_URL` prefix and uses a five-second
  timeout. TanStack Query forwards cancellation, retries once, marks data stale
  after 30 seconds and rechecks every minute while active. The footer announces
  loading, success and failure, with manual retry and React Hot Toast feedback.
  Connectivity failure does not block navigation.
- Keep server data in the query cache. Zustand manages shared UI state such
  as the tour. The chart controls use local component state.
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
| `app/schemas`, `app/core` | Public Pydantic contracts, settings, logging and exception responses. |
| `app/middleware` | Request IDs, method, route template, status and elapsed time. |
| `app/db`, `alembic/` | SQLAlchemy 2 metadata and migration environment. Offline mode needs only the PostgreSQL dialect. |
| `app/models`, `repositories`, `services` | Reserved for persistent mappings, ownership-scoped queries and transactional business rules. |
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
- The CORS allowlist is explicit and limited to GET for this surface. The
  default development origins are `http://localhost:5174` and
  `http://127.0.0.1:5174`. CORS does not grant resource access.
- FastAPI validates typed requests. Errors use `error.code` and
  `error.message`. HTTP errors retain protocol headers; 422 responses identify
  field locations and types without returning the submitted values. Unexpected
  errors return a generic 500 message.
- `X-Request-ID` correlates responses with structured JSON application logs.
  Record only method, route template, duration, status and error type as
  applicable. Exclude secrets, raw URLs, payloads and private finance data.
  Local startup disables redundant Uvicorn access logs.
- `requirements.txt` is the runtime source for future Vercel packaging.
  Deployment must treat frontend and backend environment scopes separately.
  Dependencies that need infrastructure are configured only at their roadmap step.

## Financial data decisions for future steps

These are design constraints, not an implemented schema.

| Decision | Enforcement plan |
| --- | --- |
| Money is exact | Use Python `Decimal` constructed from validated decimal strings and PostgreSQL `NUMERIC` with explicit precision and scale. Reject excess fractional digits at input. Never use floating-point arithmetic for stored money. Return amounts as decimal strings in JSON. |
| Currency is explicit | Default to `INR`, use `en-IN` grouping and the rupee sign (e.g. `₹1,23,456.78`). Preserve fixed-scale values through serialization. Apply currency-specific rounding only at a documented boundary. |
| Stable identifiers | Use UUID primary keys. A UUID is not proof of ownership. Never accept the acting owner from an untrusted payload. |
| Owner isolation | Scope every financial read, write, relation, aggregate, search, import, report, job and export to the authenticated owner. Check all referenced resources, including both accounts on a transfer. Test cross-user access denial. |
| Atomic transfers | Validate both accounts and currency, lock in a deterministic order and commit the linked debit and credit in one database transaction. Roll back both on any failure. Exclude transfers from income and expenses, budget consumption and related analytics. |
| Idempotent recurrence | Derive a stable occurrence key from the owner, schedule and intended due occurrence. Enforce a unique constraint and record the occurrence and ledger entry in a single transaction. Retries and concurrent runs must not create duplicates. |
| Admin privacy | Never expose private transactions to platform admins, even via search, logs, announcements, diagnostics, reports or exports. Provide only operational metadata and privacy-preserving aggregate analytics. |
| AI consent | Never send financial data, receipts or derived details to external AI services without appropriate informed user consent for that purpose. Minimize and redact inputs, support withdrawal, and check consent again when running queued work. |

Future integration boundaries include Neon PostgreSQL via Psycopg 3, Google
OAuth, Argon2 password hashing, PyJWT, SMTP, Gemini, receipt OCR, scikit-learn,
Upstash Redis and report writers. Each requires separate verification before
enablement. See the [roadmap](DEVELOPMENT_ROADMAP.md).
