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
The welcome page and liveness API need no PostgreSQL credentials. Full
database tests require local PostgreSQL 15+ server tools. See
[database setup](DATABASE_SETUP.md) for isolation and Neon instructions.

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
| Backend | `DATABASE_URL`, `DIRECT_DATABASE_URL` | Runtime/seed and direct migration endpoints; blank keeps local startup independent of PostgreSQL. |
| Backend | `TEST_DATABASE_URL` | Optional local provisioning database. Leave blank for an isolated temporary cluster. |
| Backend | `DB_NULL_POOL`, `DB_ECHO`, `DB_CONNECT_TIMEOUT` | Serverless pooling option, sanitized operation logging and connection timeout. |
| Backend | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | Future authentication settings. No token is issued in Step 1. |
| Backend | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GEMINI_API_KEY` | Future Google OAuth and opt-in AI access. |
| Backend | `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` | Future distributed rate limiting. |
| Backend | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Future verification and password reset mail. |

Backend variables are loaded by Pydantic Settings from `backend/.env` or the
process environment. Process values take precedence. All `VITE_` values can
be read in the browser. Keep secrets on the backend and never commit `.env`
files or credentials. Restart the relevant server after changing its settings.

## Daily startup

**Terminal A**, from the repository root:

```bash
cd backend
source .venv/bin/activate
python -m uvicorn main:app --host 127.0.0.1 --port 8001 --reload --no-access-log
```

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
| <http://localhost:5174/sign-in> | Sign-in layout, also reachable via `/login` |
| <http://localhost:5174/register> | Registration layout |
| <http://localhost:8001/> | Health JSON |
| <http://localhost:8001/api/health> | Unversioned health JSON |
| <http://localhost:8001/api/v1/health> | Versioned health JSON |
| <http://localhost:8001/api/v1/health/database> | Database connectivity, 503 when unconfigured |
| <http://localhost:8001/docs> | Swagger UI |
| <http://localhost:8001/openapi.json> | OpenAPI schema |

## Verification

From `backend/` with the environment activated:

```bash
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m pytest -v
python -m alembic upgrade head --sql
python -m tests.postgres
```

`--sql` generates SQL **offline**. `tests.postgres` verifies the migration
round trip and category seed inside a disposable PostgreSQL cluster.
API tests use an in-process HTTPX ASGI transport, independent of a running server.

From `frontend/`:

```bash
npm run lint
npm run build
```

For a production asset check, stop the FinTrack development frontend first,
then run `npm run preview` on the same port.

With both servers running:

```bash
curl -fsS http://localhost:8001/
curl -fsS http://localhost:8001/api/health
curl -i -H 'Origin: http://localhost:5174' http://localhost:8001/api/v1/health
```

Expect HTTP 200, `status: healthy`, `service: FinTrack AI API`, `version: 1.0.0`,
and `access-control-allow-origin: http://localhost:5174` for the browser origin.
In a browser, follow the skip link, navigate by keyboard, close the tour with
Escape, and check the chart controls, mobile menu and footer. The preview
forms must not send requests. From the repository root run `git status --short`
and `git diff --check`.

## Troubleshooting

- **Backend unavailable:** check the versioned URL above. Confirm the frontend
  base URL ends in `/api/v1` and select **Retry** in the footer.
- **CORS blocked:** use an exact origin including the port, e.g.
  `CORS_ORIGINS=["http://localhost:5174","http://127.0.0.1:5174"]`.
  A path, wildcard or credentials are invalid.
- **Address in use:** identify the owner of 5174 or 8001. Reuse the matching
  FinTrack service if running. Do not stop unrelated processes.
- **Wrong interpreter:** `python -V` should report 3.12 inside the activated
  environment. Activate `backend/.venv`, not a global installation.
