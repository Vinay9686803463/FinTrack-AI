# Step 8 Report

## Checkpoint
- Base: `bd7fa7c37d16927a335d37b81465d9ffcde7a7b2` (Step 8A complete, CI green).
- Step 8B backend completed; Step 8B frontend completed; Step 8C–8J not started.
- Auto-sync: paused.

## 8A — Gemini AI infrastructure (complete)
- Config: `GEMINI_MODEL`, timeout, retries, daily limit, max input chars.
- Dependency: `google-genai==1.75.0`.
- Schemas: `AIStatus/AIResult/AIUsage/AIConsentUpdate/AIUsageSummary`.
- Service: `AIProvider` interface, `MockAIProvider`, `GeminiProvider` (sanitized errors, bounded retries, schema validation path), `AIService` with consent, atomic daily quota reservation, usage recording.
- Consent persisted in `user_settings.ai_enabled` + `user_settings.ai_data_consent_at`.
- Usage/quota: `ai_usage_daily` table with atomic Postgres UPSERT quota reservation.
- API: `GET /api/v1/ai/status`, `GET /api/v1/ai/usage`, `POST /api/v1/ai/consent`.
- Migration `0009_ai_infrastructure` applied to the dev DB (revision `0009_ai_infrastructure`).

## 8B — AI financial assistant (complete)

### Backend requirements and how each is satisfied

| Requirement | Implementation |
|---|---|
| Get individual conversation | `GET /api/v1/ai/conversations/{conversation_id}` (`svc.get_conversation`, owner-scoped 404 for other users) |
| Rename conversation | `PATCH /api/v1/ai/conversations/{conversation_id}` (`svc.rename_conversation`, title validated 1–200 chars) |
| Conversation and message input limits | Conversation title max 200 (`ConversationCreate`/`ConversationRename` + service `_clean_title`); message max 4000 (`ChatRequest.max_length` + `MAX_MESSAGE_CHARS` check in `chat`); message list `limit` query bounded to 1–500 (`Query(ge=1, le=500)` on the messages endpoint) |
| Conversation history pagination | `GET /ai/conversations/{id}/messages?limit=N` (default 200, max 500) |
| Concurrent message handling | Concurrency tests: parallel chat requests against one conversation all persist their user/assistant message pairs; quota reservation is atomic (below) |
| Persistent quota enforcement | `AIService.reserve_quota` atomic Postgres UPSERT with `WHERE request_count < limit`; concurrency test proves the daily limit is enforced under parallel requests |
| Consent enforcement | `chat` returns 403 without consent; consent grant/revoke via `POST /ai/consent` and persisted in user settings |
| Prompt-injection resistance | `is_prompt_injection` guard in `chat` (rejects `ignore previous instructions`, `<system>`, `new instructions`, `you are now`, `disregard ... instructions`, `system prompt`, `developer mode`) plus system-prompt instruction to ignore injected instructions; unit and API tests |
| Deterministic financial context accuracy | `_financial_context` produces owner-scoped `total_income`, `total_expense`, `net`, account/budget/goal counts; voided transactions excluded; accuracy and void-exclusion test added |
| Safe provider failure handling | Provider failures raise sanitized `AIUnavailable` → HTTP 503 with a displayable message; no provider internals leaked; test added |
| Correct conversation deletion behavior | Deleting a conversation removes its messages (DB FK `ON DELETE CASCADE` on `ai_messages.conversation_id`); test asserts the conversation's messages are no longer accessible after deletion |

### Backend API endpoints
- `GET /api/v1/ai/status`, `GET /api/v1/ai/usage`, `POST /api/v1/ai/consent`
- `GET /api/v1/ai/conversations`, `POST /api/v1/ai/conversations`
- `GET /api/v1/ai/conversations/{conversation_id}`
- `PATCH /api/v1/ai/conversations/{conversation_id}`
- `GET /api/v1/ai/conversations/{conversation_id}/messages?limit=`
- `DELETE /api/v1/ai/conversations/{conversation_id}`
- `POST /api/v1/ai/chat` (`{message, conversation_id?}`)

