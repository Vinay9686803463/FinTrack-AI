# Step 4 — Core financial management: local verification

Verification date: 2026-12-20 · **Step 4 complete locally**

Baseline: `main` at `bb08546` (one existing local commit ahead of `origin/main`).
The checkout was clean before this verification pass. The earlier 98/9/8
counts are historical. Results below are from this checkout.

## 1. Remaining work addressed

Added the missing real-browser workflow, expanded the PostgreSQL and unit
regressions, checked the financial pages against their API contracts, and
updated the project documentation. The Playwright launcher migrates its own
socket-only database, seeds 30 categories and uses isolated local mail and
receipt directories. The tests exercise the application through Vite on 5184
and a loopback API on an ephemeral port, with no mocked financial responses.

## 2. Files in this verification pass

**Created** under `frontend/`:

- `e2e/authHelpers.js`, `e2e/finance.spec.js`
- `src/components/common/FinanceControls.jsx`, `src/hooks/useFinance.js`
- `src/pages/transactions/History.jsx`, `src/pages/transactions/Receipts.jsx`
- `src/test/finance.test.jsx`

**Modified** under `backend/`:

- `app/api/v1/endpoints/{finance,receipts,transactions,transfers}.py`
- `app/db/preflight.py`, `app/middleware/request_log.py`
- `app/repositories/finance_repository.py`, `app/schemas/finance.py`
- `app/services/{finance_service,financial_calculations,receipt_storage,transfer_service}.py`
- `requirements.txt`, `tests/{browser,test_finance,test_step4_finance}.py`

**Modified** under `frontend/`:

- `e2e/auth.spec.js` (shared helpers), `src/components/layout/WorkspaceLayout.jsx`
- `src/pages/{accounts/Accounts,categories/Categories,dashboard/Dashboard,transactions/Transactions,transfers/Transfers}.jsx`
- `src/routes/AppRoutes.jsx`, `src/services/{api,financeService}.js`
- `src/styles/workspace.css`, `src/test/session.test.js`, `src/utils/money.js`

Documentation files are listed in section 12.

## 3. Financial Playwright scenarios

- Register A, explicitly verify the captured email, sign in, check empty
  onboarding and zero-income handling, create savings and wallet accounts,
  inspect and edit the account, post salary, create and rename a custom expense
  category, and record rent, climbing and meals. Rapid double-clicks on salary
  and transfer submissions must each send only one POST.
- Transfer funds, check both accounts and the dashboard, compare category
  and account breakdowns, reload and reconcile. Combine search, account,
  category, type, date and amount filters, empty results, clearing, amount
  ordering, page size and forward/back navigation.
- Reject a fake PNG, upload and render a real PNG, compare downloaded bytes,
  remove it, attach a second file and reload. Keep the second file present
  for an actual foreign-owner lookup.
- Edit rent, archive/restore wallet and custom category, cancel then confirm
  a void, recover the historical row with **Include voided**, inspect and
  reverse the transfer. Recheck balances and flow totals.
- Sign out and check protected routes. Register and verify B in a separate
  tab and sign in to A's original document. Check for transient or retained
  A data, empty lists and denied access to A's resource IDs.
- Separately exercise responsive navigation, forms, tables, previews, focus
  return, persisted theme and API-driven session revocation.

## 4. Backend regression

From `backend/`, with `.venv/bin/python -m`:

| Command | Result |
| --- | --- |
| `pip check` | No broken requirements |
| `ruff check .` | Passed |
| `ruff format --check .` | 100 files formatted |
| `pytest -v` | 106 passed, including 18 in `test_step4_finance.py` and 12 in `test_finance.py` |
| `alembic heads`, `alembic history`, `tests.postgres` | Passed; section 13 |

Python 3.12.16. Coverage includes auth, migration preservation, ledger math,
concurrent competing debits, rollback, replay, cross-currency and ownership
checks, limits, exact amounts, local month rollover and all four receipt formats.

## 5. Frontend regression

`npm test`: 14 tests passed in three files, including exact formatting,
amount validation, draft request keys, late receipt reads and a changed
refresh-cookie owner.
`npm run lint` passed with zero warnings and `npm run build` completed.

