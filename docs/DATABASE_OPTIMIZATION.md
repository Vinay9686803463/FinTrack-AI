# Database optimization audit

## Step 9C scope and result

The audit used the current SQLAlchemy models, Alembic migration history and a
disposable PostgreSQL 18.7 database. The persistent `fintrack_dev` cluster was
stopped at inspection and was not started or modified. The temporary benchmark
database was migrated to `0011_receipt_hash_and_extraction`; `alembic check`
reported no new upgrade operations.

No schema change was justified by the measured workload. Existing queries use
owner/date, account/date, owner/category/date, owner/type/date, receipt hash,
notification read-state, token, and planning indexes. A candidate balance
aggregate rewrite was tested, did not improve the plan, and was reverted.
There is no new migration.

## Schema inventory

The migrated benchmark schema contains 35 application tables and 386 columns.
PostgreSQL reports 36 primary-key constraints, 67 foreign keys, 31 unique
constraints, 93 check constraints, and 293 not-null constraints (520 total).
It contains 119 indexes: 63 composite, 4 partial and 72 unique. `alembic check`
confirmed SQLAlchemy metadata and the migrated schema agree.

Money fields use PostgreSQL exact `NUMERIC`; observed declared numeric shapes
include `NUMERIC(14,2)` for monetary values. Aggregate expressions can return
unbounded `numeric`, as expected by PostgreSQL. The audited schema has 81
`timestamp with time zone` columns; date-only ledger fields remain PostgreSQL
`date`. Application timestamp handling uses the project’s timezone-aware type.

The models and migration chain enforce owner-scoped composite foreign keys,
including transaction/account and transfer/account ownership; exact monetary
checks reject nonpositive or `NaN` values where applicable. Account currency is
three-letter uppercase text and transfer triggers enforce matching currencies.
Transaction idempotency and recurring occurrence uniqueness, goal contribution
idempotency, notification deduplication, and receipt owner/hash lookup are
represented by database unique constraints or indexes. Financial parents use
restrictive deletion where ledger history must remain; child workflow records
use explicit cascades. Token/session tables have owner, digest, expiry and
active-session indexes. Historical migrations remain untouched.

## Connection and transaction review

Runtime SQLAlchemy uses the existing configurable `NullPool` default, a
connection timeout, one lazy engine per application instance and
`expire_on_commit=False`. The direct migration engine also uses `NullPool`.
Sessions are context managed; exceptions roll back before cleanup. The local
development cluster is socket-only and has its own owner/app role checks. No
pool, timeout or transaction-lifecycle change was justified by this read-only
benchmark. Lock contention and serverless cold-start behavior were not
measured.

## Finding and decision

Dashboard balance calculation has four correlated account aggregate loops in
its PostgreSQL plan. On the fixed 12,000-entry owner fixture, the transaction
portion used 1,572 shared buffer hits and the complete plan ran in 7.233 ms.
The attempted grouped rewrite still planned repeated account scans and ran in
14.529 ms with 1,598 buffer hits. It was reverted. The original implementation
is simpler and faster on the measured dataset.

Other measured paths were already selective: transaction pagination used the
owner/date index backward and returned 20 rows in a 1.078 ms page plan; receipt
lookup on two rows and notification retrieval on 200 rows used small sequential
scans with sub-millisecond execution plans. Search/filter examined 2,357
candidates and returned 24 matches in 5.634 ms. None justified adding an index
or changing query behavior.

There are no retained index, migration, or query changes from Step 9C. Full
workload measurements and plans are in [PERFORMANCE_BENCHMARKS.md](PERFORMANCE_BENCHMARKS.md).