### Backend changed files
- `backend/app/services/ai_assistant_service.py` — prompt-injection guard, message/title validation, void-aware financial context, system-prompt hardening.
- `backend/app/api/v1/endpoints/ai_chat.py` — messages `limit` query bounds.
- `backend/tests/test_ai_chat.py` — injection rejection, blank message, title/message limits, deletion cascade, concurrent chat, daily-limit concurrency.
- `backend/tests/test_ai_service.py` — prompt-injection unit test, financial context accuracy/void exclusion.
- `backend/tests/browser.py` — install the mock AI provider for automated E2E (no live Gemini calls).

### Frontend (AI Assistant page)
- Protected `/ai-assistant` route (workspace route group), workspace nav item "AI Assistant".
- Conversation sidebar with selection, new chat, rename (inline input with Save/Cancel) and delete.
- Chat message display with safe Markdown rendering via `react-markdown` (no raw HTML rendering).
- Message composer with send button, processing indicator, error and retry controls.
- Suggested financial questions.
- Consent grant/revoke controls, provider-unavailable state, daily usage and quota indicators.
- Loading states for status, usage, conversations and messages; messages load failure with retry.
- Responsive layout (`frontend/src/styles/assistant.css`: sidebar stacks below 900px) and dark/light theme support via existing workspace theme tokens.

### Frontend changed files
- `frontend/src/pages/assistant/Assistant.jsx` — full UI wiring (queries, mutations, consent gating, safe Markdown).
- `frontend/src/styles/assistant.css` — new responsive/markdown styles.
- `frontend/e2e/assistant.spec.js` — dedicated Step 8B Playwright tests (page load, consent, mock chat, conversation rename/delete).
- `frontend/src/test/assistant.test.jsx` — new unit tests (7 tests).
- `frontend/package.json`, `frontend/package-lock.json` — `react-markdown` dependency.

### Verification
- Backend: `pip check` PASS; `ruff check .` PASS; `ruff format --check .` PASS (155 files).
- Backend pytest: 214 passed (includes 7 Google OAuth tests, AI service/API/chat tests).
- Frontend: `npm run lint` PASS; `npm test` 47 passed (8 files, includes 7 new Assistant tests); `npm run build` PASS.
- Dedicated Step 8B Playwright tests (`python -m tests.browser e2e/assistant.spec.js`): 2 passed, repeated 3 times.
- Full Playwright E2E suite: 27 passed (6.1m), including the previously failing logout/step6/step7 regression tests and the 2 new AI Assistant tests.

### Remaining Step 8B limitations (resolved in this checkpoint)
- Launcher explicit-DB refusal fixed: `backend/app/db/local.py` now requires development mode but treats explicit `DATABASE_URL`/`DIRECT_DATABASE_URL` as authoritative (no private-cluster bootstrap/overwrite); blank URLs still bootstrap the local cluster. Verified by starting the launcher with an explicit DB URL (reported `database: configured`) and by the normal blank-URL path.
- Actual `fintrack_dev` identity/health verified (not only disposable test DB): local cluster at `backend/.local-pg` (`.s.PGSQL.5432`), `current_database=fintrack_dev`, app role `fintrack_app`, owner role `fintrack_owner`. Before Step 8C migration: revision `0009_ai_infrastructure`, 35 total tables (34 app + alembic_version), record counts preserved (users 1, accounts 2, categories 30, transactions 0, transfers 0, budgets 0, savings_goals 0, ai conversations/messages 0).
- Chat message ordering: `chat()` now sets explicit per-message `created_at` timestamps (user then assistant +1µs) so persisted order is deterministic; the strengthened concurrency test asserts serialized role/content order `[USER, ASSISTANT, USER, ASSISTANT]`. (No DB row-lock serialization was added because it deadlocked the request-scoped test harness; timestamp ordering is the reliable mechanism used.)
- AI Assistant browser suite strengthened: the 2-test spec now asserts exact consent-visible/hidden states, exact chat reply, conversation sidebar persistence after reload, and quota progression (`0 / 50` -> `1 / 50`). Dedicated spec passed 2/2 after the Task 1 changes.

