# Alembic operations and recovery

Run from `backend/` with `.venv` active. The current single head is
`0008_planning_integrity`. The chain is
`0001_fintrack` → `0002_auth_sessions` → `0003_finance_management` →
`0004_advanced_transactions` → `0005_ledger_workflows` → `0006_budget_goals`
→ `0007_goal_contrib_key` → `0008_planning_integrity`. The initial revision
contains ordered PostgreSQL DDL for 22 application tables, named indexes,
unique/check constraints, 34 foreign keys and trigger functions. The auth
revision extends `refresh_tokens` with session-family fields and a partial
unique index, backfilling rather than replacing existing rows.
The finance revision adds nullable `accounts.description` and `credit_limit`,
`transactions.is_void` (false) and `voided_at` (nullable), and
`receipts.size_bytes` (0). It checks limits and void stamps and expands
`audit_logs.entity_type` for ACCOUNT, TRANSACTION, TRANSFER and RECEIPT.
`alembic_version` is separate bookkeeping.

`0004` widens the frequency column, replaces frequency and notification checks,
extends bills and notifications, and adds seven tables. `0005` adds bill
series/anchors and the owned transfer destination, schedule notice offsets,
private JSONB preview, indexed ledger source and bulk replay table. It
backfills recurring origins, legacy paid bills, schedule currency and inactive
status without changing ledger amounts. Neither upgrade drops a table.
Index creation/check validation can hold locks. Schedule a quiet write window.

`0006` preserves legacy monthly plans, backfills inclusive dates, replaces the
old monthly uniqueness constraint with an active scope/window index, adds three
budget child tables and extends goals and preferences. `0007` adds a nullable
contribution key and partial unique owner/key index. `0008` adds planning audit
entities, rollover cap, history indexes and category/goal currency triggers,
replaces the INR-only allocation function and inserts missing open period and
threshold rows. Review legacy data for incompatible links before migration.

`alembic/env.py` imports all models, renders the underlying PostgreSQL types
for the Python bind validators, and compares live schema and metadata. The
revisions are self-contained. API startup does not run DDL or seed. The
explicit local launcher migrates and seeds only when creating a cluster.
For an existing cluster, check its revision and back up before an authorized
owner-role upgrade. Do not stamp a revision in place of applying its DDL.

### Existing private cluster

Quiesce FinTrack writes and its worker. If the socket is not running, from `backend/` use the guarded
`app.db.local.development_db()` context with the existing mode-0700
`.local-pg` and its initialization marker. Verify the yielded socket path,
`current_database() = 'fintrack_dev'`, null `inet_server_addr()`, expected
revision, role and counts before proceeding. Use local owner `fintrack_owner`
for a mode-0600 `pg_dump -Fc` outside Git, with `-h "$PWD/.local-pg"` and
`-d fintrack_dev`. List the archive, verify its checksum, restore into a fresh
disposable cluster, compare the revision and rows, and review the pending DDL.

For the reviewed 0005 → 0008 upgrade, bind the verified socket owner connection inside
`engine.begin()` to `Config("alembic.ini").attributes["connection"]` and use
`command.upgrade(config, "0008_planning_integrity")`. Grant only the newly
created tables to the existing runtime role:

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON
  public.budget_allocations, public.budget_period_records, public.budget_thresholds
  TO fintrack_app;
```

Run `command.check(config)` on the same connection and compare pre-existing
rows (including all old columns on extended tables), 30 active defaults and
the revision before commit. Confirm `fintrack_app` has no schema creation
rights or Alembic version writes. Verify application-role
privileges and health on restart. Downgrading would discard workflow history;
use the verified backup in an isolated recovery target instead.

## Local checks

```bash
python -m alembic heads
python -m alembic history
python -m alembic upgrade head --sql
python -m tests.postgres
```

The first three commands need no credentials. `--sql` emits SQL only.
`tests.postgres` runs these CLI steps **inside its own disposable cluster**:

1. `alembic heads`, `alembic history`, read-only preflight.
2. `alembic upgrade head`, `alembic current`, `alembic check`.
3. `alembic downgrade base`, verify the application tables are gone.
4. `alembic upgrade head`, count the tables, repeat `alembic check`.
5. Run `python -m app.db.seed` twice. Assert 30 defaults and zero users.

Head downgrade requires a loopback/socket and disposable name. Do not rely on
this guard for intermediate revisions. Never downgrade a persistent DB. Alembic
does not detect every PostgreSQL check or trigger change. The integration
suite also tests the guards by exercising actual writes, including rollback
and competing sessions.

## Authorized initial setup

First complete [Neon preflight](DATABASE_SETUP.md#neon-handoff-pending).
**Only on an explicitly authorized, verified empty FinTrack target**, run
the following one command at a time. Stop on any failure or unexpected state.

```bash
python -m alembic upgrade head
python -m alembic current
python -m alembic check
python -m app.db.seed
python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
```

Alembic prefers `DIRECT_DATABASE_URL` and uses `NullPool`. The seed command
uses `DATABASE_URL`, inserts only the 20 expense and 10 income defaults in
one transaction, and ignores unique conflicts. It does not update existing
rows or create users, credentials, balances or transactions. Expected on a
fresh installation: head `0008_planning_integrity`, no pending upgrade operations,
30 defaults and 34 tables including Alembic's. A repeated seed on that same
state inserts zero. No remote migration or seed has been performed here.

## Future revisions

Use a disposable development copy already at head. Change the mappings,
then run `python -m alembic revision --autogenerate -m "describe change"`.
Review table ordering, ownership, numeric scale, checks, index expressions,
lock duration, data backfills, trigger definitions and rollback behavior by
hand. Verify exactly one head, upgrade, schema comparison and integration
tests before release. Extend the isolated test harness's expected head and
table counts with each intentional revision. The Step 3 suite also verifies
that upgrading an `0001_fintrack` row preserves an existing user and refresh
token hash.

## Backup and recovery

- Before a production change, record the project, branch, database, current
  revision and timestamp. Confirm available point-in-time recovery retention
  and a restorable backup. Use an approved encrypted location outside Git.
- For a logical backup, configure a private libpq service profile and secure
  password file for the **direct** endpoint. Never put a connection string
  in command arguments. Example using separately provisioned service names:

```bash
umask 077
PGSERVICE=fintrack_backup pg_dump --format=custom --file="$BACKUP_FILE"
pg_restore --list "$BACKUP_FILE" >/dev/null
PGSERVICE=fintrack_restore_test pg_restore --exit-on-error --single-transaction \
  --no-owner --no-privileges --dbname="$EMPTY_RESTORE_DB" "$BACKUP_FILE"
```

- Set `BACKUP_FILE` to a new private archive path and `EMPTY_RESTORE_DB`
  to an independently verified, fresh recovery database. Match client/server
  versions. Confirm restoration with revision, row counts, owner isolation,
  ledger reconciliation and application checks. Never restore over live data.
- If a release fails, pause writes, preserve diagnostics without sensitive
  values and determine whether transactional DDL rolled back. Prefer a
  forward fix or restore into a separate target and validate before a
  controlled cutover. Do not use a destructive downgrade as recovery.