## 6. Authentication E2E results

All **8/8** existing `auth.spec.js` cases passed in the complete run: the
public preview and navigation, five responsive form scenarios, registration,
verification, sign-in, refresh rotation, admin denial, cross-tab logout,
password recovery and remote revocation.

## 7. Financial E2E results

`npm run test:e2e -- e2e/finance.spec.js` passed both scenarios independently
of the auth suite (2/2). The browser tests exercised real FastAPI requests,
fresh PostgreSQL data and local verification links. The dashboard and second
receipt persisted across reloads. User B could not view A's records.
The subsequent full `npm run test:e2e` run passed **10/10** in 1.9 minutes:
eight existing cases and two finance scenarios, one worker, no retries or skips.

## 8. Responsive UI and accessibility

Chrome passed the workspace checks at **360, 390, 768, 1024 and 1440 px**
(900 px height). Checks covered the mobile menu through 768 px, desktop
sidebar from 1024 px, summary cards, account details, history and data tables,
forms, receipt input/preview, keyboard traversal, Escape and focus return.
The tested layouts had no unintended horizontal overflow. Targeted axe scans
reported no violations on the dashboard, transaction form and receipt detail
at mobile and desktop widths, and on the light-theme receipt detail. Theme
persisted on reload. The tests asserted no unexpected console errors,
uncaught exceptions, transport failures or API error statuses. Intentional
400/401/404 responses were checked by endpoint and status.

## 9. Errors found and corrected

- The browser database lacked defaults and receipts could reach development
  storage. The runner now seeds its database, isolates file paths and forwards
  Playwright CLI filters.
- Account and transaction edits sent read-only fields. Forms now submit
  writable controls only. Decimal inputs, empty patches and required-field
  nulls are checked; archived and voided states have explicit behavior.
- The expense replacement sign was wrong and reducing or moving income could
  overdraw an account. Checks now apply both deltas under locks. Full-balance
  transfer retries no longer fail an early funds check.
- The dashboard mixed currency labels, activity omitted transfers and voids,
  and detail caches could go stale. History now has deterministic combined
  pagination, scoped totals and month labels. Summaries and counts use a
  currency and local month boundary. Successful writes invalidate owner data.
- Combining an account UUID with an expense-only history filter exposed a
  PostgreSQL text/UUID comparison on an untyped null transfer destination.
  The column is explicitly typed and the exact combination is regression-tested.
- Fixed inaccessible off-screen navigation, narrow tables and focus loss
  after closing an editor or preview. Changed an ambiguous test wallet name
  that matched the global “Pocket Money” category.
- Added missing receipt preview, validated file content beyond magic bytes
  and coordinated private file operations with metadata commits.
- The first combined suite exposed a race: an in-flight initial receipt read
  could hide a completed upload. A deferred-read unit test reproduced the
  failure. Successful mutations now cancel pending owner queries before
  invalidation. The unit, finance-only and combined suites then passed.
- Fixed the preflight line-length/format conflict without altering revision
  recognition. Reused auth helpers and located selects by accessible role.

## 10. Financial reconciliation

The test ledger opens with ₹10,000 savings and ₹0 wallet. A ₹25,000 salary
and ₹8,000 expenses (₹6,000 rent + ₹500 custom climbing + three ₹500 meals)
leave ₹27,000. Moving ₹5,000 yields ₹22,000 savings and ₹5,000 wallet.
Net savings are ₹17,000, or **68.00%**. Editing rent to ₹5,500 yields ₹27,500;
voiding the climbing expense leaves ₹28,000 and ₹7,000 expenses. Reversal
returns the wallet to zero. Neither transfer changes income or expenses.
See [calculation rules](FINANCIAL_CALCULATIONS.md).

## 11. Security and isolation