### Step 8C implementation (this turn, verification in progress)
- Backend: `backend/app/services/categorization_service.py` (deterministic merchant normalization, keyword rules, historical same-merchant matching, user-approved merchant preference precedence, bulk suggestion helper, explicit accept/apply, optional Gemini fallback via existing `AIService` with consent/quota enforcement and structured category validation; no silent overwrite).
- API: `backend/app/api/v1/endpoints/categorization.py` (`GET /api/v1/ai/categorize`, `POST /api/v1/ai/categorize/preview`, `POST /api/v1/ai/categorize/bulk`, `POST /api/v1/ai/categorize/accept`, `POST /api/v1/ai/categorize/reject`, `GET/POST/DELETE /api/v1/ai/merchant-preferences`), registered in `api/v1/router.py`.
- Schema/model/migration: `backend/app/schemas/categorization.py`; `backend/app/models/ai_merchant_preference.py`; migration `0010_ai_merchant_preferences` (additive, reversible). `preflight.py`/`local_cluster.py` expected revision updated to `0010_ai_merchant_preferences`.
- Frontend: transaction form now has Smart category suggestion (preview, confidence/source/explanation, Apply, Dismiss, remember-merchant-preference on save). Bulk categorization preview + explicit confirm added for selected history rows (`BulkCategorize.jsx`). Merchant preference management panel added to Categories page. `financeService.js` gained categorization endpoints.
- Tests added/updated: `backend/tests/test_categorization.py` (normalization/rules/history/preference/unknown/accept/AI fallback mock+consent+invalid+provider failure), `backend/tests/test_categorization_api.py` (preview/preferences CRUD, bulk limit, cross-user isolation, accept/reject/manual preservation), `frontend/e2e/categorization.spec.js` (dedicated Step 8C workflow). DB migration tests updated for 0010.
- DB migration safeguards (dev): fresh timestamped backup created and readability verified (`pg_restore --list` OK) before applying 0010 to `fintrack_dev`; migration applied with record counts preserved and `ai_merchant_preferences` present; post-migration revision `0010_ai_merchant_preferences`, total tables 36.

### Remaining limitations
- Live Gemini provider not exercised (no API key/cost); mock provider used for tests.
- Step 8C AI fallback is opt-in (`ai_fallback=true`) and currently used by the service/endpoint path; the create/edit preview endpoint uses deterministic/history/preference methods only (no AI call). This preserves quota/cost and avoids silent AI mutations.
- Concurrent preference updates are protected by unique constraint + IntegrityError retry; no DB row-lock serialization.
- Full backend pytest / full Playwright regression / Step 8C browser execution were not all completed in this turn (see checkpoint below).

## Next action
Run full backend pytest, pip check, frontend lint/unit/build, dedicated Step 8B+8C browser specs, and full Playwright regression; then finalize docs with actual counts and confirm Step 8D readiness.

## Checkpoint (this turn)
- Actual Git state inspected before changes: branch `main...origin/main`; auto-sync active globally but this repo paused.
- Task 1 complete: launcher explicit-DB fix, dev DB identity/health verified, chat ordering deterministic timestamp mechanism + strengthened test, AI Assistant E2E strengthened and passing (2/2).
- Step 8C backend+frontend code implemented; migration 0010 applied to dev DB after backup/readability check.
- Verified so far: `python -m ruff check .` PASS; `python -m ruff format --check .` PASS; `python -m pytest tests/test_categorization.py tests/test_categorization_api.py -q` PASS (15 + 3 = 18 tests); frontend `npm test` PASS (47/47); frontend `npm run lint` PASS.
- Not yet verified in this turn: full backend pytest, pip check, frontend build, dedicated Step 8C browser run, full Playwright regression, git diff --check.
- No live Gemini calls; no DB reset; no secrets changed; auto-sync remains paused.

## Step 8C gap-closure checkpoint (this slice)

