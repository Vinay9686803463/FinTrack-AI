# Step 9 Report

## Scope completed in this checkpoint
- **Step 9A — Authentication and session security audit** (code review + existing automated regression verification).
- **Step 9B — API security hardening audit** (code review + existing automated regression verification).
- **Step 9C — PostgreSQL database optimization audit** (isolated benchmarks, measured query review, and regression verification).
- Steps 9D–9G: **not started**.

## Actual starting repository state
- Repo: `/home/vinay/Windows File/1DI24CS087/FinTrack-AI`
- Branch: `main`
- Baseline commit (verified): `3a7346f2857f3df00adbaa0fcf9756feab9aa689` (`HEAD == origin/main`, `0/0` ahead/behind)
- Working tree: clean at reconciliation (no local changes, no stash/reset/force-push)
- Worktree note: unrelated detached worktree exists at `/home/vinay/.local/share/kilo/worktree-pool/fintrack-ai-3c59ecbb165a/reminiscent-bagpipe` (not modified).
- Step 8J reverse patch check: **not run** (no patch file found in repo).

## Audited files / flows
- `backend/app/core/security.py` — Argon2id hashing, password validation, access JWT issue/validation.
- `backend/app/core/config.py` — secret/CORS/cookie/HTTPS/rate-limit/token-lifetime settings and production guards.
- `backend/app/core/rate_limit.py` — fixed-window limiter, hashed subjects, Redis requirement outside dev/test.
- `backend/app/api/dependencies.py` — CSRF Origin+header guard, bearer auth, active-session DB check, verified/admin guards.
- `backend/app/api/v1/endpoints/auth.py` — register/login/refresh/logout/logout-all/sessions/verify/resend/forgot/reset/change/google endpoints and throttling.
- `backend/app/services/auth_service.py` — registration anti-enumeration/race handling, login verification/rehash, link issuance, password confirm/replace, session revocation.
- `backend/app/services/token_service.py` — refresh cookie handling, link issue/consume, session issue/rotate, replay detection.
- `backend/app/repositories/token_repository.py` — token locking, link invalidation, active-session lookup, revocation.
- `backend/app/services/google_auth_service.py` — PKCE/state/nonce flow cookie, token exchange, ID token claim validation, account linking/creation rules.
- `backend/app/models/refresh_token.py`, `backend/app/models/user.py` — token/session and user constraints.
- Tests reviewed: `backend/tests/test_auth.py`, `backend/tests/test_google.py`, `backend/tests/auth_helpers.py`.

## Confirmed security findings
- **No critical/high exploitable vulnerability confirmed** in Step 9A audited flows.
- **Medium (informational/hardening, not fixed in code):** Google account-link path relies on DB uniqueness for `google_id` conflicts; callback catches exception and returns sanitized denied redirect (safe, no secret leak) but not an explicit conflict category. No change made (low risk, avoids behavior change).
- **Low (informational):** Access JWTs remain cryptographically valid until expiry, but revoked/inactive sessions are rejected because auth checks active DB session on each request. Accepted by design with short access TTL.

## Existing controls requiring no modification
- Argon2id password hashing (`PasswordHasher` ID params) + dummy-hash verify path.
- Strict password policy and anti-enumeration login/register/reset/resend responses.
- JWT access tokens signed with configured HS256 key; strict issuer/audience/required-claims/type/exp>iat/jti validation.
- Refresh rotation with locked token read, one live token per session (partial unique index), replay detection revoking session and auditing denied reuse; concurrent refresh handled safely.
- Session revocation on logout/logout-all/password reset/password change; cookie cleared.
- CSRF defense: exact Origin allowlist + required `X-FinTrack-CSRF: 1` for non-safe methods.
- Rate limiting on auth-sensitive endpoints (IP/email/session scopes); shared limiter required outside dev/test.
- Google OAuth: PKCE S256, signed state/nonce flow cookie (HttpOnly, path-scoped, short expiry), state/nonce validation, RS256 ID token signature/issuer/audience/azp/email_verified checks, verified same-email link requirement, registration policy enforcement.

## Implemented fixes
- None (no confirmed vulnerability required a code fix in this checkpoint).

## Regression tests added
- None added (existing `test_auth.py`/`test_google.py` already cover rotation/replay/race, session revocation/logout-all, CSRF/origin/cookie, enumeration/rate limits, reset/change revocation, Google state/claims/signature/link/flow failures).

