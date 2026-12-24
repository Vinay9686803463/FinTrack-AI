# PostgreSQL and Neon setup

## Local verification without credentials

Use Python 3.12 and PostgreSQL **15+** server tools (`pg_config`, `initdb`,
`pg_ctl`, `postgres`) installed for the same major version. Run as an ordinary
OS user. No system database service or Docker container is needed.

```bash
cd "/home/vinay/Windows File/1DI24CS087/FinTrack-AI/backend"
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
pg_config --version
python -m pytest -v tests/test_budgets_goals.py
python -m pytest -v
python -m tests.postgres
```

With `TEST_DATABASE_URL` blank, the test harness initializes a short-lived
cluster in a private directory, listens only on a Unix socket and removes it
afterward. Each database name is a new `fintrack_test_` prefix plus a random
UUID. Tests inject a connection into Alembic rather than following a runtime
URL. Ordinary cases roll back; committing and concurrent cases receive fresh
databases. The CLI verification always uses a separate private cluster.
If server tools are missing, Pytest reports PostgreSQL cases as skipped;
the CLI requires the tools. SQLite is not a substitute.

Alternatively `TEST_DATABASE_URL` may point at a dedicated **local**
provisioning database named `fintrack_test` on `127.0.0.1` or `::1`, without
URL query parameters. Its local role needs `CREATEDB`. This database only
provisions fresh randomly named databases. Its name must differ from those
of the application and direct database. External hosts, connection overrides
and non-loopback server addresses are rejected. Unset `PGSERVICE`, `PGHOSTADDR`
and `PGOPTIONS` before testing. Never configure a tunnel, Neon, a shared
database or an application database as a test server.

## Persistent local development database

For local development, leave `DATABASE_URL` and `DIRECT_DATABASE_URL` blank in
`backend/.env` and run one command from `backend/`:

```bash
python -m app.db.local           # add --reload for auto-reload
```

The launcher resolves the canonical URLs for the existing socket-only
PostgreSQL 18 cluster in the ignored `backend/.local-pg/` directory (mode
0600/0700, UTC, trust local only, external TCP disabled). It starts the cluster
if it is stopped, reuses it if already running, waits with a bounded readiness
check for `SELECT 1`, and verifies the database name (`fintrack_dev`), owner
(`fintrack_owner`), runtime role (`fintrack_app`), socket directory, disabled TCP
listener and Alembic revision (`0008_planning_integrity`) before accepting
connections. Socket paths containing spaces are encoded programmatically via
SQLAlchemy `URL.create` — no hand-written percent-encoded DSNs in `.env`, and
no `pg_ctl -o` string splitting. The socket path never appears in logs.