- Full regression (completed after 8C): **27 passed, 1 failed** — only `e2e/categorization.spec.js` failed in full run due to strict locator collision (`Categories` matched sidebar + "Review categories"). Fixed by scoping to workspace nav; dedicated rerun **1/1 passed**. Full regression not rerun after that spec fix.
- Import categorization integration (implemented): `backend/app/services/imports.py` adds deterministic category suggestions to preview rows (`suggested_category_*`, via `categorization_service.suggest_for_text`, type-filtered, no AI). `POST /imports/{id}/confirm` accepts `category_overrides` (owner-scoped, active, type-matched) and applies only explicitly selected overrides; no silent import mutation. Schema updated (`ImportLine` suggestion fields, `Confirm.category_overrides`).
- Frontend import UI (`frontend/src/pages/reports/Imports.jsx`): shows suggestion/confidence/source/explanation per row, per-row "Use suggestion" override, bulk "Apply N suggestion(s)" with confirmation, overrides sent only for selected rows.
- Tests added: `backend/tests/test_import_categorization.py` (2 passed: preview suggestion field + confirm applies explicit category override). `frontend/src/test/categorization.test.jsx` (1 passed: BulkCategorize preview + explicit apply confirmation).
- Targeted checks this slice: `python -m pytest tests/test_categorization.py tests/test_categorization_api.py tests/test_import_categorization.py -q` **20 passed**; frontend lint PASS; frontend tests **48 passed**.
- Still pending for full 8C closure: full Playwright regression rerun after spec fix; dedicated browser coverage for import categorization workflow; broader frontend unit coverage for transaction-form suggestion accept/reject/persistence and import-review interactions.
- Step 8D: **not started**. Next safe slice: extend existing receipt infra (no duplicate model/endpoints), add extraction provider abstraction + deterministic mock provider + consent/quota-gated Gemini extraction path, editable review/explicit atomic idempotent confirmation, frontend receipt workflow, tests, docs.

## Step 8D backend implementation checkpoint (partial, this slice)

- Migration 0011 (additive, reversible): `0011_receipt_hash_and_extraction` adds `receipts.file_hash` (SHA-256) + index `ix_receipts_user_id_file_hash`. Tested on disposable DB by migration test expectations updated; applied to dev `fintrack_dev` after fresh backup `/tmp/opencode/fintrack_dev_pre0011_20261225_165058.dump` (pg_restore list OK). Post-apply revision `0011_receipt_hash_and_extraction`, record counts preserved.
- Backend implemented: `backend/app/services/receipt_extraction.py` (ReceiptExtractionProvider protocol, deterministic MockReceiptExtractionProvider, GeminiReceiptExtractionProvider skeleton using genai with structured JSON parsing/sanitized errors; no live calls in tests). `backend/app/services/receipt_service.py` (upload with SHA-256 duplicate detection, list/get/read/delete, mock/AI extraction with quota/consent guard for non-mock providers, editable review update, explicit confirm-to-transaction atomic/idempotent linkage). `backend/app/schemas/receipts.py`. `backend/app/api/v1/endpoints/receipts.py` extended (standalone upload/list/detail/extract/review/confirm; existing attach/list/download/delete preserved).
- Targeted test: `backend/tests/test_receipt_service.py` (1 passed) covers upload+duplicate detection, mock extraction, review edit, explicit confirmation, idempotent re-confirm.
- Not implemented yet: full 8D frontend (drag/drop/camera/preview/history/search/filter/retry/confirmation UI), full endpoint tests (invalid MIME/signature/oversized/corrupt/unsafe dimensions/path traversal/cross-user/unauthorized download/invalid extraction/inconsistent totals/concurrent confirm/rollback/balance accuracy), Step 8D browser tests, 8C remaining gaps (import categorization browser coverage, broader frontend unit tests), full regression rerun after categorization locator fix, docs README/RECEIPT_PROCESSING.md updates.
- Safety: no live Gemini calls; auto-sync paused; no DB reset; no secrets exposed.

## Step 8D implementation checkpoint (session continuation)