## Actual test results
- Targeted: `python -m pytest -q tests/test_auth.py tests/test_google.py` → **25 passed** (35.77s).
- Backend quality gates: `python -m pip check` → **No broken requirements found**; `python -m ruff check .` → **All checks passed**; `python -m ruff format --check .` → **188 files already formatted**.
- Full backend: `python -m pytest -q` → **384 passed in 277.93s (0:04:37)**.

## Remaining limitations (9A)
- No code hardening changes applied for Step 9A (audit-only checkpoint).
- No live Google/SMTP/Upstash/Neon verification.
- Step 8J reverse patch compatibility check not executed (patch file not present).

## Step 9A completion status
- **Step 9A complete (audit + verification checkpoint).** No confirmed exploitable auth/session vulnerability required a code fix. Full backend verification passed.

---

## Step 9B — API Security Hardening (this checkpoint)

### Baseline reconciliation
- Actual repo state verified: `HEAD=origin/main=fa28a2a6cc3cb25b6913593c551aa510361e74a0`, branch `main`, `0/0` ahead/behind, clean worktree at start.
- Note: this differs from the earlier user-stated baseline `3a7346f...`; no reset/discard performed. All work preserved.

### API endpoint inventory (source: `app/api/v1/endpoints/*`)
- **Public/unauthenticated (by design):** `GET /v1/health`, `GET /v1/health/database` (health), `GET /v1/auth/config`, `POST /v1/auth/register`, `POST /v1/auth/login`, `POST /v1/auth/refresh`, `POST /v1/auth/verify-email`, `POST /v1/auth/resend-verification`, `POST /v1/auth/forgot-password`, `POST /v1/auth/reset-password`, `GET /v1/auth/google`, `GET /v1/auth/google/callback` (state/nonce/PKCE protected). Auth endpoints still enforce CSRF origin/header on non-safe methods and rate limits.
- **Authenticated (session/verified user):** auth me/sessions/logout/change-password/google link; profile/settings; accounts/categories/tags/transactions/transfers/budgets/goals/schedules/bills/notifications/receipts/analytics/forecast/anomaly/savings/AI/reports+exports/imports. All use `Verified` dependency (active+verified) and router/endpoint CSRF dependencies where configured.
- **Owner-scoped:** financial/AI/receipt/import/report resources queried by authenticated user id through service/repository ownership filters (`owned()`/record lookups / user_id scoped queries).
- **Administrator-only:** `GET /v1/admin/overview`, admin announcement/registration endpoints, `GET /v1/auth/admin-check` (require admin role guard).
- **External callback:** `GET /v1/auth/google/callback` (signed flow cookie + state/nonce/PKCE/ID-token validation).

### Controls verified (evidence)
- Authn/authz: `Verified`/`require_admin` dependencies; active DB session check in `get_current_user`.
- CSRF/CORS: exact Origin allowlist + `X-FinTrack-CSRF` for non-safe methods; allowlist configured in settings.
- Rate limiting: auth endpoints + workflow/receipt limits; hashed subjects.
- Input validation: Pydantic schemas (`extra=forbid` on auth inputs), typed UUID/path/query params, FastAPI validation.
- Uploads: receipt upload reads bounded bytes (`MAX_RECEIPT_BYTES+1`) and validates via receipt service/storage; owner-scoped access.
- Exports/reports: owner-scoped queries; CSV/XLSX formula-injection-safe escaping in export path (covered by tests).
- Error/log redaction: internal failure redaction covered by `tests/test_security.py`; sanitized auth/google failure handling.

### Findings (9B)
- **No new critical/high confirmed vulnerability fixed in this checkpoint.**
- **Medium (informational):** no explicit global request-body size middleware observed; uploads are bounded by endpoint/service checks. Recommend confirming reverse-proxy/body-size limits in deployment (Step 10).
- **Low (informational):** dependency vulnerability scanning not fully executed here (no new tool install); `pip check` passed (compatibility only).

### Regression tests added
- None added (existing coverage already includes auth/security, admin role guard, receipts, reports/exports owner isolation/unauthorized, workflows/finance ownership paths, AI endpoints).

