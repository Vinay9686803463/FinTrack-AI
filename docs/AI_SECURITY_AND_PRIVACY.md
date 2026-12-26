# Step 9F — AI Security and Privacy

## Scope and result

This review covers authenticated assistant chat, Gemini requests, account-specific consent, daily quota, conversation storage, receipt extraction, frontend rendering, and the boundary between recommendations and ledger writes. Automated checks use synthetic records and mocked providers. No Gemini request, live credential, persistent database, or production service was used.

**Severity summary:** no critical or high issue was confirmed. Two low-severity hardening gaps were fixed: token usage crossing UTC midnight was attributed to the wrong day, and the assistant UI waited for status refetch after a successful consent write instead of applying the authoritative response immediately. No schema change was required.

## Data flow and retention

1. A verified, active authenticated session reaches `/ai/status`, `/ai/consent`, `/ai/chat`, and owner-scoped conversation routes. The backend loads `UserSettings` by the authenticated user ID; browser state does not authorize provider calls.
2. Consent is persisted as `ai_enabled` plus `ai_data_consent_at`. The server rejects chat without both. Revocation clears both values; existing conversation history remains available under the established retention behavior.
3. Before chat provider work, the backend constructs context from the caller's own non-void transactions joined to accounts owned by that caller, ending on the current UTC date. It sends separate currency totals (lifetime and month to date), account/budget/goal counts, and the current question. The prompt excludes email, names, credentials, IDs, transaction descriptions/titles, merchant names, and prior transcript messages.
4. Gemini returns text to the backend. The app returns the response and persists the user's message and assistant response in that user's conversation. Conversation list, message, rename, and delete operations filter by owner. Deleting a conversation cascades to its messages. Revocation does not delete history.
5. Receipt files are size/type/signature checked and stored privately with owner-scoped keys and SHA-256 deduplication metadata. Upload alone does not call Gemini. In production, the UI asks for separate per-file confirmation and calls extraction with `use_ai=true`; the endpoint also requires server-side consent and available quota. Gemini receives the receipt bytes and a fixed extraction instruction. Extracted fields are stored for review. Only the user's explicit confirmation route can create a transaction; that path validates owner, account, category, currency, amount, and idempotency.
6. Logs record provider/model, latency, token totals, and exception type only. Raw questions, prompts, provider responses, receipt bytes, API keys, and credentials are not logged by these AI services. API error responses are sanitized.

## Findings and changes

| Severity | Finding | Status |
|---|---|---|
| Low | Successful provider usage recorded against the current UTC date rather than the date on which quota was reserved. A request crossing midnight could lose token totals from the reservation day. | Fixed: the reservation returns its usage date and the provider result updates that same row. Regression test covers a synthetic midnight rollover. |
| Low | Consent mutation invalidated status but did not apply its authoritative response immediately, allowing dashboard/assistant/receipt views to briefly show stale consent. | Fixed in assistant query cache: the successful backend status replaces the owner-scoped cached status used by all three views. UI regression verifies the granted state. |
| Informational | The daily quota is a request reservation, not a provider-success count. Failed provider attempts remain charged as documented. Provider retries happen within that one reserved request. | Existing documented policy retained. |
| Informational | Revocation prevents requests whose server-side consent check occurs after revocation. A provider request already in flight cannot be recalled from Gemini. | No durable cancellation mechanism exists; UI and server enforcement remain in place. |
| Informational | User questions and assistant responses are retained in owner-scoped conversation storage until the user deletes the conversation. | Existing documented behavior retained. |

## Controls verified

