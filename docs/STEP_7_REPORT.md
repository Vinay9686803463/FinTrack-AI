# Step 7 — Budget and financial goal management

Verification date: 22 December 2026 (India). This report supersedes the
premature completion claim in earlier revisions. **Release checks in progress**:
the dedicated suites and local upgrade passed; full browser regression,
publication and exact-revision CI remain.

## 1. Repository and checkpoints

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

An independent writer published `539baaa` and `69048f7` during the reported
pause. The local tree, index, history and remote tip were reconciled before
continuing. No history was rewritten.

## 2. Migration chain and disposable verification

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

## 3. Authorized local upgrade and recovery

Verified the private repository socket, expected data directory, no TCP
listener, `fintrack_dev`, `fintrack_owner`, PostgreSQL 18.7 and revision 0005.
Reviewed the three migrations, blocked competing writes and created a fresh
`pg_dump -Fc` outside Git in the private FinTrack backup directory (0700).
The archive and SHA-256 sidecar are 0600. `sha256sum --check --strict` and
`pg_restore --list` passed. An isolated, single-transaction restore matched
the original schema, revision, grants and data. Its upgrade rehearsal passed.

Applied only forward changes with `command.upgrade` on the verified local
owner connection, granted CRUD on the three new tables, ran `command.check`
and verified the old columns and row digests before commit. Post-commit
checks matched a fresh restore across all 30 original application tables and
327 original columns. The one local user and all 30 active defaults were
preserved; no fixture records were inserted. The head has **33 application
tables, 370 columns, 64 foreign keys**, plus Alembic's table. No drift.