### Verification (9B)
- Targeted: `python -m pytest -q tests/test_security.py tests/test_admin_api.py tests/test_receipts_api.py tests/test_reports_exports.py tests/test_ai_chat.py tests/test_ai_api.py tests/test_workflows.py tests/test_step4_finance.py` → **93 passed**.
- `python -m pip check` → pass; `ruff check .` → pass; `ruff format --check .` → pass.
- Full backend `python -m pytest -q` on fa28a2a: **384 passed in 248.09s (0:04:08)**.

### Step 9B status
- **Step 9B complete (evidence/audit checkpoint).** No new critical/high confirmed API security vulnerability required a code fix. Existing controls and regression coverage verified; no 9C–9G work started.

---

## Step 9C — PostgreSQL database optimization

### Actual starting state
- Repository: `/home/vinay/Windows File/1DI24CS087/FinTrack-AI`, branch `main`.
- `HEAD=e7161ce28faee3a4d1f24b4584a13dc9e3b823ed`; `origin/main=fa28a2a6cc3cb25b6913593c551aa510361e74a0`; ahead/behind `1/0`.
- Worktree was clean. No fetch was performed. The unrelated detached worktree was not modified.
- `git-auto-sync` was enabled at entry and was paused before development. It remains paused.
- Persistent `backend/.local-pg` reported no PostgreSQL response. It was not started or accessed.

### Architecture and schema
- PostgreSQL 18.7, isolated temporary cluster and database; final Alembic revision `0011_receipt_hash_and_extraction`.
- 35 application tables, 386 columns; 36 primary-key, 67 foreign-key, 31 unique, 93 check and 293 not-null constraints.
- 119 indexes: 63 composite, 4 partial and 72 unique (counts include the public Alembic version table indexes/constraints where applicable).
- Declared exact numeric shapes include `NUMERIC(14,2)`; 81 columns use `timestamp with time zone`. Ledger date fields remain date-only.
- SQLAlchemy metadata comparison (`alembic check`) reported no new upgrade operations. No migration was created.
- Owner-scoped composite foreign keys, monetary checks, same-currency transfer trigger, explicit delete behavior, idempotency constraints, receipt hash index and active notification/session indexes were inspected.

### Isolated synthetic benchmark
- Reproducible command: from `backend/`, `DEBUG=false .venv/bin/python scripts/benchmark_database.py`.
- Seed `20261226`; 12,000 transactions for the primary synthetic owner and 1,200 for an independent owner. The full data contains 13,200 transactions, 8 accounts in INR/USD, 16 categories, 320 transfers, budgets, goals, contributions, recurring payments, tags, receipt metadata and notifications.
- Four warmups and 25 measured calls per workload. The script performs `EXPLAIN (ANALYZE, BUFFERS)` in the disposable database and removes the temporary cluster on exit.
- Median and P95 are local database-backed application-function call times, including fetching and Python row shaping; they do not represent HTTP or browser latency.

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

### Findings and decision
- Dashboard balance query uses correlated transaction and transfer aggregates. Its transaction bitmap heap scan has four loops and 1,572 shared buffer hits; full plan execution was 7.233 ms.
- Transaction pagination uses `ix_transactions_user_id_transaction_date` backward, then a top-N sort; page plan execution was 1.078 ms with 573 shared buffer hits.
- Search combines owner and account/date indexes with a bitmap AND; 2,357 candidate rows yielded 24 text matches, with 5.634 ms plan execution and 1,284 shared buffer hits.
- Receipt and notification sequential scans were efficient at 2 and 200 rows respectively (0.017 ms and 0.087 ms plans). These scans are expected at this fixture size.
- A grouped balance query rewrite was tested, then reverted because PostgreSQL repeated account-scoped scans and plan execution increased to 14.529 ms with 1,598 shared buffer hits. No index or query change was retained.
- No N+1 query pattern was measured in the 15 workloads. AI context uses four fixed scoped reads; transaction listing uses two.
- No after-optimization numbers are claimed because no optimization passed the measured comparison. Full plans and fixture instructions are in [PERFORMANCE_BENCHMARKS.md](PERFORMANCE_BENCHMARKS.md); audit details are in [DATABASE_OPTIMIZATION.md](DATABASE_OPTIMIZATION.md).

