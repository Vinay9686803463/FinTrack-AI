# PostgreSQL performance benchmarks

## Step 9C benchmark

Run from `backend/`:

```bash
DEBUG=false .venv/bin/python scripts/benchmark_database.py
```

The command starts a temporary PostgreSQL cluster on a private Unix socket,
creates a randomly named database inside it, upgrades that database to Alembic
head, inserts fixed-seed synthetic records, analyzes the tables, runs the
queries, prints `EXPLAIN (ANALYZE, BUFFERS)` plans, and removes the cluster.
It does not connect to `fintrack_dev`, use production data, or write a result
file into the repository. `DEBUG=false` overrides an incompatible ambient
shell value if one is present.

### Environment and fixture

- PostgreSQL: 18.7 (Ubuntu 18.7-0ubuntu0.26.04.1), socket-only temporary cluster.
- Alembic: `0011_receipt_hash_and_extraction`; `alembic check` found no metadata
  differences.
- Seed: `20261226`; four warm-up calls, then 25 measured calls per workload.
- Owners: 2; primary owner has 12,000 ledger entries, second owner has 1,200.
- Supporting rows: 8 accounts over INR and USD; 16 categories; 320 transfers;
  2 budgets, goals, contributions, recurring payments, receipts, and tags; 200
  notifications. Dates cover 2017–2026.
- Dataset values and UUIDs are synthetic. Money is generated as `Decimal` and
  inserted into PostgreSQL `NUMERIC` columns. Transfers use same-currency
  accounts and ledger entries reference their own owner’s accounts/categories.

### Baseline measurements

These are warm process call latencies for the database-backed application
functions, including result fetching and Python-side row shaping. They exclude
HTTP middleware, response serialization, browser navigation and remote network
latency. P95 uses nearest-rank percentile over 25 samples. The query count is
the median number of SELECT statements issued by each application workload.

| Workload | Median ms | P95 ms | SELECTs |
| --- | ---: | ---: | ---: |
| Dashboard financial summary | 8.365 | 9.168 | 1 |
| Monthly income and expense | 3.698 | 3.953 | 2 |
| Category spending aggregation | 19.474 | 26.943 | 1 |
| Transaction pagination | 7.267 | 11.061 | 2 |
| Transaction search and filtering | 20.606 | 24.817 | 2 |
| Account balance reconciliation | 3.792 | 5.705 | 1 |
| Budget utilization | 3.192 | 3.603 | 2 |
| Savings goal progress | 2.601 | 2.986 | 2 |
| Financial reports | 8.382 | 11.698 | 2 |
| Forecast data retrieval | 7.421 | 8.135 | 1 |
| Anomaly detection inputs | 54.135 | 129.535 | 1 |
| Savings recommendation inputs | 4.176 | 4.851 | 1 |
| Receipt lookup and deduplication | 1.372 | 1.800 | 1 |
| AI financial summary retrieval | 14.614 | 16.976 | 4 |
| Notification retrieval | 1.918 | 2.159 | 1 |

No query or index optimization was retained. The after-optimization columns are
therefore not applicable; reporting the same baseline values as an improvement
would be misleading. A set-based balance rewrite was evaluated and discarded:
PostgreSQL still executed account-scoped ledger scans four times, while the
candidate plan added aggregation work (14.529 ms plan execution and 1,598 hit
buffers in the tested run versus 7.233 ms and 1,597 hit buffers for the current
query). The existing query remains in place.

### Execution plan evidence

- Dashboard balances: four account rows from a sequential scan of the tiny
  accounts table; transaction aggregate uses a bitmap heap scan with 4 loops,
  3,000 rows per loop and 1,572 shared buffer hits. Plan execution was 7.233 ms.
  The separate source and destination transfer aggregates used their respective
  account indexes. This is the evidence that rejected the proposed rewrite.
- Transaction page: `ix_transactions_user_id_transaction_date` was scanned
  backward for the descending date order, producing 275 filtered ledger rows;
  a top-N heapsort returned 20. Plan execution was 1.078 ms and 573 shared
  buffer hits, including the small receipt-count subquery.
- Search/filter page: account/date and owner indexes combined through a bitmap
  AND; 2,357 candidate rows were checked against the text predicates and 24
  matched before the requested page. Plan execution was 5.634 ms and 1,284
  shared buffer hits.
