# Local setup

Run these commands from the FinTrack-AI repository. The examples use Bash on
Linux. Quote the path because it contains a space:

```bash
cd "/home/vinay/Windows File/1DI24CS087/FinTrack-AI"
python3.12 --version
node --version
npm --version
```

Use Python 3.12 explicitly, even if `python3` points elsewhere. Step 1 was
verified with Python **3.12.16**, Node.js **22.23.4** and npm **10.9.9**.
The frontend's supported Node ranges are declared in `frontend/package.json`.
Use a current browser with CSS container queries and native `<dialog>` support.
The welcome page and liveness API need no PostgreSQL credentials. Authentication
and the financial workspace use a local development secret and a private local
PostgreSQL cluster; external Google, SMTP, Upstash and Neon credentials remain
optional until live verification. Full database tests require local PostgreSQL
15+ server tools. See [database setup](DATABASE_SETUP.md) for isolation and
Neon instructions. The Step 7 workspace expects `0008_planning_integrity`.
Use [migrations](MIGRATIONS.md) for existing databases. Install the pinned
backend requirements including ReportLab 5.1.3, Pillow and pypdf, and install
`fonts-dejavu-core` or `fonts-noto-core` on Linux for embedded PDF glyphs.
Local receipt
storage uses a private directory as described in [receipt storage](RECEIPT_STORAGE.md).

## First installation

Create the backend environment once per checkout. If `backend/.venv` already
exists, skip its creation. From the repository root:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
```

In a second terminal at the repository root:

```bash
cd frontend
npm ci
npm ls --depth=0
```

`npm ci` uses `package-lock.json`. Use `npm install --save-exact` when
intentionally changing a frontend dependency, and keep the lockfile with
the manifest. `backend/requirements.txt` is the **only runtime dependency
list** for pip and future hosting. `requirements-dev.txt` includes it and
adds test and lint tools. `pyproject.toml` holds tool configuration, and
`.python-version` identifies the target interpreter.

### Direct dependencies at initialization

| Area | Packages and versions |
| --- | --- |
| Browser runtime | `react` 19.3.1, `react-dom` 19.3.1, `react-is` 19.3.1, `react-router-dom` 7.18.8 |
| Data and state | `axios` 1.22.0, `@tanstack/react-query` 5.108.9, `zustand` 5.1.0 |
| UI | `lucide-react` 1.94.0, `recharts` 3.11.3, `framer-motion` 15.0.3, `react-hot-toast` 2.6.1, `@fontsource-variable/dm-sans` 5.3.1 |
| Forms | `react-hook-form` 7.94.0, `@hookform/resolvers` 7.0.24, `zod` 4.6.7 |
| Build | `vite` 8.4.4, `@vitejs/plugin-react` 6.3.1, `tailwindcss` and `@tailwindcss/vite` 4.3.5 |
| JS checks | `eslint` 10.17.0, `@eslint/js` 10.0.1, `globals` 17.15.0, `eslint-plugin-react-hooks` 7.1.1, `eslint-plugin-react-refresh` 0.5.8 |
| API | `fastapi` 0.168.3, `uvicorn` 0.58.0, `pydantic` 2.14.4, `pydantic-settings` 2.16.4, `python-json-logger` 4.2.0 |
| Persistence tooling | `SQLAlchemy` 2.1.10, `psycopg[binary]` 3.3.10, `alembic` 1.20.1 |
| Integration libraries | `PyJWT` 2.15.1, `argon2-cffi` 25.1.0, `python-multipart` 0.0.37, `httpx` 0.29.0 |
| Python checks | `pytest` 9.2.0, `ruff` 0.17.8 |

These versions describe the initial installation. Use the manifests and
`python -m pip list` to inspect a later environment.

## Environment

The application starts without local `.env` files. To override defaults, copy only the
relevant example without overwriting an existing file:

```bash
# Repository root
cp -n backend/.env.example backend/.env
cp -n frontend/.env.example frontend/.env
```

| Location | Variables | Behavior |
| --- | --- | --- |
| Frontend | `VITE_API_BASE_URL` | Public API prefix, default `http://localhost:8001/api/v1`. Axios appends `/health`. |
| Backend | `APP_NAME`, `APP_ENV`, `DEBUG` | Service name, environment (`development`, `test`, `staging`, `production`) and application log verbosity. |
| Backend | `FRONTEND_URL`, `CORS_ORIGINS` | Explicit browser origins. A JSON list overrides the default based on `FRONTEND_URL` and the development loopback origin. |
| Backend | `DATABASE_URL`, `DIRECT_DATABASE_URL` | Runtime/seed and direct migration endpoints; blank in development resolves to the canonical private local socket cluster. Production/staging require explicit URLs. |
| Backend | `TEST_DATABASE_URL` | Optional local provisioning database. Leave blank for an isolated temporary cluster. |
| Backend | `RECEIPT_STORAGE_BACKEND`, `RECEIPT_STORAGE_DIR` | `local` only; defaults to `backend/.receipts/` with private permissions. |
| Backend | `DB_NULL_POOL`, `DB_ECHO`, `DB_CONNECT_TIMEOUT` | Serverless pooling option, sanitized operation logging and connection timeout. |
| Backend | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_ISSUER`, `JWT_AUDIENCE` | Signing key and access-token claims. Generate a local key with `.venv/bin/python -m app.core.dev_secret` if blank; never print or commit it. |
| Backend | `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `REMEMBER_ME_EXPIRE_DAYS`, `COOKIE_SECURE`, `COOKIE_SAMESITE` | 15-minute access tokens, 7/30-day refresh lifetimes and HttpOnly cookie policy. |
| Backend | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GEMINI_API_KEY` | Google OAuth/OIDC and future opt-in AI access. Google is disabled until both credentials are set. |
| Backend | `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` | Shared rate limiting; both required outside development/test. |
| Backend | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME` | Verification and recovery mail; local development captures private `.eml` files instead. |
| Backend | `LOGIN_LIMIT`, `LOGIN_IP_LIMIT`, `REGISTER_IP_LIMIT`, `RECOVERY_LIMIT`, `RECOVERY_IP_LIMIT`, `REFRESH_LIMIT` | Rate-limit windows and `Retry-After` behavior. |
| Backend | `TRUSTED_PROXIES` | Exact addresses allowed to influence `X-Forwarded-For`; empty by default. |

