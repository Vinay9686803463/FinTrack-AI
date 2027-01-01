# Neon PostgreSQL setup

This guide prepares the managed PostgreSQL target for FinTrack AI. **No Neon
project, branch, role, migration, seed, or backup was created or changed by the
local Step 10 work.** Complete the dashboard steps and the explicitly
authorized migration window manually.

## Architecture and connection strings

FinTrack keeps two database routes:

- **Runtime (`DATABASE_URL`)**: use the Neon **pooled** endpoint (host contains
  `-pooler.`), normally with `sslmode=require` (or stronger). It is used by the
  API, scheduler, seed and ordinary requests.
- **Migrations (`DIRECT_DATABASE_URL`)**: use the **direct** endpoint (no
  `-pooler.` in the host) for Alembic DDL, backups and preflight. The
  application rejects a pooled URL as the direct migration URL.

The local Unix-socket PostgreSQL cluster remains supported in development when
both URLs are blank and `APP_ENV=development`. Production never silently
connects to a local host or falls back to the development cluster. In deployed
environments, `Settings` rejects localhost/socket database hosts, missing
passwords or TLS, placeholder passwords, and pooled migration URLs.

`backend/app/db/session.py` adds `sslmode=require` for non-local hosts when TLS
is not specified, rejects `sslmode=disable` in production validation, sets a
bounded `connect_timeout`, disables prepared-statement caching for pooled
connections, and uses `NullPool` when `DB_NULL_POOL=true` (the serverless/Vercel
default).

## 1. Create the Neon target (manual)

1. Sign in to the Neon console and create or select a dedicated **FinTrack AI**
   project. Confirm the project and branch explicitly; similarly named
   projects/databases are easy to confuse.
2. Use PostgreSQL 15 or newer. Create a dedicated database (for example
   `fintrack`) and separate roles if you want least-privilege runtime access:
   - a migration/owner role with DDL rights for Alembic;
   - a runtime role with only the required table/sequence grants (no schema
     creation or Alembic bookkeeping writes).
   Keep credentials in a password manager or secret manager.
3. Copy the pooled connection string for the runtime role and the direct
   connection string for the migration role from **Connect** in the Neon
   dashboard. Keep `sslmode=require` (or `verify-full`) and any Neon-provided
   `channel_binding` parameter. Never paste either into Git, chat, shell
   history, or a public issue.
4. Enable/confirm point-in-time recovery or a branch/backup strategy appropriate
   for the project before any migration. Record the project, branch, database,
   current Alembic revision and timestamp in the release log.

## 2. Preflight from a terminal

Use an activated backend environment and enter URLs privately (not as command
arguments):

```bash
cd backend
read -rsp "Neon pooled runtime URL: " DATABASE_URL
printf '\n'
read -rsp "Neon direct migration URL: " DIRECT_DATABASE_URL
printf '\n'
export DATABASE_URL DIRECT_DATABASE_URL
read -rp "Confirmed Neon database name: " FINTRACK_DB_NAME
.venv/bin/python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
```

Preflight runs read-only transactions for both routes and prints only the
database name match, PostgreSQL version/tables/revision state. Stop if either
route fails, the targets disagree, tables unexpectedly exist, or an unexpected
revision is present. Do not stamp, reset, truncate, or seed an unknown target.

### Diagnosing login SQLSTATE 42P01

Match the response's `X-Request-ID` to `http.unexpected_error.request_id`.
Password login locks `users` first. Rejected credentials write `audit_logs`;
successful logins update `users` and insert into `audit_logs` and `refresh_tokens`
in one transaction. `user_settings` is not queried by password login. A healthy
readiness probe only confirms that `SELECT 1` works.

Use a private SQL session with the backend deployment's **pooled runtime**
connection and role. Check the intended Neon project, branch, database and
role privately. Keep connection strings and query output out of application logs.