### Financial integrity and verification
- Added a PostgreSQL regression test covering account-level balances, transfer source/destination amounts, voided entries and currency-separated totals using exact `Decimal` values. Existing tests cover owner isolation and concurrent ledger operations.
- Targeted backend result: `tests/test_finance.py` — **13 passed**.
- Full backend: `pip check` passed; `ruff check .` passed; `ruff format --check .` passed (189 files); `pytest -q` — **385 passed in 228.01s**.
- Browser finance regression: `npm run test:e2e -- e2e/finance.spec.js` — **2 passed**. It covered dashboard/account balances, transfers, financial history, owner isolation and responsive workflow views on the existing isolated browser harness.
- Frontend source was unchanged; frontend lint, Vitest and production build were not needed for this backend-only change.

### Step 9C status
- **Step 9C is complete as a benchmark and optimization audit with no retained database code or schema optimization.** The existing behavior passed targeted reconciliation tests, metadata comparison and all 15 workload measurements. Steps 9D–9G were not started.

---

## Step 9D — backend performance optimization

### Actual starting state and environment
- Started at `9a31f043d145dd6ca8b7684809312a025126cae1`, branch `main`, two commits ahead of `origin/main=fa28a2a6cc3cb25b6913593c551aa510361e74a0`; working tree was clean. Auto-sync was paused and remains paused.
- Persistent `backend/.local-pg` had no `postmaster.pid`; the development PostgreSQL cluster was not running and was not started.
- New reproducible HTTP benchmark: [backend/scripts/benchmark_api.py](../backend/scripts/benchmark_api.py). It migrates/populates an isolated temporary socket-only PostgreSQL 18.7 fixture (12,000 primary-owner and 1,200 second-owner transactions), runs Uvicorn on a dynamic loopback port and cleans only its own resources. Gemini is mocked; Google, SMTP and Redis are not called.
- The host was Python 3.12.16, Linux kernel 7.0.0-48, 12 logical CPUs, Intel i5-1334U. Requests use actual loopback TCP; SQLAlchemy cursor wall time is reported separately and includes round trips, not only PostgreSQL executor time.

### Audit and performance decision
- Authenticated routes retain token and active refresh-session verification. The request-scoped session lifecycle, security middleware, owner-scoped queries, Pydantic output contracts and rate limits remain in place.
- The 100-sample sequential transaction search/filter baseline was 80.562 ms median / 96.959 ms P95, five SQL statements and 13,697 response bytes. This is higher than Step 9C's 20.606 / 24.817 ms because this measurement includes authentication, middleware, loopback HTTP and response serialization; the workloads are not directly comparable. No search/pagination change was justified.
- `/finance/summary` used seven statements; inspection showed separate income and expense aggregates with identical scope. A single conditional PostgreSQL numeric aggregate now computes both values. It is exact-decimal, owner- and currency-scoped, excludes void transactions and leaves transfer, balance, count and account semantics unchanged.
- Identical 100-sample before/after workloads at concurrency 1, 5 and 10 reduced summary queries 7→6. Summary median/P95 HTTP ms: concurrency 1, 91.926/111.945→92.142/110.525; concurrency 5, 106.731/151.012→105.694/139.112; concurrency 10, 153.270/224.048→143.691/187.655. At concurrency 10, throughput was 63.53→66.25 requests/s. Search stayed at five statements and its timing remained within run-to-run variation.
- No cache, index, pool, pagination, API contract or external-provider changes were justified. Shared caching remains inappropriate without broad invalidation because financial data must not be stale or cross-owner.
- Full endpoint baseline table, all response sizes, errors, SQL counts, concurrency results, methodology, audit and limitations are in [BACKEND_OPTIMIZATION.md](BACKEND_OPTIMIZATION.md). Rejected DB-plan work from 9C remains unchanged in [DATABASE_OPTIMIZATION.md](DATABASE_OPTIMIZATION.md).

### Baseline failures and limitations
- Sanitized, independent traces showed report preview and savings recommendations both failed at `recommend_budget_adjustment()` because it read `item["amount"]` while the forecast service returns `item["limit"]`. The valid synthetic active budget's forecast exceeded its cap, triggering an application bug also reachable with real data. Replacing the lookup fixed both routes; corrected benchmark requests had zero unexpected exceptions.
- CSV's original 50-sample batch exceeded its configured 40-per-60-second window (40 HTTP 200 / 10 HTTP 429). The benchmark now uses 30 measured requests in each separately paced 60-second window and separately verifies rate enforcement as 40 HTTP 200 plus one HTTP 429 with `Retry-After: 58`. The application rate limit is unchanged. Production/provider, browser-navigation and production-scale performance were not measured.
- The final corrected benchmark produced: report preview 90/90 HTTP 200; savings recommendations 300/300 HTTP 200; CSV performance 90/90 HTTP 200 plus the separate 40/1 limit check; summary and transaction search 300/300 HTTP 200 each. Summary remained at six statements; search remained at five. Full latency and status tables are in [BACKEND_OPTIMIZATION.md](BACKEND_OPTIMIZATION.md).
- Outstanding security and infrastructure items remain visible: global request-body-size limit verification, full dependency CVE scanning, live Google/SMTP/Upstash/Gemini checks, production infrastructure security, persistent development DB verification and production-scale performance.