- Receipt deduplication: sequential scan of 2 synthetic receipts, 1 shared
  buffer hit, 0.017 ms. Sequential access is appropriate at this table size.
- Notification retrieval: sequential scan of 200 synthetic notifications,
  4 shared buffer hits, and a top-N sort for 20 rows; plan execution was
  0.087 ms. The existing owner/read/created index remains available for larger
  populations.

Planner estimates on these small fixtures are coarse (for example, one
estimated dashboard account row versus four actual rows). No plan shows an
expensive disk read; all reported buffers are shared hits. The search path has
the highest examined-row count, but its measured database plan is about 5.6 ms.
Adding trigram indexes would add write and storage cost and was not supported by
this evidence.

### Query counts and N+1 review

Transaction pagination and search use two SELECTs in this fixture: grouped
totals and a page query. Dashboard and account balance calculations use one
statement with correlated aggregates. Goal and budget reads use two statements
each. AI context uses four fixed, owner-scoped reads for ledger totals,
accounts, budgets and goals. No query count grows per account, category, goal,
notification or transaction in these workloads; no N+1 pattern was measured.

The current benchmark does not measure full API response time or browser
navigation time. It is a local PostgreSQL and application-function baseline,
not a production capacity estimate.

## Step 9D authenticated HTTP benchmark

The backend API benchmark uses a separate, reproducible synthetic PostgreSQL
fixture and a temporary Uvicorn server over loopback TCP. It measures complete
HTTP client wall time, SQLAlchemy cursor round-trip time, statement count,
payload size, errors and throughput at concurrency 1, 5 and 10. It is not a
browser measurement or a production capacity claim. See
[BACKEND_OPTIMIZATION.md](BACKEND_OPTIMIZATION.md) for the environment, route
table, request lifecycle audit, caveats and before/after values.

| Workload | Baseline median / P95 HTTP ms | Baseline SQL statements | After median / P95 (1 / 5 / 10 concurrency) | After SQL statements |
| --- | ---: | ---: | --- | ---: |
| Finance summary | 91.926 / 111.945 at concurrency 1 | 7 | 86.438 / 103.416; 97.516 / 126.721; 138.337 / 218.138 | 6 |
| Transaction search/filter | 80.562 / 96.959 at concurrency 1 | 5 | 80.828 / 90.474; 84.616 / 119.502; 133.601 / 246.815 | 5 |

Summary consolidation retained one fewer SQL round trip. The corrective run
still measured six statements at all concurrency levels. Report preview and
savings recommendations initially shared a `KeyError("amount")`: budget
recommendations indexed a field absent from forecast output. The service now
reads the returned `limit` field. The synthetic budget was valid and exceeded
its projection, so this was an application defect. Corrected report preview
returned 90/90 HTTP 200 at concurrency 1/5/10; savings recommendations returned
300/300 HTTP 200.

| Corrected workload | Concurrency | Samples | HTTP status distribution | Median / P95 ms | SQL statements |
| --- | ---: | ---: | --- | ---: | ---: |
| Report preview | 1 | 30 | 30×200 | 491.516 / 508.658 | 39 |
| Report preview | 5 | 30 | 30×200 | 1,674.158 / 1,808.004 | 39 |
| Report preview | 10 | 30 | 30×200 | 3,489.703 / 3,735.590 | 39 |
| Savings recommendations | 1 | 100 | 100×200 | 72.678 / 79.511 | 10 |
| Savings recommendations | 5 | 100 | 100×200 | 84.477 / 129.648 | 10 |
| Savings recommendations | 10 | 100 | 100×200 | 144.140 / 234.103 | 10 |
| CSV export | 1 | 30 | 30×200 | 71.180 / 81.468 | 5 |
| CSV export | 5 | 30 | 30×200 | 89.953 / 148.060 | 5 |
| CSV export | 10 | 30 | 30×200 | 158.184 / 226.028 | 5 |

CSV uses three paced 60-second measurement windows with 30 samples each. A
separate limiter check returned 40×200 then 1×429 with `Retry-After: 58`,
confirming the unchanged 40-per-60-second policy. The original 50-request
window had 40×200 and 10×429. CSV formula injection and owner isolation remain
covered by report/export tests. Full status counts, response sizes, fixture
details and the summary/search rerun are in [BACKEND_OPTIMIZATION.md](BACKEND_OPTIMIZATION.md).
