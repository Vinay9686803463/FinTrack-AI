# Step 8 Report (in progress)

## Checkpoint
- Base: `bd7fa7c37d16927a335d37b81465d9ffcde7a7b2` (Phase 0 complete, CI green).
- Current working checkpoint: Step 8A foundation implemented and locally verified; Step 8B+ not complete.
- Auto-sync: paused.

## 8A — Gemini AI infrastructure (partial/in progress)

### Implemented
- Config: `GEMINI_MODEL`, timeout, retries, daily limit, max input chars (`backend/app/core/config.py`, `backend/.env.example`).
- Dependency: `google-genai==1.75.0` (`backend/requirements.txt`).
- Schemas: `AIStatus/AIResult/AIUsage/AIConsentUpdate/AIUsageSummary` (`backend/app/schemas/ai.py`).
- Service: `AIProvider` interface, `MockAIProvider`, `GeminiProvider` (sanitized errors, bounded retries, config model, structured JSON schema validation path), `AIService` (`backend/app/services/ai_service.py`).
- Consent: persisted in `user_settings.ai_enabled` + `user_settings.ai_data_consent_at` (revocable).
- Usage/quota: `ai_usage_daily` table with atomic Postgres UPSERT quota reservation (`reserve_quota`) before external call; usage tokens recorded; DB-backed across restarts/workers.
- API (authenticated): `GET /api/v1/ai/status`, `GET /api/v1/ai/usage`, `POST /api/v1/ai/consent` (`backend/app/api/v1/endpoints/ai.py`).
- App wiring: `app.state.ai` (`backend/app/main.py`).

### Migration (non-destructive)
- `0009_ai_infrastructure`: adds `user_settings.ai_data_consent_at` and `ai_usage_daily` table/index/unique constraint.
- Disposable DB migration test: `tests/test_database.py` passed (includes upgrade/downgrade/check).
- Dev DB gate satisfied before apply: identity confirmed (`fintrack_dev`, rev `0008_planning_integrity`), timestamped backup created and `pg_restore --list` verified (`/tmp/opencode/fintrack_dev-20261225-101451.dump`), record counts captured, migration reviewed as additive/non-destructive.
- Applied to local dev DB: revision now `0009_ai_infrastructure`; existing counts preserved (users 1, accounts 2, transactions 0, categories 30, savings_goals 0, budgets 0).

### Verification
- `pip check` PASS
- `ruff check .` PASS
- `ruff format --check .` PASS
- `pytest -q tests/test_ai_service.py tests/test_ai_api.py tests/test_database.py` PASS (26 passed)
- No live Gemini API calls made.

### Remaining 8A gaps
- Rich per-user AI preference model (limits/provider toggles beyond consent) not yet exposed.
- More endpoint/timeout/retry failure-path tests needed.
- Frontend consent/status UI pending (part of 8B UI).

## 8B–8J
Not implemented yet.

## Next action
Implement 8B backend: owner-scoped AI conversation/message CRUD + chat endpoint using existing `ai_conversations`/`ai_messages` models, deterministic financial context from existing services, consent/quota enforcement, mock-provider tests; then minimal frontend AI Assistant page/route.

## 8B — AI financial assistant (backend partial)

### Implemented
- Schemas: `backend/app/schemas/ai_chat.py` (conversation/message/chat request/response).
- Service: `backend/app/services/ai_assistant_service.py` (owner-scoped conversation CRUD/list/delete, owner-scoped deterministic financial context aggregates, consent enforcement, quota via AIService, safe 503 on provider unavailable, no autonomous financial mutations).
- Endpoints: `backend/app/api/v1/endpoints/ai_chat.py` (`GET/POST /ai/conversations`, `GET /ai/conversations/{id}/messages`, `DELETE /ai/conversations/{id}`, `POST /ai/chat`).
- Router wired in `backend/app/api/v1/router.py`.

### Verification
- `pytest -q tests/test_ai_chat.py tests/test_ai_api.py tests/test_ai_service.py` PASS (8 passed)
- Ruff check/format PASS for changed files.

### Remaining 8B gaps
- Frontend AI Assistant page/route/sidebar/history/consent UI/safe markdown/loading/retry/mobile/dark-light.
- Prompt-injection hardening tests, ownership tests for conversations/messages, provider failure endpoint tests, financial-context accuracy tests, frontend unit tests, browser E2E.

## 8C–8J
Not started.

## Next safe action
Add 8B ownership/failure tests, then implement frontend AI Assistant page + protected route/nav + consent controls; run frontend lint/tests/build and targeted E2E. After 8B verified, continue 8C categorization.

## Checkpoint update (this turn)
- Added 8B backend ownership and provider-failure tests: `backend/tests/test_ai_chat.py` now covers consent-required flow, owner-scoped conversation access/delete (404 for other user), and provider-unavailable 503.
- Verification: `pytest -q tests/test_ai_chat.py` PASS (3 passed). Previous targeted suite: 8 passed before this addition.
- Working tree remains uncommitted; auto-sync paused; no live Gemini calls; no new migration applied.

## Remaining (exact)
- 8B backend still missing: rename conversation endpoint, explicit conversation GET, message/conversation size limits, stronger prompt-injection guards, concurrency/quota race test, financial-accuracy tests, full unauth/CSRF coverage.
- 8B frontend missing entirely: protected AI Assistant route/page, sidebar nav, conversation list/search/rename/delete, chat UI, safe markdown, consent/quota UI, loading/retry/errors, responsive/dark-light, frontend tests, Playwright E2E.
- 8C-8J not started.

## Next action
1. Finish 8B backend gaps (rename/get endpoints + tests for ownership/quota/concurrency/financial accuracy).
2. Implement frontend AI Assistant page (`frontend/src/pages/assistant`), route in `AppRoutes.jsx`, sidebar link in `WorkspaceLayout.jsx`, API client methods in `frontend/src/services/financeService.js` (or `aiService.js`), then lint/test/build + Playwright.
3. Continue 8C after 8B verified.
