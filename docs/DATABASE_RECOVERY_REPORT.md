# Database Recovery Report

## Scope

Permanent repair for recurring FinTrack AI local database unavailability (`{"error":{"code":"http_error","message":"Database unavailable"}}`) before Step 8. No database reset, no migrations, no credential rotation, no QueueLess/Eventify changes.

## Confirmed root cause

The recurring failure was a combination of local-development configuration drift and brittle startup assumptions:

1. **Blank DB URLs after reboot/restart.** `backend/.env` had `DATABASE_URL` and `DIRECT_DATABASE_URL` blank (while `.env.save` preserved the same unrelated secrets). The backend was started with `python -m uvicorn main:app ...` and `Settings` loaded blank values, so SQLAlchemy had no configured runtime DSN and `/api/v1/health/database` returned HTTP 503 (`database disconnected`).
2. **Private cluster stopped after reboot.** The verified private cluster at `backend/.local-pg/data` (`fintrack_dev`, owner `fintrack_owner`, app role `fintrack_app`, Alembic `0008_planning_integrity`) was not running (`pg_ctl status` reported no server running). The previous manual recovery only restarted PostgreSQL and restored percent-encoded socket DSNs in `.env`; it did not make startup recover this state automatically.
3. **Brittle manual DSN/startup path.** The old launcher built a `pg_ctl -o ...` string with `shlex.quote()`. For a repo path containing a space (`Windows File`), this produced an invalid split option and `postgres` rejected it (`invalid argument: "File/1DI24CS087/FinTrack-AI/backend/.local-pg"`). Manual `.env` socket DSNs also required hand-encoding the space (`%20`), which is easy to lose.
4. **No safe local recovery in the running API.** The DB session/engine was created lazily from configured settings only; a stopped local cluster after startup produced redacted 503s until a human restarted services.

## Why the previous repair was insufficient

The previous repair restored the missing socket DSNs in `backend/.env` and restarted the existing private cluster. That proved the data was intact and unblocked Google OAuth, but it depended on manual `.env` edits and manual process restarts. After reboot or any later config drift, the same conditions returned: blank URLs + stopped private cluster + no idempotent launcher that could reconstruct the canonical local configuration.

## Permanent solution

### Canonical local configuration (`backend/app/db/local_cluster.py`)

- Validates the existing private cluster only (`backend/.local-pg`, `data/PG_VERSION`, `fintrack-initialized`, private mode/uid, no symlinked root/data, path-length guard).
- Builds runtime/owner SQLAlchemy URLs programmatically with `URL.create(... query={"host": <socket dir>})` and `render_as_string(hide_password=False)`. Spaces/special characters are encoded by SQLAlchemy; no hand-written DSN is required.
- Starts PostgreSQL by execing `postgres` directly with argv (no `pg_ctl -o` string splitting), socket-only (`-k <socket>`, `listen_addresses=`), UTC, terse logging.
- Reuses a running cluster; starts a stopped one; waits with bounded readiness checks.
- Verifies identity before accepting: `SELECT 1`, current database is `fintrack_dev`, current user is `fintrack_app` for runtime / `fintrack_owner` for migration checks, TCP listener disabled, socket directory matches, Alembic revision matches `0008_planning_integrity`.
- Refuses libpq override variables (`PGHOSTADDR`, `PGSERVICE`, `PGOPTIONS`, `PGSERVICEFILE`).
- `--init` can create a brand-new private cluster only when none exists; it never re-initializes or migrates an existing data directory.

### Development-only URL resolution (`backend/app/db/session.py`, `backend/app/main.py`)

- When `APP_ENV=development` and both DB URLs are blank, FinTrack resolves the canonical existing private-cluster socket URLs automatically.
- Explicit `DATABASE_URL`/`DIRECT_DATABASE_URL` values are preserved and never overridden.
- Production/staging/test do not auto-resolve local URLs; missing configuration fails safely (health DB returns HTTP 503, no local fallback).
- Runtime role remains `fintrack_app`; migration/owner role remains `fintrack_owner` and is used only for migration/preflight paths.
- `TEST_DATABASE_URL` remains unset for normal local development; the disposable test harness is unchanged.

### Idempotent startup (`backend/app/db/local.py`)

One command:

```bash
cd backend
python -m app.db.local
```

Behavior:
- Requires development mode and blank application DB URLs.
- Refuses libpq connection overrides.
- Ensures/verifies the existing private cluster (or initializes a new one only with `--init` when missing).
- Detects port 8001 conflicts; exits cleanly if FinTrack is already serving that port; otherwise asks to stop only your own service.
- Starts FastAPI/Uvicorn on `127.0.0.1:8001` without proxy headers/access log.
- Leaves the verified PostgreSQL cluster running on exit.

### Connection resilience

- Engine creation performs a bounded `SELECT 1` connectivity probe before use.
- A failed local connection setup triggers one bounded development-local recovery (ensure verified cluster, dispose stale engine, retry once).
- Failed sessions are rolled back by the session context.
- Financial write operations are not blindly replayed by the DB layer; only connection/engine setup is retried.
- Database errors remain redacted in logs/responses (`Database unavailable`, HTTP 503).

## Recovery procedure after reboot

1. From `backend/`: `python -m app.db.local` (add `--reload` only when needed).
2. From `frontend/`: `npm run dev`.
3. Verify:
   - `curl -fsS http://127.0.0.1:8001/api/v1/health`
   - `curl -fsS http://127.0.0.1:8001/api/v1/health/database`
4. If startup fails, run `python -m app.db.preflight --expected-database fintrack_dev` and inspect sanitized logs; do not manually edit `.env` DSNs for the local private cluster.

## Troubleshooting

- `Private local database is unavailable or failed verification`: check cluster exists at `backend/.local-pg`, permissions are private, libpq overrides are unset, and PostgreSQL 18 binaries are installed.
- `Port 8001 is in use by another process`: stop only your own FinTrack process; launcher will not kill unrelated services.
- `Local schema revision does not match`: follow the reviewed migration procedure in `docs/MIGRATIONS.md`; do not auto-migrate.
- HTTP 503 `Database unavailable`: confirm backend was started via `python -m app.db.local` in development, then check `/api/v1/health/database` and sanitized backend logs.

## Verification evidence (local)

- `python -m app.db.preflight --expected-database fintrack_dev` passed for runtime and direct routes (revision `0008_planning_integrity`).
- `python -m app.db.local` started/reused the private cluster and served `/api/v1/health/database` = 200.
- Simulated stopped-cluster startup: launcher restarted the existing private cluster and served health DB 200.
- Simulated unavailable cluster while API running: request path returned 503 (redacted) rather than crashing; launcher restart recovered.
- Existing data preserved (no reset/migration/init of existing cluster).
- Reboot persistence not manually verified in this run (requires user-approved reboot).

## Limitations

- Real laptop reboot persistence was not executed.
- Real Google sign-in/browser callback was not re-run in this session; only automated OAuth coverage and prior manual evidence were used.
- The private cluster remains local to this machine and is intentionally not a production/service-managed PostgreSQL deployment.