### Completed in this session
- Migration `0011_receipt_hash_and_extraction` already applied to `fintrack_dev` (do not repeat). Backup: `/tmp/opencode/fintrack_dev_pre0011_20261225_165058.dump`.
- Backend hardening/additions:
  - `backend/app/services/receipt_extraction.py`: added `_normalize_extraction` (date parse, currency normalization, inconsistent total/line-item warnings, missing-field warnings); Gemini provider validates supported content types, uses structured JSON parse, sanitized errors; mock provider remains deterministic.
  - `backend/app/services/receipt_service.py`: SHA-256 duplicate detection with PG advisory xact lock by owner+hash; upload stores hash/duplicate marker; extraction uses consent+quota guard for non-mock providers via `AIService`; review update persists edited extraction; confirmation is owner-scoped, validates account/category active/type/currency/amount, uses existing `finance.create_transaction` (no duplicate finance logic), atomic single-commit link, idempotent by existing receipt transaction link / idempotency key, rollback on failure.
  - `backend/app/api/v1/endpoints/receipts.py`: standalone upload/list/detail/extract/review/confirm endpoints added; existing attach/download/delete preserved; extract supports `use_ai` flag (Gemini path gated).
  - `backend/app/schemas/receipts.py`: structured extraction/review/confirm schemas.
  - `frontend/src/services/financeService.js`: added `allReceipts/uploadReceiptStandalone/extractReceipt/reviewReceipt/confirmReceipt`.
  - `frontend/src/pages/transactions/Receipts.jsx`: drag-drop + file/camera upload, duplicate warning, explicit extract/review/save/confirm actions, editable review fields, account/category selection, confirmation dialog, secure preview/download/delete.
- Targeted tests passed: `pytest tests/test_receipt_service.py tests/test_receipts_api.py -q` (**2 passed**). Frontend lint PASS; frontend tests **48 passed**.

### Still pending (must complete before Step 8D-ready)
- Gemini provider: mocked SDK/provider request-construction + response-handling tests; timeout/config hardening as needed; PDF/image multimodal coverage via mocked provider.
- Backend security/integrity gaps to verify/add: configurable size limits exposure, unsafe dimension/PDF limits review, path traversal tests, concurrent duplicate upload test, storage/DB failure cleanup tests, confirm rollback/balance-accuracy/concurrent-confirm tests, consent/quota enforcement tests for extraction endpoint, invalid structured extraction/inconsistent totals/decimal accuracy tests.
- Frontend: full receipt management UX (history/search/filters/status/retry/manual-entry fallback, linked transaction navigation/details, richer line-item editing, consent/provider state display), dedicated Vitest tests, dedicated Playwright receipt tests (mock provider injection, no live Gemini).
- Step 8C remaining gaps: import categorization browser coverage; transaction-form suggestion accept/reject/persistence unit tests; merchant preference persistence unit tests; import-review interaction unit tests.
- Full verification not run: full backend pytest, pip check, Ruff full, DB migration tests, frontend build, dedicated 8B/8C/import/8D Playwright, full Playwright regression (and rerun after earlier categorization selector fix), infra checks.
- Docs not updated: `docs/RECEIPT_PROCESSING.md`, `docs/FEATURE_CHECKLIST.md`, `docs/DEVELOPMENT_ROADMAP.md`, `README.md` (and `.env.example` only if needed).

### Safety
- No live Gemini calls. No paid API usage. No DB reset. No secrets/Google OAuth changes. Auto-sync paused. No force-push.

## Step 8D/8C continuation checkpoint (latest slice)

### Completed now
- Frontend `frontend/src/pages/transactions/Receipts.jsx` expanded: receipt search + status filter, duplicate warning, extract/retry extraction, review panel with editable line items (qty/unit/amount add/remove), subtotal/tax/discount/total validation warnings, AI consent status message, category suggestion button (reuses categorization preview API), manual category override, save review without transaction, explicit confirm with confirmation dialog + duplicate-submit protection (disabled when linked/creating), linked transaction navigation, secure preview/download/delete retained, mobile camera/file/drag-drop retained.
- Backend tests added/passing: `backend/tests/test_receipt_service.py` (2 passed: upload/duplicate/extract/review/confirm/idempotent; confirm idempotent preserves balance/no double debit), `backend/tests/test_receipts_api.py` (1 passed: upload/duplicate/extract/review/confirm/idempotent + invalid upload + cross-user download denied). Total targeted receipt tests **3 passed**.
- Frontend checks: lint PASS, `npm test` **48 passed**.

