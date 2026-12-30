# Local verification

Use the pinned dependencies and system prerequisites in [setup](SETUP.md).
Install PostgreSQL 15+ server tools, DejaVu Sans or Noto Sans, and local Chrome
or the Playwright Chromium binary. Use the project virtual environment.

## Backend

From `backend/`:

```bash
.venv/bin/python -m pip check
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m pytest -v tests/test_budgets_goals.py
.venv/bin/python -m pytest -v
.venv/bin/alembic heads
.venv/bin/alembic history
.venv/bin/python -m tests.postgres
```

`tests.postgres` uses private sockets and fresh databases. It runs upgrade,
schema comparison, downgrade to base, re-upgrade, another comparison and two
seed passes. The expected head is `0011_receipt_hash_and_extraction` with 35
application tables plus Alembic (36 total reported) and 30 defaults (30
inserted, then zero). For the Step 10 local release gate, run
`backend/scripts/verify_step10.sh` from any directory; it uses the existing
`backend/.venv`, isolates test databases, fails on skipped tests and never
commits, pushes, deploys or resets data. See [Step 10 report](STEP_10_REPORT.md).
`test_database.py`
also checks an upgrade with a populated 0003 ledger. The dedicated Step 7
file runs first. It includes a populated 0005 → head → 0005 → head check,
boundary dates, expense eligibility, allocations, scheduler retries, goal
lifecycle, concurrent reservations, authorization and transaction CSV reconciliation.

`tests/test_workflows.py` covers date anchors and multipliers, local days and
trials, limits and retries on automatic processing, racing confirmations,
archived links, currency isolation, payment links, notification deduplication,
expired previews, duplicate and bulk decisions, rollback, authorization and
download limits. `test_reconciliation` checks actual ledger counts, summary
and analytics APIs, parsed CSV and extracted PDF text against both
[financial fixtures](FINANCIAL_CALCULATIONS.md#scheduled-and-imported-entries).

For the large-ledger measurements:

```bash
.venv/bin/python -m pytest -q -s tests/test_workflows.py::test_large_workflow_budget
FINTRACK_BENCHMARK=1 .venv/bin/python -m pytest -q -s --log-disable=fintrack tests/test_budgets_goals.py::test_bounded_planning_queries
```

Each test inserts **10,000** transactions (365 days for workflows, 30 for planning)
in disposable PostgreSQL, updates planner statistics and measures authenticated ASGI requests
through HTTPX. Output includes elapsed time, response bytes and SQLAlchemy
`before_cursor_execute` events (a driver batch counts as one execution).
Assertions cover result sizes, query budgets, oversize rejection, batch count
and final balance. Wall time includes validation and serialization, excludes
fixture generation and network latency and varies by host. See the
[Step 6 measurements](STEP_6_REPORT.md#17-performance-measurements) and
[Step 7 results](STEP_7_REPORT.md) for the measured requests.

`FINTRACK_BENCHMARK=1` takes one warm-up plus 20 samples per endpoint,
reports the median and nearest-rank p95, and runs captured aggregate reads
with `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` in a read-only transaction.
Writes alternate split amounts and advance distinct expired daily periods.
The normal regression uses a warm-up and one measured request per operation
and enforces the same read query counts and reconciliation checks.

## Frontend and browser

From `frontend/`, run the dedicated file before the full suite:

```bash
npm ls --depth=0
npm run lint
npm test -- src/test/planning.test.jsx
npm test
npm run build
npm run test:e2e -- e2e/step7.spec.js
npm run test:e2e
```

Vitest covers form behavior, decimal strings, confirmation, safe notification
links and report filters. `backend/tests/browser.py` provisions a separate
private cluster, a local mailbox, temporary receipts, an ephemeral loopback
API and Vite at `127.0.0.1:5184`. The browser signs up and verifies test users
through real requests. Run browser jobs sequentially because they share 5184.

For [tab session behavior](AUTHENTICATION.md#client-session-behavior), run
`npm run test:e2e -- e2e/auth.spec.js e2e/logout.spec.js e2e/tab-session.spec.js`.
These specs close and open actual tabs in one cookie jar, reload two accounts,
and check both Remember me settings, rotation, logout and revocation. They also
simulate restored storage, persisted page events and an expired refresh response.
The Google chooser is intercepted by Playwright and the test API substitutes
the provider exchange. The actual FinTrack start, callback, signed flow, refresh
and logout use the isolated API. Backend tests separately validate signed mock
Google ID tokens and exercise real session expiry against disposable PostgreSQL.

For a browser restart check, use a disposable browser profile, the production
build and a test account on an isolated API. Enable “Continue where you left
off”, sign in with Remember me checked, reload `/dashboard`, quit the browser
and reopen that profile. Confirm the restored document redirects to `/login`
without showing the workspace or calling `/auth/refresh`. Inspect the original
navigation entry as well as the final URL: a restored document may come from
the browser cache without an HTTP request for `/dashboard`. Repeat with a
normal back/forward-cache navigation. Chrome 159 on Linux required sign-in
in both checks on 2026-12-30, including a restart that retained the cookie.

`step7.spec.js` uses real authenticated fixture requests, planning dialogs,
notification preferences and detail links, an exact contribution replay,
rollover, dashboard totals, analytics and foreign links in a second session.
An isolated benchmark owner has the same synthetic 10,000-row expense
fixture as the API measurement. Playwright times 20 warm navigations per
view, from link activation through the rendered content checks and two
animation frames, after an untimed pass. One deliberately injected 503
checks the loading/error/retry path. Two theme scenarios cover lists, charts,
forms, confirmations, focus return, toast colors, responsive navigation,
overflow and Axe at 320, 360, 375, 390, 768, 1024 and 1440 CSS pixels.
The dashboard and analytics scans include the expanded contribution table.
The dedicated file must pass before running the complete browser regression.

The Step 6 browser scenarios cover payments and authorized replays, dashboard
and analytics, downloads, mapping and explicit duplicate decisions, tags,
bulk voids, URL persistence, navigation and session expiry. Layout checks run
at 360, 390, 768, 1024 and 1440 CSS pixels, with keyboard focus restoration,
dark/light mode, Axe on all eight new pages at 360 and 1440, and console and
network monitoring. The full suite also exercises welcome/auth, two-owner
finance, receipts and Step 5 analytics. Automated scans supplement manual
assistive-technology testing.

For a read-only development smoke check, open `http://localhost:5174` in a
fresh browser context. Direct visits to `/dashboard` and each protected
[workflow route](FINANCIAL_MANAGEMENT.md#protected-browser-routes) should
lead to `/login`. On `http://localhost:8001`, check `/docs`, `/openapi.json`,
`/api/v1/health` and `/api/v1/health/database`. Use disposable data for writes.

## Verify a published revision

[CI](../.github/workflows/ci.yml) runs Backend and Frontend in parallel for
pushes and pull requests to `main`. Browser E2E requires both jobs. A new
push can cancel a previous run, so verify the SHA rather than relying on a
branch badge. From the repository root with GitHub CLI authenticated:

```bash
git status --short --branch --untracked-files=all
git rev-parse HEAD origin/main
git ls-remote origin refs/heads/main
gh run list --workflow ci.yml --event push --commit "$(git rev-parse HEAD)" --json databaseId,headSha,status,conclusion
gh run view "$RUN_ID" --json headSha,status,conclusion,jobs --jq '{headSha,status,conclusion,jobs:[.jobs[]|{name,conclusion}]}'
```

Set `RUN_ID` to the matching `databaseId` before the last command. Verify a
clean worktree, matching local, tracking, remote and workflow SHAs, and
`success` for the completed run and each of the three jobs.