- Consent is server-enforced for assistant and non-mock receipt extraction; mock providers are test-only and production extraction cannot silently use the sample response.
- Consent state is per `UserSettings.user_id`, persisted in PostgreSQL, and returned by the API. Authenticated ownership prevents another account from reading or changing it.
- Quota reservation uses a PostgreSQL atomic `INSERT ... ON CONFLICT ... DO UPDATE ... WHERE request_count < limit ... RETURNING` keyed by user and UTC date. It is committed before external work. Failed requests remain charged. The UI and receipt extraction use the same user's daily counter.
- Provider timeout is configured in seconds and converted to the SDK's milliseconds. Chat retries are bounded by configured `gemini_max_retries`; error logs include exception type only. Empty and invalid structured extraction responses are rejected and sanitized.
- Financial context groups `Decimal` aggregates by currency, filters owner on transactions and accounts, excludes voids and future-dated entries, and computes current month from UTC month start. It contains no row-level transaction history. Transfers do not enter income/expense totals as transfer rows.
- Conversation reads/mutations are owner-filtered. Existing history survives revocation. Chat provider failures do not create a conversation or persist partial messages. Message retrieval is chronological and bounded.
- Receipt access, download, review, extraction, and confirmation are owner-scoped. Upload limit is 5 MB with supported PDF/JPEG/PNG/WebP checks, content/signature validation and private storage. Duplicate receipt upload detection remains owner-specific and does not silently delete uploads. Confirmation is explicit and idempotent.
- Assistant output is rendered with `react-markdown`; raw HTML is not enabled, images and links are disallowed. AI text has no tool/action interface. Transactions can only be created through the separate reviewed receipt confirmation flow or normal authenticated finance APIs.
- Logout clears React Query cache; account-specific keys isolate status, messages, and conversations. Dashboard, assistant and receipt components use the same owner-scoped AI status key. Manual receipt review and other finance features remain available without consent.

## Verification performed

Verification completed against isolated synthetic PostgreSQL and mocked AI providers:

- Targeted AI, receipt, categorization and financial backend regressions: **85 passed**.
- Full backend suite: **391 passed**; `pip check`, Ruff check and format check passed.
- Frontend: lint passed, **91 tests passed**, and production build passed.
- Dedicated AI/assistant/receipt browser regressions: **5 passed**.
- Full browser suite: **44 passed** after clarifying the existing logout layout test to exclude intentionally ellipsized account email text from its text-overflow heuristic. The element remains checked for viewport bounds and overall page width.
- Disposable PostgreSQL Alembic upgrade reached `0011_receipt_hash_and_extraction`; `alembic heads` reports that sole head and `alembic check` detected no model differences.

The user-provided Step 9E checkpoint also reports 91 frontend tests, 44 browser tests, and GitHub Actions run 51982108558 passed in 11m22s. This review reran frontend and browser verification locally; it did not run CI.

## Remaining limitations

- No live Gemini, Google OAuth, SMTP, Upstash, production infrastructure, or paid API verification.
- No full dependency CVE scan; `pip check` is dependency compatibility only.
- Global request-body-size enforcement still needs deployment/reverse-proxy verification. Receipt endpoint reads are bounded, but this is not proof of a global body limit.
- A revocation cannot recall a request already accepted by the external provider.
- Provider-side retention and processing terms are not verified by local automated tests.
- No production-scale performance or penetration test was run.

## Incremental review after 4832980

The follow-up changes keep the existing reservation date and consent response handling. At admission, the service checks persisted consent under a row lock even for injected text providers. The lock ends at reservation commit. An already admitted operation may finish after revocation. Failures can consume a request. The usage summary samples its UTC day once.

Provider exception text is no longer copied into receipt error metadata or chat error details. Existing rows are unchanged. A mock receipt extractor injected outside test mode is rejected. The optional single-transaction AI categorization fallback can send merchant, description and allowed category names. Chat uses a separate aggregate context. On account or session change the assistant clears draft and selection state. The consent mutation cancels stale status reads before updating the active owner's cache.

The earlier verification totals describe the original implementation. On this candidate, frontend lint, 93 tests and build passed. Backend dependency checks, Ruff and 70 tests passed. Missing PostgreSQL tooling caused 329 skips, including the new concurrent last-slot check. Browser checks remain open. Run the included verification script in an isolated copy before accepting these changes. No database migration is required.