### Still pending (blocking Step 8D/8C closure)
- Gemini provider mocked-SDK request/response tests (image+PDF), timeout/config verification, consent/AI-enabled/ownership/quota enforcement tests for external extraction path, mock-provider injection trust boundary tests.
- Backend security/integrity tests: valid JPEG/PNG/WEBP/PDF upload cases, MIME/signature mismatch, oversized, corrupted, unsafe dimensions, PDF limits, path traversal, concurrent duplicate uploads, storage failure cleanup, DB failure cleanup, invalid structured extraction, incomplete info, decimal accuracy, inconsistent totals, provider unavailable, retry, invalid account/category ownership/inactive/incompatible, invalid currency/amount, explicit confirmation requirement, concurrent confirmation DB-level protection evidence/test, rollback, balance accuracy, audit behavior.
- Frontend Vitest: receipt upload/invalid/duplicate/extract loading+failure/retry/consent-disabled/provider-unavailable/manual entry/editable fields+line items/category suggestion+override/save-without-tx/confirm/duplicate submit prevention/history+filter/delete.
- Playwright: dedicated Step 8D suite (synthetic fixtures, mock extraction injection, no live Gemini) covering required 16-point flow; plus close Step 8C gaps (transaction-form suggestion accept/reject/preserve, merchant preference persistence, import-review interaction, dedicated import categorization browser coverage).
- Final combined verification: full backend pytest, pip check, Ruff lint/format, DB migration tests; frontend lint/test/build; dedicated 8B/8C/import categorization/8D Playwright + full Playwright regression (new clean run; previous was 27 passed/1 failed before selector fix). Infra checks (dev DB health, launcher, backend/frontend availability, Alembic revision 0011, record preservation, `git diff --check`, no tracked secrets). No overlapping harnesses.
- Docs: `docs/RECEIPT_PROCESSING.md`, `docs/FEATURE_CHECKLIST.md`, `docs/DEVELOPMENT_ROADMAP.md`, `README.md` (and `.env.example` only if needed) still need final Step 8D details.

### Exact next action
Add backend receipt API/service tests for invalid/corrupt/oversized/unsafe/path-traversal/cross-user/consent-quota/unavailable/confirm-validation-concurrency-rollback cases, then add Vitest receipt tests and a dedicated Playwright `e2e/receipts.spec.js` using mock extraction, then run targeted suites before any full regression.

## Step 8D verification slice (latest)

- Added backend tests: `backend/tests/test_receipt_extraction.py` (2 passed) — mocked Gemini SDK request construction/response parsing for image+PDF, invalid JSON handling (no live calls). Extended `backend/tests/test_receipt_service.py` (+3): invalid/corrupt PDF rejected, oversized upload rejected, cross-user receipt read denied, confirm rejects inactive category and currency mismatch.
- Targeted receipt backend tests now **8 passed** (`test_receipt_service.py`, `test_receipts_api.py`, `test_receipt_extraction.py`).
- Frontend build PASS (`npm run -s build`).
- Still pending for Step 8D closure: consent/quota/provider-unavailable/retry extraction API tests, storage/DB failure cleanup tests, concurrent duplicate upload/concurrent confirm DB-level proof, broader format/signature/dimension/path-traversal cases, Vitest receipt UI tests, dedicated Playwright receipt suite (16-point flow), Step 8C remaining frontend/browser coverage gaps, full Step 8 docs, and final combined regression.

## Step 8E closure (deterministic forecasting)

### Completed and verified
- Single implementation `backend/app/services/forecasting_service.py`: 24-complete-month history normalized to `date` keys, active-account/currency/owner/void exclusions, transfer independence, moving-average/weighted-ma/trend projections, cashflow, account-balance, category, budget (month-end exhaustion projection), recurring (frequency-normalized monthly equivalents + item detail), savings-goal projections, rolling backtest MAE/WAPE with zero-denominator guard, uncertainty stats, explanation, and insufficient-data reporting.
- `backend/app/api/v1/endpoints/forecast.py`: validated owner-scoped endpoints `/summary`, `/monthly-expenses`, `/monthly-income`, `/cashflow`, `/account-balances`, `/backtest`, `/savings-goal/{goal_id}` with `account_id`/`category_id` filters propagated end-to-end.
- `frontend/src/pages/analytics/Forecast.jsx`: currency/months/method/account/category filters, two Recharts line charts, explanation/uncertainty/backtest, and accessible tables (cashflow, income/expense, category, budget, recurring items, savings goals), with loading/error/insufficient-data states.
- Docs: `docs/FORECASTING.md`.
- Targeted verification: backend `test_forecasting_service.py` + `test_forecast_api.py` + `test_forecasting_matrix.py` (**48 passed**); frontend `src/test/forecast.test.jsx` (**2 passed**); Playwright `e2e/forecast.spec.js` (**2 passed**, including populated deterministic data, charts, filter API requests, accessible tables).