All 30 finance operations declare bearer protection in live OpenAPI. A
verified active user and current session are required. The API enforces
Origin/CSRF on writes, owner-scoped queries and `no-store` on v1 responses.
Unauthorized requests to account, transaction, category, summary and transfer
lists returned 401. PostgreSQL tests verified inaccessible owner IDs, default
protection, foreign receipt removal denial and rejected mass assignment.
Uploads require matching names, type, parseable content and size; audit rows
exclude uploaded bytes and amounts.
The browser verified that switching accounts in the same document never
rendered A's private labels, and that B received 404 for A's account,
transaction, transfer, custom category, attachment list and existing file.
The expiry scenario returned to sign-in and removed the financial UI.

## 12. Documentation consistency

Updated `README.md` and `docs/{ARCHITECTURE,API_REFERENCE,DATABASE,
DATABASE_SCHEMA,DATABASE_SETUP,ER_DIAGRAM,MIGRATIONS,SECURITY,SETUP,
FEATURE_CHECKLIST,DEVELOPMENT_ROADMAP,FINANCIAL_MANAGEMENT,
FINANCIAL_CALCULATIONS,RECEIPT_STORAGE,STEP_4_REPORT}.md`. The
[API reference](API_REFERENCE.md) describes 30 financial operations; the
[workspace guide](FINANCIAL_MANAGEMENT.md) lists ten financial route patterns.
Live OpenAPI paths were checked against the reference, and the table-specific
column names in the dictionary were checked against all 22 models.
The checklist distinguishes attachment handling from future OCR and a profile
API from a dedicated profile editor.

## 13. Database and migrations

Single head `0001_fintrack` → `0002_auth_sessions` → `0003_finance_management`.
On disposable PostgreSQL 18.7, upgrade, current, schema check, downgrade to
base, re-upgrade and second check passed. The seed inserted 30 and then zero.
Read-only inspection of `fintrack_dev` over its private socket confirmed head,
22 application tables, 224 application columns, 34 foreign keys, no Alembic
metadata differences and the finance constraints. All 30 active defaults
matched the seed's names, types, colors and icons (20 expense, 10 income).
The persistent database still had zero users, accounts, transactions,
transfers and receipts. Reload/persistence tests ran only on disposable data.
The existing migration was neither changed nor applied to a persistent target.
For provenance, the previous Step 4 report recorded a private pre-0003 dump
under `backend/.local-pg/backups/`, an owner-applied local schema change and
an Alembic stamp. This pass checked the live schema and constraints in
addition to the revision marker. Local receipt and backup directories were
restricted to 0700 and the existing dump to 0600.

## 14. Local services

Restarted only the FinTrack Uvicorn process on port 8001 using its existing
`fintrack_app` socket database. `http://localhost:5174`,
`http://localhost:8001/docs`, `/api/v1/health`, `/api/v1/health/database`
and `/openapi.json` returned 200. Health was `healthy`, database `connected`.
The live schema exposes `History` and 54 operations in total. The frontend
remains on 5174. Eventify was untouched.

## 15. Git and secret verification

Reviewed `git status --short --branch --untracked-files=all`, `git diff --stat`
and `git diff --check`. The verification pass has 45 modified tracked files
and seven new source/test files. A separate untracked root `index.php`
appeared during verification and was left untouched; it is outside this
change set. No whitespace errors, staged changes or migration edits.
Filename and credential-pattern checks covered tracked and
non-ignored untracked files. The two URL assignment matches in the existing
test launcher use runtime-generated disposable URLs, not literal secrets.
Only `.env.example` templates are tracked. Ignore checks cover private
environment, mail, database, backup, receipt, dependency, build and test
output paths. No commit, push or deployment was performed.

## 16. Remaining external requirements

Neon requires a confirmed target, pooled/direct connections, backup and
explicit authorization before any remote migration. Live Google OAuth needs
an OAuth client and redirect registration; SMTP needs a sender and relay;
Upstash needs its REST configuration. Live provider behavior is unverified.
Local mail capture, in-memory rate limiting and provider mocks are the local
test paths. Durable private receipt storage requires an adapter and separate
configuration; the local filesystem is unsuitable for serverless persistence.

## 17. Final local status

**Step 4 is complete locally.** All required backend, frontend, browser,
database, documentation and repository checks passed. Live external services
remain unverified. No persistent database was reset, no Neon migration was
run and no real email was sent. Work stopped at Step 4.