Backend variables are loaded by Pydantic Settings from `backend/.env` or the
process environment. Process values take precedence. All `VITE_` values can
be read in the browser. Keep secrets on the backend and never commit `.env`
files or credentials. Restart the relevant server after changing its settings.

## Daily startup

**Terminal A**, from the repository root. Keep `DATABASE_URL` and
`DIRECT_DATABASE_URL` blank in `backend/.env`; the single launcher resolves
canonical local socket URLs, starts or reuses the verified private cluster and
serves the API:

```bash
cd backend
source .venv/bin/activate
python -m app.core.dev_secret   # only if JWT_SECRET_KEY is blank
python -m app.db.local
```

Add `--reload` for auto-reload. On a fresh checkout without a private cluster,
run `python -m app.db.local --init` once to create and migrate it; that command
never re-initializes an existing data directory. Do not copy DSNs into `.env`
for the local cluster — the path contains spaces and is encoded
programmatically. If an external database is intentionally configured, use
`python -m uvicorn main:app --host 127.0.0.1 --port 8001 --no-access-log --no-proxy-headers`
from `backend/` instead. Do not run both commands at once.

**Terminal B**, from the repository root:

```bash
cd frontend
npm run dev
```

Use `Ctrl+C` in each FinTrack terminal to stop that process. The frontend uses
strict port 5174. The backend uses port 8001. Leave ports 5173 and 8000 for
other projects.

| Local URL | Expected result |
| --- | --- |
| <http://localhost:5174/> | Welcome page; footer reports connection status |
| <http://localhost:5174/login> | Working sign-in form (`/sign-in` redirects here) |
| <http://localhost:5174/register> | Working registration form |
| <http://localhost:5174/forgot-password> | Password recovery request |
| <http://localhost:5174/dashboard> | Protected account screen; redirects to `/login` when signed out |
| <http://localhost:5174/admin> | Protected admin screen; non-admins go to `/unauthorized` |
| <http://localhost:8001/> | Health JSON |
| <http://localhost:8001/api/health> | Unversioned health JSON |
| <http://localhost:8001/api/v1/health> | Versioned health JSON |
| <http://localhost:8001/api/v1/health/database> | Database connectivity, 503 with redacted logs when unconfigured or unreachable |
| <http://localhost:8001/docs> | Swagger UI |
| <http://localhost:8001/openapi.json> | OpenAPI schema |