### Still pending (Steps 8F–8J, Step 9, Step 10, Batch 5)
- Replace broken 8F/8G draft services with deterministic, owner-scoped, persistent-review implementations + routers + frontend/tests/docs.
- Implement 8H reports/exports, 8I notifications/admin, 8J AI integration, Step 9 hardening, Step 10 production prep, Batch 5 full regression and exact-SHA CI verification.

## Step 8F / 8G closure update (2026-12-26, local verification)

### Implemented
- 8F unusual spending: deterministic service/API/dashboard/history/review actions (`/anomalies`), owner/currency/active-account/non-void scoped, deduped persistent review state via notification dedupe rows.
- 8G savings insights: deterministic service/API/dashboard/history/review actions (`/savings-insights`), owner/currency scoped, deduped persistent review state.
- Root-cause fix: anomaly/savings queries now include owner-owned or global default categories (`Category.user_id IS NULL`) so default-category transactions are evaluated.

### Verification evidence (actual)
- Backend: `pytest -q tests/test_insights_matrix.py --tb=short` → **31 passed**. `ruff check .` PASS. `ruff format --check .` PASS.
- Frontend: `npm run lint` PASS. `npm test` → **71 passed (14 files)**. `npm run build` PASS.
- Playwright (sequential, browser harness): `e2e/anomalies.spec.js` **3 passed**; `e2e/savings-insights.spec.js` **3 passed**. Covered: empty state, nav/direct route, populated data, filter, acknowledge/dismiss, history after reload, duplicate-generate no-new-rows, owner isolation, mobile viewport + dark emulation.
- Not claimed: full keyboard/a11y audit depth, full error-retry browser matrix, GitHub Actions exact-SHA verification for this checkpoint.

## Step 8H — Reports and export verification

[Reports and exports](REPORTS_AND_EXPORTS.md) describes the preview and file contracts. Section data now uses the same underlying account, budget, goal, forecast, anomaly and recommendation services as the PDF. Annual selection ends at today for the current year. The preview reads the first 100 transactions independently of the PDF limit.

The isolated run passed the 45 initial backend report/workflow cases. The expanded owner test and both new tabular cases then passed separately. Both dedicated browser scenarios and 79 frontend tests passed. The existing login test timed out under default Vitest parallelism. The full two-worker run succeeded with unchanged timeouts. Ruff check, format check, frontend lint and production build passed.

This run used PostgreSQL 16.2 on password-protected loopback and Chromium. The host blocked PostgreSQL Unix sockets, so browser provisioning was adapted in memory. The repository harness is unchanged. Full project CI and the remaining Step 8I work are pending.

## Step 8I local update

See [Notifications](NOTIFICATIONS.md) and [Administration](ADMINISTRATION.md). The patch reuses existing tables. It adds inbox delivery separate from insight review, password change notices, administrative metrics, announcement publication and withdrawal, registration control and a scoped audit view.

Local evidence includes 54 backend tests in the initial admin/auth/workflow pass and 36 in an overlapping follow-up selection covering insight delivery. The frontend passed lint, build and 83 unit tests. Both dedicated admin-inbox browser cases passed with disposable loopback PostgreSQL and headless Chromium using an in-memory transport adaptation for the test environment. Full browser regression and CI remain outstanding. No deployment or live provider verification.

## Step 8J · Integration patch

[AI integration](AI_INTEGRATION.md) connects the dashboard, assistant and receipt workflow. Chat totals are grouped by currency and user. Unsuccessful sends no longer leave empty conversations. Automatic sample receipt extraction is restricted to tests.

Patch validation passed 70 targeted backend tests, 88 frontend unit tests and five dedicated browser tests. Ruff checks, frontend lint and the production build passed. The browser harness used a disposable loopback PostgreSQL database and headless Chromium with an in-memory transport adaptation. Live Gemini, full regression and CI are unverified. No schema changes.