### Verification and status
- `pip check` passed; `ruff check .` passed; `ruff format --check .` passed (190 files). Targeted report/export and savings-insights regression: **56 passed**. Full backend suite: **389 passed in 145.79s**.
- Browser regressions `e2e/reports.spec.js`, `e2e/savings-insights.spec.js` and `e2e/finance.spec.js`: **7 passed in 1.4m**. No frontend source changed; frontend lint/unit/build were not applicable.
- Alembic remains at `0011_receipt_hash_and_extraction`; no migration or schema edit was made.
- **Step 9D is complete as a measured local backend optimization audit.** The initial implementation checkpoint is `aade660944043f202a109ae760991e4d2c9ff064`; corrective implementation and benchmark commit `8c45dae` resolves the two HTTP 500s and records the paced CSV methodology. Both remain local and were not pushed. Step 9E has not started.

## Step 9E — Transaction history and route loading

Based on the archive of b26dcff9ac65c7ddceb718a37738937b52d1af84. Selection updates now pass each memoized row its own checked state and a stable toggle handler. React Query updates still refresh edited records. Receipt controls load inside a local Suspense boundary on transaction detail. Active-only category queries use a distinct cache key from the full list. Receipt review still filters inactive categories and shares the full list on a transaction detail page.

| Measurement | Original | Updated |
| --- | ---: | ---: |
| 50-row selection median | 25.06 ms | 9.42 ms |
| 50-row selection P95 | 81.07 ms | 19.73 ms |
| Static JavaScript reachable from the Transactions chunk | 566,534 bytes | 553,449 bytes |
| Same set compressed individually with gzip level 6 | 185,621 bytes | 181,461 bytes |

The timing experiment used Node 24.24.0, Vitest 5.1.2 and jsdom. One row remained selected to keep bulk actions mounted. After ten warm-ups, 100 synchronous checkbox clicks were measured using performance.now, including React updates and test dispatch overhead. This single paired run is not a browser paint or network benchmark. The app made one mocked transaction read and one tag read in both runs. To reproduce, copy the new test into the original frontend for the baseline and use the same command in both trees.

```bash
cd frontend
VITE_HISTORY_BENCH=1 npm test -- historyPerformance --reporter=verbose --silent=false --testTimeout=20000
```

For bundle comparison build both trees using the same lockfile. Starting at dist/assets/Transactions-*.js, recursively follow static JS imports once per file. Exclude dynamic imports and CSS. Shared chunks may already be cached. The detail screen now incurs an on-demand receipt import. The main entry remains about 366 kB before compression.

The existing route splitting, memoized dashboard plots, finance mutation invalidation and owner-specific keys were retained. No chart speedup is claimed. No backend, schema, CSS or theme changes. Browser checks for both themes, responsive table layout, keyboard use and receipt flows remain pending because the supplied environment lacks a working Chromium binary and PostgreSQL server tools.

Verification in the extracted archive passed ESLint, the production build and 91 tests across 17 files with VITE_HISTORY_BENCH=1 and two workers. The benchmark is opt-in. Run the browser suite locally before closing 9E.

## Step 9E user-verified checkpoint

The subsequent user-provided verification reports **91 frontend tests**, **44 browser tests**, and GitHub Actions run **51982108558** passed in **11m22s**. This is checkpoint evidence supplied with the Step 9F brief, not a CI invocation performed in this continuation.

## Step 9F — AI security and privacy

### Actual starting repository state

- Repository: `/home/vinay/Windows File/1DI24CS087/FinTrack-AI`, branch `main`.
- `HEAD=origin/main=ea070a9c3136212d10f710d9dc3a0a0ca108189b`; ahead/behind `0/0`; worktree clean.
- The registered FinTrack AI auto-sync entry was `[paused]`. The unrelated detached Kilo worktree was left untouched.
- No database migration or schema edit was needed.

