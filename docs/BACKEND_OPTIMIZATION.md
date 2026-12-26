# Step 9D — backend performance optimization

## Scope and environment

Step 9D starts at `9a31f043d145dd6ca8b7684809312a025126cae1` on `main`, two
commits ahead of `origin/main`. The working tree was clean at reconciliation;
auto-sync was paused. The persistent `backend/.local-pg` directory had no
`postmaster.pid`, so its development PostgreSQL cluster was not running and was
left untouched.

`backend/scripts/benchmark_api.py` creates a temporary socket-only PostgreSQL
cluster, migrates a fresh database, loads the fixed-seed dataset from
`benchmark_database.py`, starts Uvicorn on a dynamically selected loopback port,
and closes only those temporary resources. The fixture has 12,000 transactions
for the primary owner and 1,200 for a second owner, eight accounts, INR and USD,
16 categories, two tags, 320 transfers, two budgets, two goals, two recurring payments,
two receipt records and 200 notifications. PostgreSQL was 18.7, Python 3.12.16,
on a 12 logical CPU Intel i5-1334U host. The app used the default SQLAlchemy
`NullPool`; Gemini used `MockAIProvider`. Google, SMTP and Redis were not called.

The default command runs 100 requests per route at concurrency 1, 5 and 10,
after four warmups per scenario. It measures client wall time over real local
TCP, SQLAlchemy cursor execution wall time and statement count, response bytes,
errors and throughput. P95 uses nearest rank; P99 is reported only for 100
samples. Cursor timings include driver and database round-trip time, not only
PostgreSQL executor time. They are not browser navigation timings.

```bash
cd backend
DEBUG=false .venv/bin/python scripts/benchmark_api.py > /tmp/fintrack-api.json
```

To repeat just the affected routes with the same fixture and sample settings:

```bash
FINTRACK_BENCHMARK_ROUTES=dashboard_summary,transaction_search_filter \
  DEBUG=false .venv/bin/python scripts/benchmark_api.py > /tmp/fintrack-api-targeted.json
```

## Request lifecycle audit

- Authenticated requests verify the bearer token, load the user and check its
  active refresh-token session. This work is retained; auth/session verification
  measured two SQL statements and 53.4 ms median HTTP time at concurrency 1.
- Middleware applies request IDs, security headers and structured duration
  logging. The DB layer uses request-scoped sessions, rollback on failure and
  `NullPool` by default.
- The transaction search endpoint performs bounded page-size validation,
  owner-scoped search and date predicates, deterministic ordering, count and
  result retrieval, then Pydantic serialization. At page size 20, it returned
  about 13.7 KB; no N+1 query or pagination rewrite was justified.
- `/finance/summary` previously ran separate income and expense aggregate
  statements with identical owner, currency and void filters. That duplicate
  scan was consolidated into one conditional aggregate. The remaining totals,
  account list, balances and transaction count retain their existing rules.
- Other analytics and planning routes have materially different calculation
  and response needs. No global financial cache was added: a cache would need
  broad write invalidation and would risk stale private balances. The only
  external cache path is rate limiting; benchmark Redis was absent.
- XLSX export materializes a bounded result set. CSV/XLSX remain subject to
  existing row bounds. AI performance below uses a deterministic mock and does
  not represent Gemini latency.

## Baseline and changes

Sequential baseline, 100 samples unless listed otherwise:

