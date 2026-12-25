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

### Remaining limitations
- Live Gemini provider is not exercised (no API key/cost in this environment); the mock provider is used in automated E2E via `backend/tests/browser.py`.
- Message ordering within a conversation relies on `created_at`; truly serialized per-conversation processing is not enforced by a row lock (concurrent requests all persist; ordering may interleave).
- Step 8C categorization not started.

## Next action
Implement Step 8C (transaction categorization) after the full E2E suite and CI are green.

## Checkpoint update (this turn)
- Backend 8B gaps closed: prompt-injection guard, input limit validation, void-aware financial context, deletion cascade coverage, concurrency and quota race tests, financial accuracy tests.
- Frontend 8B: AI Assistant page completed with safe Markdown (react-markdown), loading/error/retry states, consent gating, usage/quota display, responsive CSS; unit tests (7) and dedicated Playwright spec (2 tests) added.
- No live Gemini calls; no database resets; no migrations added; no Google OAuth credentials changed.