If no cluster exists yet, run `python -m app.db.local --init` once: it creates
a brand-new private cluster, creates `fintrack_dev` and the `fintrack_app`
runtime role, applies migrations through `0008_planning_integrity` as
`fintrack_owner`, grants runtime privileges and seeds default categories once.
It refuses to re-initialize an existing directory. Restarts preserve all data.
Existing clusters with a different schema revision require the
[authorized upgrade procedure](MIGRATIONS.md#existing-private-cluster), never
an automatic migration on startup.

The same canonical resolution runs when the ASGI app is created with
`APP_ENV=development` and blank database URLs (for example with plain
`uvicorn main:app`). Explicit URLs are never overridden. Resolution is strictly
development-only: `staging`, `production` and `test` require configured
database settings and fail safely with HTTP 503 on `/api/v1/health/database`
when none are present. If the private cluster stops while the API is running,
the next database request triggers one bounded local recovery; when recovery is
not possible the API returns HTTP 503 with a redacted log instead of exposing
driver errors or silently switching to another PostgreSQL instance.

The launcher requires `APP_ENV=development` and blank `DATABASE_URL` and
`DIRECT_DATABASE_URL`. If those URLs are configured, use the explicit Uvicorn
command from [setup](SETUP.md) against that intended target instead. The
launcher also refuses libpq override variables (`PGHOSTADDR`, `PGSERVICE`,
`PGOPTIONS`, `PGSERVICEFILE`), non-private local paths and conflicting users
of port 8001. It exits cleanly if FinTrack AI is already serving that port;
otherwise it asks you to stop only your own service.

## Backend environment

Values come from `backend/.env` or the process environment (higher priority).
Blank URL values mean unconfigured. No database setting belongs in Vite.

| Setting | Default | Meaning |
| --- | --- | --- |
| `APP_ENV` | `development` | `development`, `test`, `staging` or `production`; not a switch authorizing schema changes. |
| `DEBUG` | `false` | Application log verbosity. |
| `DATABASE_URL` | blank | Runtime and category seed connection; in development, blank resolves to the canonical private local `fintrack_app` socket URL; use the Neon pooled endpoint when configured. |
| `DIRECT_DATABASE_URL` | blank | Direct Alembic connection; in development, blank resolves to the canonical private local `fintrack_owner` socket URL. With configured URLs it falls back to a non-pooler runtime endpoint. |
| `TEST_DATABASE_URL` | blank | Optional local provisioning target for Pytest only. |
| `DB_NULL_POOL` | `true` | Close connections on return. `false` enables a process pool with pre-ping. |
| `DB_ECHO` | `false` | Log only operation names, never SQL text or values. |
| `DB_CONNECT_TIMEOUT` | `5` | Connection timeout in seconds (2–60); also bounds persistent pool checkout. |

The API starts without PostgreSQL. `GET /api/v1/health/database` then
returns HTTP 503 while liveness and the welcome page continue to work.

## Neon handoff (pending)

1. In the Neon console, identify a dedicated **FinTrack AI** project, branch,
   database and role. Check the project and branch explicitly; two projects
   can have identical database names. Use PostgreSQL 15 or newer.
2. Obtain the pooled and direct connection strings for the same target.
   Acceptable schemes are `postgresql://` and `postgresql+psycopg://`.
   Preserve percent-encoded credentials, `sslmode=require` or stronger and
   the provided `channel_binding` parameter. The migration role needs DDL
   permissions; runtime and seed operations need the appropriate table grants.
3. In the activated backend terminal, enter URLs privately via Bash. The
   values stay in that shell and are not written to source or command history.
   Set the expected database name to the confirmed name, e.g. `fintrack_ai`.

```bash
read -rsp "Neon pooled connection: " DATABASE_URL
printf '\n'
read -rsp "Neon direct connection: " DIRECT_DATABASE_URL
printf '\n'
export DATABASE_URL DIRECT_DATABASE_URL
read -rp "Confirmed FinTrack database name: " FINTRACK_DB_NAME
python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
```

The preflight uses read-only transactions for both routes. It checks the
database name and reports the PostgreSQL version number, non-system table
count and Alembic status. It cannot certify the Neon project identity.
If either route fails, the targets disagree, tables exist, or a revision is
present, stop and preserve the existing state. Do not stamp, reset or seed.

4. Only after explicit authorization for that confirmed new, empty remote
   target, use the [initial migration procedure](MIGRATIONS.md#authorized-initial-setup).
   No remote action is needed to run local tests.
5. To use the connection in development, start the backend from the same
   configured environment. Stop only your own prior FinTrack API instance
   if 8001 is in use. The browser continues to use port 5174.

```bash
python -m uvicorn main:app --host 127.0.0.1 --port 8001 --reload --no-access-log
```

From a second terminal:

```bash
curl -i http://localhost:8001/api/v1/health/database
curl -fsS http://localhost:8001/api/v1/health
```

Expect HTTP 200 and `{"status":"healthy","database":"connected"}` from the
database probe after successful configuration. A connection-only probe is
not evidence of a migrated schema. Remove temporary shell values when done:

```bash
unset DATABASE_URL DIRECT_DATABASE_URL FINTRACK_DB_NAME
```