| Authenticated workload | Median HTTP ms | P95 HTTP ms | Median SQL statements | Median payload bytes | Errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dashboard summary | 91.926 | 111.945 | 7 | 283 | 0% |
| Analytics dashboard | 146.287 | 168.096 | 13 | 16,856 | 0% |
| Monthly analytics | 66.270 | 78.801 | 5 | 1,400 | 0% |
| Category spending | 77.054 | 88.966 | 3 | 357 | 0% |
| Transaction listing | 96.084 | 113.859 | 5 | 13,708 | 0% |
| Transaction search/filter | 80.562 | 96.959 | 5 | 13,697 | 0% |
| Account balances | 65.147 | 77.421 | 3 | 1,397 | 0% |
| Budget utilization | 64.007 | 78.351 | 7 | 822 | 0% |
| Savings goals | 63.961 | 75.528 | 6 | 1,071 | 0% |
| Financial report preview | 397.954 | 502.894 | 36 | 69 | 100% |
| CSV export (50 samples) | 68.465 | 84.396 | 5 | 16,988 | 20% |
| XLSX export (30 samples) | 90.233 | 106.481 | 5 | 13,467 | 0% |
| Forecasting | 99.481 | 119.434 | 21 | 3,210 | 0% |
| Anomaly detection (60 samples) | 409.649 | 472.968 | 12 | 3,261 | 0% |
| Savings recommendations | 61.812 | 74.738 | 6 | 69 | 100% |
| Receipt listing | 55.301 | 64.475 | 3 | 433 | 0% |
| Notifications | 58.765 | 69.430 | 5 | 5,544 | 0% |
| AI chat preparation (mocked) | 97.165 | 122.320 | 17 | 499 | 0% |
| Authentication/session verification | 53.407 | 61.483 | 2 | 144 | 0% |

Report preview and savings recommendations returned HTTP 500 with `KeyError`
for the synthetic fixture; they are recorded as failing baseline workloads and
were not used to claim a performance improvement. CSV's 20% errors at 50
samples reflect the route's existing 40-per-minute limiter, not an optimization
result. Those outcomes remain open findings. The median transaction-search
HTTP time of 80.562 ms includes authentication, middleware, loopback transport
and serialization; Step 9C's 20.606 ms median / 24.817 ms P95 was a
database-oriented workload measurement and is not directly comparable.

`/finance/summary` now reduces one SQL statement. The same 100 samples and
parameters were run before and after for both the summary and transaction
search. The comparison is:

| Route | Concurrency | Before median / P95 ms | After median / P95 ms | SQL statements before → after | Throughput before → after req/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Summary | 1 | 91.926 / 111.945 | 92.142 / 110.525 | 7 → 6 | 10.57 → 10.58 |
| Summary | 5 | 106.731 / 151.012 | 105.694 / 139.112 | 7 → 6 | 45.71 → 44.90 |
| Summary | 10 | 153.270 / 224.048 | 143.691 / 187.655 | 7 → 6 | 63.53 → 66.25 |
| Search/filter | 1 | 80.562 / 96.959 | 79.818 / 95.598 | 5 → 5 | 11.98 → 12.15 |
| Search/filter | 5 | 90.219 / 155.072 | 94.282 / 127.607 | 5 → 5 | 50.16 → 49.21 |
| Search/filter | 10 | 150.275 / 276.861 | 150.980 / 240.060 | 5 → 5 | 62.08 → 61.38 |

The search route was unchanged; its small shifts across runs are measurement
variance. Summary's query count falls 14.3%. HTTP P95 improved 1.3%, 7.9% and
16.2% at concurrency 1, 5 and 10. Medians are essentially flat through
concurrency 5 and 6.3% lower at concurrency 10. Throughput at 5 was 1.8% lower
while at 10 it was 4.3% higher. These are single-run comparisons, not a
universal latency guarantee. No index, pool, pagination or cache change was
retained.

## Financial integrity and verification

The aggregate uses PostgreSQL numeric `SUM` with SQLAlchemy `case` expressions,
not floating point. It applies the same owner, account owner, requested
currency, transaction type and non-void predicates as the prior two queries;
transfers remain excluded from income/expense totals. Existing finance and
workflow regression cases cover currency separation, void entries, transfer
consistency, account balances and owner-scoped data. The benchmark uses a
second owner and both currencies. Authentication and session checks remain
unchanged. No cache was added, so there are no new invalidation or stale-data
paths.

Outstanding: report preview and recommendation fixture `KeyError`s need
investigation; CSV benchmark samples must remain below its route limiter or be
run as separate windows; live Google, SMTP, Upstash and Gemini checks, global
request-body limit verification, full dependency CVE scans, persistent DB
verification and production-scale performance remain outside this isolated
benchmark. The persistent dev database was not started. No browser code changed.