```sql
BEGIN READ ONLY;
SHOW search_path;
SELECT current_database(), current_user, current_schema(), current_schemas(true),
       has_schema_privilege(current_user, to_regnamespace('public'), 'USAGE') AS public_usage;
SELECT t.name, c.oid IS NOT NULL AS in_public,
       to_regclass(t.name)::oid = c.oid AS resolves_to_public
FROM (VALUES ('users'), ('audit_logs'), ('refresh_tokens'), ('alembic_version')) AS t(name)
LEFT JOIN pg_catalog.pg_class c
  ON c.relnamespace = to_regnamespace('public') AND c.relname = t.name;
ROLLBACK;
```

If the target differs, correct the backend Production `DATABASE_URL` to use the
pooled endpoint and database on the intended migrated branch. Keep the direct
owner connection separate. If the public tables exist but resolution is null
or false, verify schema `USAGE` and restore `public` to the runtime role's
effective search path ahead of any shadowing schema. Check role/database defaults
and URL `options` for overrides. All three login tables should resolve to their
`public` counterparts. Verify `public.alembic_version` on that same target before
considering any migration.

## 3. Authorized first migration

Only after the project owner explicitly authorizes changes to that confirmed
empty target, run from `backend/` one command at a time:

```bash
.venv/bin/python -m alembic heads
.venv/bin/python -m alembic history
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
.venv/bin/python -m alembic check
.venv/bin/python -m app.db.seed
.venv/bin/python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
```

Expected current state:

- single head: `0011_receipt_hash_and_extraction`
- chain: `0001_fintrack` → `0002_auth_sessions` → `0003_finance_management` →
  `0004_advanced_transactions` → `0005_ledger_workflows` → `0006_budget_goals` →
  `0007_goal_contrib_key` → `0008_planning_integrity` →
  `0009_ai_infrastructure` → `0010_ai_merchant_preferences` →
  `0011_receipt_hash_and_extraction`
- 35 application tables plus `alembic_version` (36 tables total reported by
  preflight)
- 30 global default categories (20 expense, 10 income), zero users/balances/
  transactions on a fresh target; a repeated `app.db.seed` inserts zero

The API does **not** run migrations, seed, resets, or background workers at
startup. Apply migrations as a separate owner-authorized step before deploying
the API revision that expects the new schema. If an application role is used,
grant only the needed privileges on tables/sequences after DDL and verify the
role cannot create schema objects or write `alembic_version` directly.

## 4. Runtime configuration

Set these in the Vercel backend project's environment (never in the frontend):

```dotenv
APP_ENV=production
DATABASE_URL=postgresql+psycopg://RUNTIME_USER:...@ep-...-pooler.REGION.aws.neon.tech/fintrack?sslmode=require
DIRECT_DATABASE_URL=postgresql+psycopg://OWNER_USER:...@ep-....REGION.aws.neon.tech/fintrack?sslmode=require
DB_NULL_POOL=true
DB_CONNECT_TIMEOUT=5
```

Then validate field names without printing values:

```bash
.venv/bin/python -m app.core.config_check --no-env-file
```

`DIRECT_DATABASE_URL` is required by deployed configuration validation and
used by Alembic/preflight; normal runtime traffic should use only
`DATABASE_URL` through the pooler. If your platform does not allow direct
connections during runtime, keep the direct URL only in the migration
operator/shell and provide it to the deployed backend only because the strict
production validator requires it; review platform network policy accordingly.

## 5. Local verification and rollback references

Local isolated migration verification (never remote):

```bash
cd backend
.venv/bin/python -m alembic heads
.venv/bin/python -m alembic history
.venv/bin/python -m tests.postgres
```

The disposable harness creates a private socket-only PostgreSQL cluster,
fresh randomly named databases, verifies preflight, upgrades to head, checks
`alembic check`, downgrades to base, re-upgrades, counts 35 application tables,
checks again, and seeds twice. It never touches `fintrack_dev`, Neon, or a
database named by `TEST_DATABASE_URL`.

For backups, recovery, and release failure procedures see
[Migrations and recovery](MIGRATIONS.md), [Rollback guide](ROLLBACK_GUIDE.md),
and [Deployment checklist](DEPLOYMENT_CHECKLIST.md).