## Verification

The trusted [scheduler](FINANCIAL_MANAGEMENT.md#scheduled-money) is a separate
one-shot process. Run its processing tests only against disposable data.

From `backend/` with the environment activated:

```bash
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m pytest -v tests/test_budgets_goals.py
python -m pytest -v
python -m alembic heads
python -m alembic history
python -m tests.postgres
```

`--sql` generates SQL **offline**. `tests.postgres` verifies the migration
round trip and category seed inside a disposable PostgreSQL cluster.
API tests use an in-process HTTPX ASGI transport, independent of a running server.

From `frontend/`:

```bash
npm ls --depth=0
npm run lint
npm test
npm run build
npm run test:e2e -- e2e/step7.spec.js
npm run test:e2e
```

Browser tests provision their own temporary PostgreSQL cluster, seed all 30
defaults, capture mail and receipts in separate temporary directories and
serve Vite on port 5184 with an ephemeral API port. The first E2E command
runs Step 7 only; the second includes auth, finance, analytics and Steps 6–7.
See [testing](TESTING.md) and [deployment prerequisites](DEPLOYMENT.md).
For a production asset check, stop the FinTrack development frontend first,
then run `npm run preview` on the same port.

With both servers running:

```bash
curl -fsS http://localhost:8001/
curl -fsS http://localhost:8001/api/health
curl -i -H 'Origin: http://localhost:5174' http://localhost:8001/api/v1/health
curl -fsS http://localhost:8001/api/v1/health/database
```

Expect HTTP 200, `status: healthy`, `service: FinTrack AI API`, `version: 1.0.0`,
and `access-control-allow-origin: http://localhost:5174` for the browser origin.
Confirm `/docs` lists both `/api/v1/budgets` and `/api/v1/goals`. If they
are missing, check the schema head and restart just the FinTrack launcher
after the [reviewed upgrade](MIGRATIONS.md#existing-private-cluster).
In a browser, follow the skip link, navigate by keyboard, close the tour with
Escape, and check the chart controls, mobile menu and footer. Register with a
15-character-or-longer passphrase, open the newest message in
`backend/.mail/`, verify the address, sign in, reload to restore the memory
session and confirm `/admin` is denied for a normal user. From the repository
root run `git status --short` and `git diff --check`.

## Troubleshooting

- **Backend unavailable:** check the versioned URL above. If
  `/api/v1/health/database` returns 503, restart `python -m app.db.local`, which
  verifies and restarts the private cluster without manual DSNs. Confirm the
  frontend base URL ends in `/api/v1` and select **Retry** in the footer.
- **CORS blocked:** use an exact origin including the port, e.g.
  `CORS_ORIGINS=["http://localhost:5174","http://127.0.0.1:5174"]`.
  A path, wildcard or credentials are invalid.
- **Address in use:** identify the owner of 5174 or 8001. Reuse the matching
  FinTrack service if running. Do not stop unrelated processes.
- **Wrong interpreter:** `python -V` should report 3.12 inside the activated
  environment. Activate `backend/.venv`, not a global installation.
- **Local launcher refuses to start:** it requires development mode and blank
  `DATABASE_URL`/`DIRECT_DATABASE_URL`, an initialized private cluster and no
  libpq overrides (`PGHOSTADDR`, `PGSERVICE`, `PGOPTIONS`, `PGSERVICEFILE`). Use
  the explicit Uvicorn command only when an external target was intentionally
  configured. If port 8001 belongs to another process, stop only your own
  FinTrack service before retrying.
- **Google button disabled:** expected until `GOOGLE_CLIENT_ID` and
  `GOOGLE_CLIENT_SECRET` are set; `/api/v1/auth/config` reports this state.
- **No verification email:** with no SMTP host, inspect `backend/.mail/` after
  registration or a reset request. Nothing is sent externally.
