# Database architecture

FinTrack AI targets **PostgreSQL 15 or newer**. PostgreSQL 15 introduced
`NULLS NOT DISTINCT`, used to enforce uniqueness for global categories and
overall monthly limits and predictions. Step 2 is verified on local PostgreSQL
18.7. Migration `0002_auth_sessions` adds session-family fields to
`refresh_tokens` without adding a table or rewriting existing rows. Neon
connection, migration and seeding are pending.

[Setup](DATABASE_SETUP.md) · [Schema](DATABASE_SCHEMA.md) ·
[ER diagram](ER_DIAGRAM.md) · [Migrations and recovery](MIGRATIONS.md) ·
[Authentication](AUTHENTICATION.md) · [Step 3 report](STEP_3_REPORT.md)

## Connection lifecycle

`app/main.py` puts a `Database` on each FastAPI application. Creating the app
does not parse a connection URL, open a socket, migrate or seed. The first
database request initializes one synchronous SQLAlchemy engine and session
factory under a lock. Shutdown disposes the engine.

- `app/core/config.py` loads backend settings. `app/db/session.py` parses
  secret URLs as SQLAlchemy `URL` objects and selects the Psycopg 3 driver.
  No string interpolation or re-encoding of credentials is needed.
- Use Neon's pooled endpoint at runtime and its direct endpoint for Alembic.
  Remote hosts require at least `sslmode=require`; stronger verification and
  parameters such as `channel_binding` are retained. Automatic server-side
  prepared statements are disabled for transaction pooler compatibility.
- `NullPool` is the serverless default. An optional persistent pool checks
  connections with `pool_pre_ping`. The connection timeout is bounded.
  SQL echo is disabled. `DB_ECHO` records only a statement kind; bind values
  are hidden. Keep raw exception messages out of API responses and logs.
- `app/db/dependencies.py:get_db` yields a session and always closes it.
  Services explicitly own writes. On a fresh session they begin and commit
  a transaction. Inside an existing transaction they use a savepoint; the
  caller owns the final commit. Exceptions roll back the relevant scope.
  Use synchronous FastAPI handlers for blocking database work.

### Health contract

The three original liveness routes require no database. Only
`GET /api/v1/health/database` attempts `SELECT 1`. It reports connectivity,
not schema version, data completeness or permission to migrate.

| HTTP | Body |
| --- | --- |
| 200 | `{"status":"healthy","database":"connected"}` |
| 503 | `{"status":"unhealthy","database":"disconnected"}` |

## Local development and session tables

`python -m app.db.local` explicitly starts the persistent private cluster in
ignored `backend/.local-pg/`, listening only on a Unix socket. A new cluster is
initialized, migrated and seeded once; restarts preserve users, tokens and
financial rows. The launcher refuses configured application URLs so a local
command cannot accidentally shadow Neon. See
[database setup](DATABASE_SETUP.md#persistent-local-development-database).

The three token tables use digest-only values. `refresh_tokens` now also stores
`session_id` (the family identifier), `session_started_at`,
`last_activity_at` and `rotated_at`; a partial unique index permits one
unrevoked token per family. User-first row locking serializes rotation, and
replay revokes the whole family. Verification and reset links are single use
with `used_at` and short expiries. See [authentication](AUTHENTICATION.md).

## Financial invariants

SQLAlchemy money bindings accept exact `Decimal` values and whole integers.
They reject floats, booleans, non-finite amounts, overflow and fractional
paise. Construct decimals from validated strings at future input boundaries.
The store is `NUMERIC(19,2)`. PostgreSQL rounds excess scale on raw numeric
inserts, so all application writes must use the validated bindings.
The default is INR, displayed with `en-IN` grouping (₹1,23,456.78).
Timestamps represent UTC instants; calendar dates are civil dates. Default
user timezone is `Asia/Kolkata`.

`app/services/financial_calculations.py` implements the following:

| Result | Rule |
| --- | --- |
| Total income / expenses | Sum only the matching transaction type, owner and account currency. Empty totals are zero. |
| Net savings | Income − expenses. |
| Savings percentage | 100 × net savings / income; zero when income is zero. |
| Account balance | Opening balance + income − expenses + incoming transfers − outgoing transfers. Separate aggregates avoid multiplication by joins. |
| Total balance | Sum owner balances in one currency, including archived accounts. Never add INR to another currency. |
| Monthly spending | Expenses between the first and last calendar day, inclusive. |
| Category spending | Expenses matching the owner's transactions and requested category. |
| Budget utilization | 100 × spending / positive budget. Values above 100 remain visible. |
| Remaining budget | Budget − spending. Negative means overspent. |
| Saved amount | Deposits − withdrawals, optionally for one account within the goal. |
| Goal progress | 100 × saved amount / positive target. |

Percentages round to two places with `ROUND_HALF_UP`. No running balance or
saved-total column can drift from the underlying records.

### Transfers and goals

`transfer_funds` locks both owned accounts **in ascending UUID order** in a
single transaction. One transfer row represents both legs. Accounts must be
different, active for a new request and use the same currency. A replay with
the same owner, key and payload returns the original transfer; conflicting
reuse is rejected. Unique constraints also resolve races across workers.
Transfers never enter spending, income, net savings or budgets.

`record_contribution` locks the owned account, then the goal, before checking
available allocations. A withdrawal cannot exceed the amount earmarked in
that account for the goal. A PostgreSQL trigger serializes direct writers via
the parent goal and rejects negative allocations, including edits or deletes.
Contributions allocate INR already in accounts: they do not debit an account,
create income/expenses, or guarantee available cash. No overdraft policy is
assumed for transfers or credit cards.

### Ownership and privacy

- Private repository reads use `owned()` or `require_owned()` with the acting
  user's UUID. Foreign and missing rows have the same error. Application
  admins have no owner override. The acting ID now comes from a verified
  bearer token with an active session, never from an arbitrary request field.
- Composite foreign keys bind children to the same owner. Category triggers
  allow either a global default or the owner's custom category of the correct
  type. Owner changes are rejected. Archive accounts and categories with
  `is_active`; referenced history is protected from parent deletion.
- Application roles are distinct from PostgreSQL operator privileges. These
  are referential and service controls, not PostgreSQL row-level security.
  Do not grant database credentials or general SQL access to platform admins.
  Keep the runtime role separate from the migration owner in production.
- No full payment card numbers, CVVs, banking passwords or UPI PINs belong
  in account data. Token tables hold SHA-256 digests only; the password field
  holds Argon2id-encoded values (64 MiB, t=3, p=2). Session families, rotation
  timestamps and activity are tracked in migration `0002_auth_sessions`.
- Receipt keys are private, relative storage references. Audit fields and
  system flags are allowlisted; no raw payloads, receipt data, transaction
  details, tokens, passwords or API keys belong in either table.
- `ai_enabled` defaults to false. External processing requires explicit,
  purpose-specific user consent. There are no external AI calls, financial
  endpoints or recurring workers in Step 2.