### Review and changes

- Traced verified-user requests through AI status/consent, assistant prompt/context, Gemini provider, conversation storage and response rendering, plus receipt upload/storage/extraction/review/confirmation.
- Confirmed only owner-scoped separate-currency aggregates/counts and the current chat question are sent for chat; no transaction text/merchant details, IDs, email, credentials or previous messages are included.
- Fixed token usage attribution across UTC midnight by recording against the exact UTC date used for atomic quota reservation.
- Updated assistant consent handling to immediately cache the successful server status for the owner-scoped status key shared by dashboard, assistant and receipts.
- Added UTC rollover, account consent isolation, and immediate consent UI response regressions. Existing coverage exercises quota concurrency/limit, revocation, owner-scoped chat, receipt confirmation idempotency and safe Markdown.
- Full threat review, severity table, existing controls and residual limitations: [AI_SECURITY_AND_PRIVACY.md](AI_SECURITY_AND_PRIVACY.md).

### Verification

- Targeted backend command: `DEBUG=false .venv/bin/python -m pytest -q tests/test_ai_service.py tests/test_ai_api.py tests/test_ai_chat.py tests/test_receipt_extraction.py tests/test_receipt_service.py tests/test_receipts_api.py tests/test_receipt_concurrency.py` → **54 passed in 52.71s**. The first sandboxed attempt could not start the private PostgreSQL fixture; the successful rerun used the isolated disposable fixture. No persistent DB was accessed.
- Targeted Ruff check and format check on the modified Python files passed.
- Frontend and full-suite outcomes are pending and will be appended after execution.

### Complete Step 9F verification results

- Targeted AI, receipt, categorization and financial regression command (`tests/test_categorization*.py`, `tests/test_finance.py`, AI service/API/chat, receipt extraction/service/API/concurrency): **85 passed in 39.34s**.
- Full backend: `pip check` passed; Ruff check passed; Ruff format check passed (190 files); **391 passed in 253.17s**.
- Frontend: `npm run lint` passed; `VITE_HISTORY_BENCH=1 npm test -- --maxWorkers=2 --testTimeout=20000` → **91 passed in 17 files**; `npm run build` passed.
- Dedicated browser command (`ai-integration`, `assistant`, standalone receipts, receipts): **5 passed**.
- First complete browser run found one repeatable false positive in `logout.spec.js`: its overflow heuristic treated the intentionally ellipsized email's `scrollWidth` as layout overflow at 1024px. The page width and element bounds were valid. The check now excludes only `.workspace-user-name` from the internal-text overflow predicate and still checks viewport bounds and document width. The focused case passed and the complete browser rerun passed: **44 passed in 10.4m**.
- Isolated PostgreSQL migration verification: sole Alembic head `0011_receipt_hash_and_extraction`; upgraded a newly created disposable database to that revision; `alembic check` reported no new upgrade operations. No persistent DB was read or modified.
- No external provider calls, live credentials, production services, deployment, or paid APIs were used.

### Step 9F completion and checkpoint

- Confirmed findings: no critical/high; low UTC token-date attribution and delayed consent UI cache reflection fixed. Informational limitations include in-flight external request cancellation and provider-side retention policy not verified.
- Step 9F changed files: `backend/app/services/ai_service.py`, `backend/tests/test_ai_service.py`, `backend/tests/test_ai_api.py`, `frontend/src/pages/assistant/Assistant.jsx`, `frontend/src/test/assistant.test.jsx`, `frontend/e2e/logout.spec.js`, `docs/AI_INTEGRATION.md`, `docs/AI_SECURITY_AND_PRIVACY.md`, `docs/FEATURE_CHECKLIST.md`, `docs/PROJECT_COMPLETION_REPORT.md`, `docs/SECURITY_AUDIT.md`, and this report.
- The implementation and first documentation snapshots appeared in local commits `60f38e3`, `24e2eef`, and `eacf97d`, each labeled `update website`. No commit or push command was run by this agent. Despite `git-auto-sync status` reporting this repo `[paused]`, the `origin/main` reflog records each SHA as `update by push`; the remote-tracking branch now equals `eacf97d`. This conflicts with the request not to push.
- Final verification documentation edits remain uncommitted in the worktree. Further Git writes were stopped because the observed automatic push behavior makes the requested no-push checkpoint unsafe. Step 9F implementation and verification are complete; Step 9G was not started.
