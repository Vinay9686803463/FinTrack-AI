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

The default command runs 100 requests for ordinary routes (30 for report and
CSV exports, 30 for XLSX and 60 for anomaly analysis) at concurrency 1, 5 and
10, after four warmups per route. It measures client wall time over real local
TCP, SQLAlchemy cursor execution wall time and statement count, response bytes,
status distribution and throughput. P95 uses nearest rank; P99 is reported only
for 100 samples. Cursor timings include driver and database round-trip time, not
only PostgreSQL executor time. They are not browser navigation timings.

CSV's three concurrency batches use separate 60-second windows. The harness
allows 30 measured requests per window and waits 60.1 seconds before opening the
next window, keeping each batch below the configured 40 requests per 60 seconds
including its first-window warmups. A separate enforcement check sends 41
requests in one fresh window to verify 40 successes, then HTTP 429 and
`Retry-After` on request 41.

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

## Corrective follow-up

### Root cause and fix

The prior benchmark reproduced HTTP 500 independently at
`GET /api/v1/savings-recs?currency=INR` and
`GET /api/v1/reports/preview?report=monthly&currency=INR&start_date=2026-12-01&end_date=2026-12-26`.
Sanitized traces identified the same application expression in
`app/services/savings_recommendations.py:226`, inside
`recommend_budget_adjustment`: it indexed `item["amount"]`. The report trace
passed through `portability.report_preview` → `_report_preview` →
`report_sections.sections` → `generate_all_recommendations`; the direct
recommendations trace passed through the endpoint and
`list_recommendations` → `generate_all_recommendations`. The forecast
service returns the budget cap as `item["limit"]` alongside
`projected_month_end` and `projected_exhausted`. A fresh isolated replay of the
fixed-seed fixture confirmed the owner's active INR monthly budget had a
`2000.00` cap, `6679.34` month-to-date spend and a `7963.83` month-end
projection, so `projected_exhausted` was true. This valid state triggered the
same bug with real application data. The report preview reached
its savings-ideas section, which calls the recommendation generator; its
partial-month date parameters were valid. This was an application defect, not
an invalid fixture, missing configuration or bad request.

The service now reads `item["limit"]`. No fallback or broad exception handling
was added. The benchmark captures sanitized route parameters, exception type,
missing key and repository-relative stack frames when an unexpected error
occurs; successful corrected runs produced no diagnostic exceptions.

### Corrective benchmark results

All corrected requests used the same fixed-seed 13,200-transaction fixture.
The report and CSV workloads use 30 requests per concurrency window to stay
inside the endpoint policy; savings recommendations, summary and search use
100. Baseline report and savings measurements below were all failures, so their
old error latencies are not comparable to successful response latencies.

| Workload | Before result | After result | SQL statements after | Response bytes after |
| --- | --- | --- | ---: | ---: |
| Report preview, concurrency 1 | 60/60 HTTP 500, `KeyError("amount")` | 30/30 HTTP 200; 491.516 ms median / 508.658 ms P95 | 39 | 10,340 |
| Report preview, concurrency 5 | same failure | 30/30 HTTP 200; 1,674.158 / 1,808.004 ms | 39 | 10,340 |
| Report preview, concurrency 10 | same failure | 30/30 HTTP 200; 3,489.703 / 3,735.590 ms | 39 | 10,340 |
| Savings recommendations, concurrency 1 | 100/100 HTTP 500, `KeyError("amount")` | 100/100 HTTP 200; 72.678 / 79.511 ms | 10 | 1,787 |
| Savings recommendations, concurrency 5 | same failure | 100/100 HTTP 200; 84.477 / 129.648 ms | 10 | 1,787 |
| Savings recommendations, concurrency 10 | same failure | 100/100 HTTP 200; 144.140 / 234.103 ms | 10 | 1,787 |
| CSV, concurrency 1 | 40/50 HTTP 200 and 10/50 HTTP 429 (20%) | 30/30 HTTP 200; 71.180 / 81.468 ms | 5 | 16,988 |
| CSV, concurrency 5 | prior benchmark also exceeded its window | 30/30 HTTP 200; 89.953 / 148.060 ms | 5 | 16,988 |
| CSV, concurrency 10 | prior benchmark also exceeded its window | 30/30 HTTP 200; 158.184 / 226.028 ms | 5 | 16,988 |

The separate CSV enforcement run returned **40 HTTP 200 and one expected HTTP
429** in its 60-second window. The 429 included `Retry-After: 58`. The configured
limit remains 40 requests per 60 seconds per authenticated owner; no production
limit was changed or bypassed. CSV download contract, exact values, formula
injection neutralization and owner isolation are covered by existing export
regressions.

The same rerun retained six summary statements: concurrency 1 median/P95
86.438/103.416 ms, concurrency 5 97.516/126.721 ms, concurrency 10
138.337/218.138 ms. Transaction search remained at five statements and measured
80.828/90.474, 84.616/119.502 and 133.601/246.815 ms at concurrency 1, 5 and
10 respectively. These values vary by run; the summary statement reduction is
the stable optimization evidence.

### Correctness and verification

- A service regression supplies the forecast's real `limit` field and checks a
  USD budget adjustment produces exactly `250.00` savings from a `1250.00`
  projection against a `1000.00` cap.
- Empty expense history does not create a budget-adjustment recommendation;
  existing savings goals can still produce their independent pacing suggestion.
- API regression seeds a current-month expense and exceeded INR budget, then
  verifies `/savings-recs` returns a budget adjustment successfully.
- Report-preview regression uses a partial current-month range, an exceeded
  budget and a `500.00` expense; it verifies the exact expense total and the
  populated savings-ideas section. Existing report tests also cover empty
  reports, report types, owner isolation and currencies.
- Corrected benchmark status distribution: report 90/90 HTTP 200, savings
  recommendations 300/300 HTTP 200, CSV performance 90/90 HTTP 200, plus the
  separate 40/1 CSV limit check. Dashboard summary and search each returned
  300/300 HTTP 200. There were zero unexpected exceptions.
- Targeted report/export and insights suites: **56 passed**. Browser report,
  savings-insights and finance regression suites: **7 passed**. Full backend
  suite: **389 passed in 145.79s**.

Remaining future work: global request-body-size verification, dependency CVE
scanning, live Google/SMTP/Upstash/Gemini verification, production
infrastructure security and production-scale performance. The persistent
development database was not started. No frontend source changed.