`fintrack_app` has SELECT, INSERT, UPDATE and DELETE on the application tables,
only SELECT on `alembic_version`, and no schema/database creation or server
settings privileges. The initial runtime probe correctly could not read
`data_directory`; verified it as owner and repeated the application check
with a direct, read-only runtime connection. Using non-pooled connections
also resolved a temporary restore database cleanup conflict. See the
[recovery procedure](MIGRATIONS.md#existing-private-cluster).

## 4. Step 7A — budget management

`budget_service.py` and the verified budgets router support overall and
expense-category limits, five period types, archive and restore. Inclusive
owner-local periods, currency and scope define overlap checks. Concurrent
overlapping creates yield one success and one conflict. Historical expenses
remain visible when the corresponding category is archived. Transfers,
voids, other owners, other currencies and income-classified refunds do not
consume the limit.

## 5. Step 7B — splits, trends and rollover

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

## 6. Step 7C — alerts and notifications

Default thresholds are 50/75/90/100%. Threshold comparisons use unrounded
amounts. Overspending is strictly above the limit. Both in-app and budget
preferences must allow alerts. The inbox check, trusted one-shot scheduler
and rollover close use owner/window/threshold or overspending identities.
The partial unique index retains deduplication after dismissal. The
disposable scheduler test created seven alerts, then zero on retry.
The live scheduler was not invoked.

## 7. Step 7D — savings goals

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

## 8. Step 7E — protected workspace

Extended the initial pages with the shared `usePlanning` hook, owner-scoped
TanStack Query keys, cancellation, mutation invalidation and `useRequestKey`.
The protected `/budgets` and `/goals` pages support validated native dialogs,
detail links, archive visibility, pagination, loading, retry and empty states.
The inbox and bell build internal links from recognized types and encoded IDs.
Dashboard and analytics use live current plans for the selected currency,
independent of historical report dates, category and account filters.
Recharts plots use numeric coordinates while labels, tooltips and table
alternatives format the API's exact decimal strings.

## 9. Step 7F — verification sequence

The dedicated backend file ran before the full backend regression. The
dedicated frontend unit file ran before all unit tests. The dedicated
Playwright file passed before the complete browser command was started.
Tests use disposable PostgreSQL, mail capture and temporary receipt storage.
No prior tests were skipped or removed to obtain a pass.

## 10. API contracts

The [API reference](API_REFERENCE.md#budgets-and-savings-goals) matches
**24 operations on 18 paths** in the restarted server's OpenAPI document.
Lists default to 50 rows. Period history returns 24 per page and contribution
history 50. Budget summary prioritizes an overall budget over overlapping
category budgets; otherwise it sums eligible category plans. Goal summary
uses non-archived goals and includes up to five active targets. Both
summaries are scoped to one currency.

## 11. Financial reconciliation

`test_step7_reconciliation` verified the same figures before and after a
budget, allocation, deposit, replay, withdrawal and alerts. The transaction
CSV was byte-identical. The browser independently checked finance summary,
dashboard and analytics after lifecycle edits and a replay.

| Disposable fixture | Before | After |
| --- | ---: | ---: |
| Income | ₹30,000.00 | ₹30,000.00 |
| Expenses | ₹9,500.00 | ₹9,500.00 |
| Balance | ₹30,500.00 | ₹30,500.00 |
| Net worth | ₹30,500.00 | ₹30,500.00 |
| Net savings | ₹20,500.00 | ₹20,500.00 |
| Savings rate | 68.33% | 68.33% |
| Transactions / transfers | 5 / 1 | 5 / 1 |

The backend fixture left ₹45.00 allocated; the browser fixture left ₹449.95.
Neither allocation was counted as a transaction, expense or additional asset.

## 12. Backend results

From `backend/` using `.venv`: `python -m pip check`, `python -m ruff check .`
and `python -m ruff format --check .` passed. `python -m pytest -v
tests/test_budgets_goals.py` passed **20 in 29.84s**. An initial invalid login
fixture was corrected and a redundant comparison query removed to meet the
original seven-query bound. `python -m pytest -v --tb=short` passed **180
in 171.50s**, including all previous regression coverage.

## 13. Frontend results

From `frontend/`, `npm ls --depth=0`, `npm run lint`, `npm test --
src/test/planning.test.jsx` (**8 passed**), `npm test` (**31 passed in six
files**) and `npm run build` passed. Dedicated tests cover civil calendar
dates, thresholds, precise edits, archived splits, compatible accounts,
double submission, changed drafts, query separation and safe inbox links.
The unit environment uses a dialog shim; Chrome verifies native behavior.

## 14. Browser results

`npm run test:e2e -- e2e/step7.spec.js` passed **4 in 2.9 minutes**.
Repaired argument forwarding, waited for the enabled keyboard trigger and
used role-specific locators for selects and links also present in chart
labels. Workflows include contribution replay, automatic completion and
reopening, alert preferences and deduplication, deep links, rollover,
signed-out redirects, and a deliberately injected 503 followed by retry.
`npm run test:e2e` is the remaining local check.

## 15. Responsive design and accessibility

Tested dark and light modes at **360, 390, 768, 1024 and 1440 CSS pixels**.
Two resources × five widths × two themes × five states (list, create form,
detail/chart, allocation or contribution dialog, archive confirmation)
produced 100 Axe scans in the dedicated run. No violations or detected
horizontal overflow. Checks covered mobile navigation, keyboard activation,
Tab, chart arrow keys, Escape, focus return and toast colors. Text `#f8fafc`
on `#111827` measured **16.96:1**. No unexpected console or API failures.

## 16. Security and isolation

Tests cover anonymous and unverified sessions, foreign ownership including
administrators, rejected CSRF headers and origins, no-store responses, 429
limits, audit metadata, invalid amounts, currency mismatch, linked accounts
and database guards. Concurrent deposits against the same available funds
allowed one reservation. Concurrent identical contribution requests returned
one allocation. Rollover retries produced one successor. See [security](SECURITY.md).

## 17. Performance and production bundle

`test_bounded_planning_queries` inserted 10,000 disposable expenses across
30 days, analyzed the table and measured authenticated HTTPX/ASGI reads
against three budgets and ten goals. These single observations include
session checks and serialization. The statements were SELECTs only.

| Endpoint | SQL | Response bytes | ms |
| --- | ---: | ---: | ---: |
| Budgets | 6 | 1,762 | 85.12 |
| Budget summary | 7 | 1,954 | 79.45 |
| Comparison | 7 | 1,837 | 53.97 |
| Empty allocations | 5 | 2 | 49.75 |
| Goals | 5 | 4,501 | 38.78 |
| Goal summary | 6 | 2,381 | 58.66 |
| Contribution history | 4 | 306 | 55.01 |

Vite production files, measured individually with Node `gzipSync`. Shared
chunks are included in totals; the full set is not downloaded on each route.

| Asset | Raw bytes | Gzip bytes |
| --- | ---: | ---: |
| Budgets | 11,065 | 3,651 |
| Goals | 8,130 | 2,774 |
| PlanningOverview | 78,954 | 22,003 |
| PlanningPlot | 329,772 | 92,331 |
| Entry plus five module preloads | 500,991 | 162,424 |
| All 41 JS assets | 1,324,644 | 420,728 |
| All three CSS assets | 47,119 | 13,057 |

## 18. Local services

Restarted the FinTrack launcher on `127.0.0.1:8001` after the migration.
`/docs`, `/openapi.json`, `/api/v1/health` and `/api/v1/health/database`
returned 200; the database reported connected. Anonymous budgets and goals
API reads returned 401 with `no-store`. Port 5174 served `/`, `/dashboard`,
`/budgets` and `/goals` with HTTP 200. Chrome verified sign-in redirects
for the protected pages and `/analytics`. A separate real Vite preview
verified the built welcome and signed-out planning routes with zero console
errors. Ports 5173 and 8000 were left to Eventify.

## 19. Documentation and repository hygiene

Updated the README, roadmap, feature checklist, API, architecture, database
setup, schema, ER diagram, migrations, security, financial calculations,
workspace and scheduler guide, testing, setup and deployment references.
Compared the ER diagram with all 64 SQLAlchemy foreign-key relationships.
Checked Step 7 paths and credential patterns; candidate matches were existing
test fixtures. Backups, keys, environment files, database contents, receipts,
mail, build output and browser artifacts are excluded from the release.

## 20. Release status and operational limits

The backend is published at `69048f7`. Frontend integration and the report
are pending full browser verification, commit, push and CI. Next: verify the
final tip against `origin/main`, all three jobs for that SHA and the clean
worktree before resuming repository monitoring.

Planning uses separate currencies, with no exchange-rate conversion. Goal
allocations track earmarked funds; subsequent ledger spending remains
possible. Eligibility is checked again at deposit time. Rollover is explicit;
scheduled checks require invocation of the existing trusted worker. The
verification scope was local and GitHub Actions. No deployment, Neon changes,
persistent reset or downgrade, real email or Step 8 work was performed.
