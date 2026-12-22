# Step 7 — Budget and financial goal management

Verification date: 22 December 2026 (India). The results below distinguish
the disposable test fixtures from the authorized local database upgrade.

## 1. Repository status

Work started from clean, synchronized `main` at `a6ba26e`. Step 6 had 160
backend, 23 frontend and 14 browser tests at `0005_ledger_workflows`.
Repository-specific auto-sync was paused for dependent changes. The following
commits are on `origin/main`:

| Checkpoint | Evidence |
| --- | --- |
| `8f3b3ca` | Added [CI](../.github/workflows/ci.yml); [50852742750](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50852742750) passed. |
| `38bde8f`, `48ce888` | Backend foundation and lint fixes; [50862537295](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50862537295) passed for `48ce888`. |
| `c9d8323` | Initial planning pages and clients; [50867507363](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50867507363) passed. |
| `fe78811`, `539baaa` | Contribution keys and initial safeguards. Runs `50869285528` and `50870307546` failed backend lint. |
| `69048f7` | Corrected backend safeguards, comparisons, summaries and dedicated tests. [50871384480](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50871384480) passed Backend, Frontend and Browser E2E. |
| `3374ae6` | Recovered frontend, browser coverage and documentation. [50875742627](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50875742627) passed Backend and Frontend. Browser E2E detected an aborted inbox request. |
| `702420c`, `35b95db` | Planning comparisons, monthly contribution trends, browser refresh handling and documentation. [50967983042](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50967983042) passed all three jobs for `35b95db`; `50965187836` had caught the aborted inbox request. |
| `70aecbd`, `97eac27`, `1aff995` | Measured refresh settling, 360px mobile menu race and independent inbox/preference invalidation. Runs `50971151576` and `50974923182` caught a mobile menu keyboard failure and an aborted unfiltered inbox read; [50977842037](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50977842037) passed all three jobs for `1aff995`. |
| `9297dfd` | Real content-box dimensions and `matchMedia` listener shims remove Recharts jsdom warnings while asserting four rendered charts with exact-decimal tables. See [section 19](#19-github-actions-and-exact-sha). |

Recovery found `main`, `origin/main` and the live remote at
`3374ae6398b14ec97cec1f900cf69c01596c3161`. An independent writer had
published work during the reported pause. The tree and index were clean.
The recovery pass extended that work without rewriting the commits.

## 2. Step 7A — budget management

`budget_service.py` and the verified budgets router support overall and
expense-category limits, weekly, monthly, quarterly, annual and custom
periods, archive and restore. Inclusive
owner-local periods, currency and scope define overlap checks. Concurrent
overlapping creates yield one success and one conflict. Historical expenses
remain visible when the corresponding category is archived. Transfers,
voids, other owners, other currencies and income-classified refunds do not
consume the limit.

## 3. Step 7B — splits, trends and rollover

Overall budgets can split their base amount among distinct expense categories.
Each allocation has actual spending, remaining and utilization. Lowering the
base below allocated amounts is rejected. An archived category's existing
split may be reduced or cleared.

Daily spending and up to 12 period comparisons accompany paged history.
Comparisons use the prior closed snapshot or the preceding equivalent ledger
window. Rollover closes an ended period once, applies only unused funds up to
the optional cap and advances by one calendar unit or custom duration.
The original `period_end` makes retries safe. Later ledger corrections do
not rewrite closed spending or historical carry-out.

## 4. Step 7C — alerts and notifications

Default thresholds are 50/75/90/100%. Threshold comparisons use unrounded
amounts. Overspending is strictly above the limit. Both in-app and budget
preferences must allow alerts. The inbox check, trusted one-shot scheduler
and rollover close use owner/window/threshold or overspending identities.
The partial unique index retains deduplication after dismissal. The
disposable scheduler test created seven alerts, then zero on retry.
The live scheduler was not invoked.

## 5. Step 7D — savings goals

`goal_service.py` supports targets, optional account links and dates, edits,
pause/resume, completion, archive/restore and dated contribution history.
Deposits require active non-credit funds in the same currency, net of existing
allocations across goals. Withdrawals cannot leave a negative goal/account
allocation on their date or any later date. An exact replay returns the same
contribution; changed fields with a used owner key return 409.

Reaching the target completes the goal and can create one achievement
notification. A withdrawal or target change below 100% reopens it. Estimates
require two distinct recent deposit dates, positive net savings and a
projection within 3,650 days. See [formulas](FINANCIAL_CALCULATIONS.md#planning).

## 6. Step 7E — protected workspace

Extended the initial pages with the shared `usePlanning` hook, owner-scoped
TanStack Query keys, cancellation, mutation invalidation and `useRequestKey`.
The protected `/budgets` and `/goals` pages support validated native dialogs,
detail links, archive visibility, pagination, loading, retry and empty states.
The inbox and bell build internal links from recognized types and encoded IDs.
Dashboard and analytics use live current plans for the selected currency,
independent of historical report dates, category and account filters.
Both display counts, spent versus allocated amounts, utilization, overspending,
category breakdowns, a selectable prior-period comparison, savings progress,
deadlines, six months of deposits and withdrawals and relevant unread alerts.
The alert preview shares the bell's latest four items across currencies.
Analytics adds limit-versus-spending and target-versus-saved plots.
Recharts plots use numeric coordinates while labels, tooltips and table
alternatives format the API's exact decimal strings.

## 7. Step 7F — verification and integration

The dedicated backend file ran before the full backend regression. The
dedicated frontend unit file ran before all unit tests. The dedicated
Playwright file passed before the complete browser command was started.
Tests use disposable PostgreSQL, mail capture and temporary receipt storage.
No prior tests were skipped or removed to obtain a pass.

## 8. Migrations, backup and database verification

The linear chain from `0005_ledger_workflows` is `0006_budget_goals` →
`0007_goal_contrib_key` → `0008_planning_integrity` (single head).
The committed migrations extend existing rows, add three budget tables,
backfill legacy monthly periods and thresholds, add owner-scoped replay keys,
audit types, a cap and history indexes. The allocation trigger checks the
goal's own currency; a separate trigger protects immutable goal currency.

`alembic heads`, `alembic history` and `python -m tests.postgres` passed.
Fresh upgrade, downgrade to base and re-upgrade ran on disposable PostgreSQL
18.7 with zero drift and 30 then zero inserted defaults. A populated
0005 → head → 0005 → head test preserved user, account, ledger, budget, goal,
contribution and category data, including 29 February 2024 and a 73% threshold.

**Authorized local upgrade.** The private repository socket, data directory,
`fintrack_dev`, `fintrack_owner` and revision 0005 were checked first.
The 279,805-byte custom archive and SHA-256 sidecar were stored outside Git
with mode 0600 in a 0700 directory. `sha256sum --check --strict` and
`pg_restore --list` passed. A single-transaction isolated restore matched
the original schema, revision, grants and data. Its upgrade rehearsal passed.

The owner applied the three revisions in one forward transaction. Checks
included runtime grants, `command.check` and old row digests before commit.
Post-commit results matched a fresh restore across 30 original application
tables and 327 original columns. The one local user and all 30 active
defaults were preserved. No fixture rows were inserted there.

The recovery pass confirmed the existing head by read-only queries:
**33 application tables, 370 columns, 64 foreign keys**, plus Alembic's
table. The private socket serves `fintrack_app` with CRUD on the 33 tables,
SELECT only on `alembic_version` and no schema or database creation privileges.
The authorized upgrade was not repeated. See [recovery](MIGRATIONS.md#existing-private-cluster).

## 9. API contracts and local services

The [API reference](API_REFERENCE.md#budgets-and-savings-goals) matches
**24 operations on 18 paths** in the restarted server's OpenAPI document.
Lists default to 50 rows. Period history returns 24 per page and contribution
history 50. Budget summary prioritizes an overall budget over overlapping
category budgets; otherwise it sums eligible category plans. Goal summary
uses non-archived goals and includes up to five active targets, upcoming
deadlines first. Its `as_of` and `contribution_trend` use the owner's local
calendar. Both summaries are scoped to one currency.

The local launcher served `/docs`, `/openapi.json`, `/api/v1/health` and
`/api/v1/health/database` on port 8001 with HTTP 200. Anonymous planning
reads returned 401 with `no-store`. Port 5174 served `/`, `/dashboard`,
`/budgets`, `/goals` and `/analytics` with HTTP 200. Chrome confirmed the
four protected pages redirect to `/login` without rendering the workspace.
Eventify ports 5173 and 8000 were left alone.

## 10. Financial reconciliation

`test_step7_reconciliation` verified the same figures before and after a
budget, allocation, deposit, replay, withdrawal and alerts. The transaction
CSV was byte-identical. The browser independently checked finance summary,
dashboard and analytics after lifecycle edits and a replay.

| Disposable fixture | Before | After |
| --- | ---: | ---: |
| Income | ₹30,000.00 | ₹30,000.00 |
| Expenses | ₹9,500.00 | ₹9,500.00 |
| Bank / cash after internal transfer | ₹25,500 / ₹5,000 | ₹25,500 / ₹5,000 |
| Balance | ₹30,500.00 | ₹30,500.00 |
| Net worth | ₹30,500.00 | ₹30,500.00 |
| Net cash flow / net savings | ₹20,500.00 | ₹20,500.00 |
| Savings rate | 68.33% | 68.33% |
| Transactions / transfers | 5 / 1 | 5 / 1 |

The backend fixture left ₹45.00 allocated; the browser fixture left ₹449.95.
Neither allocation was counted as a transaction, expense or additional asset.
Archiving both plans removed them from the summaries and preserved the CSV,
bank and cash balances and other totals. Separate cases verify ₹10.05 against
a ₹10 limit, a ₹0.05 overrun at 100.50%, plus void, refund and currency exclusions.

## 11. Backend tests

From `backend/` using `.venv`: `python -m pip check`, `python -m ruff check .`
and `python -m ruff format --check .` passed (142 Python files formatted).
`FINTRACK_BENCHMARK=1 .venv/bin/python -m pytest -q -s --log-disable=fintrack
--tb=short tests/test_budgets_goals.py` passed **22 in 44.30s**.
`python -m pytest -q` then passed **182 in 134.61s**, with no skips.
The expanded query test checks SQLAlchemy SELECT types, including analytics
CTEs beginning with `WITH`, and retains the original planning SELECT checks
and statement limits.

## 12. Frontend tests and build

From `frontend/`, `npm ls --depth=0`, `npm run lint`, `npm test --
src/test/planning.test.jsx` (**14 passed**), `npm test` (**37 passed in six
files**) and `npm run build` passed with no Recharts sizing warnings. Dedicated
tests cover civil calendar dates, thresholds, precise edits, archived splits,
compatible accounts, double submission, changed drafts, owner separation, safe
inbox links, rollover history, goal lifecycle, authentication failure, cached
summaries, error/retry, empty states and four rendered charts with exact-decimal
data tables. The unit environment supplies dialog, content-box (`clientWidth`
and `clientHeight`) and `matchMedia` listener shims; Chrome verifies native
behavior.
Chrome loaded the production Vite preview on a separate loopback port using
the allowed application origin. The public entry and signed-out redirects
for budgets, goals, dashboard and analytics passed with no console errors
or warnings.

## 13. Playwright

`npm run test:e2e -- e2e/step7.spec.js` passed **6/6 in 4.6 minutes**; the
full browser regression passed **20/20** locally and in GitHub Actions.

Before the expanded acceptance checks, the recovered version passed 4
dedicated scenarios and 18 full-suite scenarios locally. Run `50875742627`
then caught `net::ERR_ABORTED` on `/api/v1/notifications` when filters
changed while an inbox read was still in flight. The inbox now exposes
its fetching state through `aria-busy`; the scenario waits for a settled
read and verifies the unfiltered and filtered records. The failed-request,
console and HTTP assertions remain enabled. Preference saves invalidate
only scoped inbox and alert queries, preventing unfiltered notification
aborts (`50974923182`), measured benchmark circuits wait for background
refreshes before navigation, and the workspace menu closes only on a return
to desktop so the 360px keyboard test remains stable (`50971151576`).

The expanded `e2e/step7.spec.js` covers:

- Real ledger reconciliation, create/edit/archive/restore, category splits,
  validation, alert preferences and deduplication, goal completion, replay,
  withdrawal, automatic reopening and the inbox's deep links.
- Foreign budget and goal URLs opened by a second verified browser owner.
  Both return a private 404 and reveal no record names.
- Navigation and rendered amounts with 10,000 disposable expenses.
- Expired-period rollover, a replay of the same end date, a deliberately
  injected 503, retry and signed-out redirects.
- A complete responsive and accessibility circuit in each theme.

## 14. Accessibility and responsive design

The expanded test caught a clipped expense-category legend at 1024px in
both themes. The layout now stacks the legend when the panel's own content
width is at most 480px. The goal link test uses the exact accessible name
and verifies that its achievement notification links to the same record.

Each width/theme pair checks both resources in five states: list, create form,
detail with an expanded chart table, allocation or contribution dialog and
archive confirmation. Dashboard and analytics add two scans with the
contribution table open. Each scan also checks document and element bounds.
Keyboard checks include Enter, Tab, the visible focus outline, arrow-key
tooltips, Escape and focus return to the opener. The form checks include a
duplicate-threshold error with `role="alert"`. Axe examines labels, headings,
tables, controls, ARIA and text contrast. Toast text `#f8fafc` on `#111827`
measured **16.96:1** in both themes.

Results for the dedicated run, at 900px height. Each cell reports Axe
scans passed and the number of horizontal overflows detected. Keyboard,
navigation and dialog checks passed in every cell.

| Width | Light: scans / overflows | Dark: scans / overflows |
| ---: | ---: | ---: |
| 320px | 12/12 · 0 | 12/12 · 0 |
| 360px | 12/12 · 0 | 12/12 · 0 |
| 375px | 12/12 · 0 | 12/12 · 0 |
| 390px | 12/12 · 0 | 12/12 · 0 |
| 768px | 12/12 · 0 | 12/12 · 0 |
| 1024px | 12/12 · 0 | 12/12 · 0 |
| 1440px | 12/12 · 0 | 12/12 · 0 |

**168 scans, zero Axe violations, zero detected overflows.** The checks
cover Chrome and automated accessibility rules. They do not measure a
screen-reader user's experience.

## 15. Security and owner isolation

Tests cover anonymous and unverified sessions, foreign ownership including
administrators, rejected CSRF headers and origins, no-store responses, 429
limits, audit metadata, invalid amounts, currency mismatch, linked accounts
and database guards. Concurrent deposits against the same available funds
allowed one reservation. Concurrent identical contribution requests returned
one allocation. Rollover retries produced one successor. Tests cover
owner-scoped monthly trends, archived reservations, preservation of later
withdrawals and failed session refresh without replaying a private write.
See [security](SECURITY.md).

## 16. Performance

`test_bounded_planning_queries` inserted 10,000 disposable expenses across
30 days at ₹0.25 each, ran `ANALYZE` and measured authenticated HTTPX/ASGI
requests against three budgets, a populated split and ten goals. The balance
was ₹7,500 after ₹2,500 in spending. Writes alternate allocation amounts
and roll successive expired daily periods with a ₹10.25 cap. Timings include
session checks and serialization, excluding fixture generation and network
latency. One warm-up per operation, then 20 sequential samples: median and
nearest-rank p95 (19th sorted sample). Statement and byte counts are from
the last sample; a driver batch counts as one execution.

| Operation | SQL | Response bytes | Median ms | p95 ms |
| --- | ---: | ---: | ---: | ---: |
| Budgets with actuals | 6 | 1,761 | 73.61 | 86.02 |
| Budget summary | 7 | 1,953 | 73.55 | 85.14 |
| Spending comparison and daily trend | 7 | 1,837 | 46.76 | 50.94 |
| Category allocations with actuals | 5 | 293 | 38.29 | 41.64 |
| Goals with progress | 5 | 4,501 | 31.95 | 34.99 |
| Goal summary and contributions by month | 6 | 2,799 | 34.33 | 38.85 |
| Contribution history | 4 | 306 | 27.30 | 28.97 |
| Dashboard | 13 | 13,238 | 152.58 | 173.35 |
| Analytics, last 30 days | 9 | 13,993 | 98.64 | 104.83 |
| Replace allocations | 11 | 293 | 51.89 | 61.74 |
| Close and roll a period | 19 | 594 | 66.58 | 70.73 |

**Plan review.** Replayed captured reads with bound parameters under
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` in a read-only transaction.
The grouped budget aggregate used `ix_transactions_account_id_transaction_date`
and produced two spending groups (49.344 ms for list, 32.938 ms for summary).
The empty previous window used the owner/type/date index (0.088 ms).
The full-window daily sort produced 30 rows in 9.913 ms and the allocation
aggregate one row in 8.162 ms. Both touched 207 cached blocks. Goal progress,
monthly totals and history used `ix_goal_entries_history` (0.063–0.239 ms).
The dashboard's five recent items took 21.402 ms and 20,210 shared hits;
the 30-day analytics flow sort took 9.447 ms. Those plans and the grouped
budget join are worth watching as ledger size and the number of plans grow.

**Rendering.** A second isolated 10,000-entry fixture used the same amounts
and date distribution, three budgets, ten goals and ₹502.50 saved. Chrome
loaded the authenticated Vite development workspace. Playwright recorded
`performance.mark` on the navigation click, verified the amounts and
articles or chart surfaces, then measured after two animation frames.
After one untimed circuit, the dedicated run made 20 circuits with normal
TanStack Query caching. These end-to-end timings include test-driver overhead
and any stale-data refreshes. The backend regression had already finished.

| View | Median ms | p95 ms |
| --- | ---: | ---: |
| Budgets | 77.8 | 125.6 |
| Savings goals | 93.3 | 142.6 |
| Analytics | 326.8 | 410.3 |
| Dashboard | 159.1 | 276.5 |

Vite production files, measured individually with Node `gzipSync` at level 9.
Shared chunks are included in totals; the full set is not downloaded on each
route.

| Asset | Raw bytes | Gzip bytes |
| --- | ---: | ---: |
| Budgets | 10,952 | 3,637 |
| Goals | 8,130 | 2,772 |
| PlanningOverview | 82,042 | 22,770 |
| PlanningPlot | 329,987 | 92,217 |
| Entry plus five module preloads | 501,000 | 162,173 |
| All 41 JS assets | 1,328,018 | 421,014 |
| All three CSS assets | 47,269 | 13,062 |

## 17. Documentation

Updated the [README](../README.md), [roadmap](DEVELOPMENT_ROADMAP.md),
[checklist](FEATURE_CHECKLIST.md), [API](API_REFERENCE.md),
[architecture](ARCHITECTURE.md), [database](DATABASE.md), [database setup](DATABASE_SETUP.md),
[schema](DATABASE_SCHEMA.md), [ER diagram](ER_DIAGRAM.md), [migrations](MIGRATIONS.md),
[security](SECURITY.md), [calculations](FINANCIAL_CALCULATIONS.md),
[workspace and scheduler guide](FINANCIAL_MANAGEMENT.md), [testing](TESTING.md),
[setup](SETUP.md) and [deployment reference](DEPLOYMENT.md).
Compared the ER diagram with all 64 SQLAlchemy foreign-key relationships.
Checked Step 7 paths and credential patterns; candidate matches were existing
test fixtures. Backups, keys, environment files, database contents, receipts,
mail, build output and browser artifacts are excluded from the release.

## 18. Git synchronization

Repository-specific auto-sync was paused throughout development; the service
remains enabled for other repositories. An independent writer pushed commits
during the pause, including `9297dfd` with the staged chart-sizing test fix.
No history was rewritten. Publication used the existing `origin/main` branch
and fast-forward pushes only. Before publication, `HEAD`, `origin/main` and
`git ls-remote origin refs/heads/main` were compared, and all changed files
were checked for credentials, private keys, backups and financial artifacts.
The single fixture credential pattern in `backend/tests/test_database.py` is
the existing `example` URL used by tests.

## 19. GitHub Actions and exact SHA

The [workflow](../.github/workflows/ci.yml) runs Backend and Frontend,
then Browser E2E. [Exact-revision checks](TESTING.md#verify-a-published-revision)
compare the live remote and `headSha` and check the conclusion of every job.

For the final implementation revision `9297dfdc0c234de4f11c5ab433ac70e8c16c5a9d`,
CI run [50995776257](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50995776257)
passed all three required jobs:

| Job | Job ID | Conclusion |
| --- | --- | --- |
| Backend | 157436836793 | success |
| Frontend | 157436821977 | success |
| Browser E2E | 157438098361 | success |

The preceding revision `1aff99583824e59bec4e602ac50d939d90e9dcfe` also passed
all three jobs in run [50977842037](https://github.com/Vinay9686803463/FinTrack-AI/actions/runs/50977842037)
(jobs `157378529174`, `157378529507`, `157379592187`). The final documentation
commit has the same application tree as `9297dfd`; its exact head SHA is
verified with the same workflow and exact-revision check before resuming
repository-specific auto-sync.

## 20. Limitations and final status

Planning uses separate currencies, with no exchange-rate conversion. Goal
allocations track earmarked funds; subsequent ledger spending remains
possible. Eligibility is checked again at deposit time. Rollover is explicit;
scheduled checks require invocation of the existing trusted worker. The
verification scope was local and GitHub Actions. No deployment, Neon changes,
persistent reset or downgrade, real email or Step 8 work was performed.

**STEP 7 — COMPLETE, PUSHED AND CI VERIFIED.** All 20 sections, 182 backend
tests, 37 frontend tests, 20 browser scenarios, migration rehearsals,
financial reconciliation, 10,000-transaction benchmarks and accessibility
checks passed on the published revision.
