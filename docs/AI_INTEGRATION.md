# Step 8J · Financial insights

The dashboard links to the assistant, forecasts, unusual spending, savings and receipt review. Opening it reads the signed-in user's status without generating a reply. Forecasts, deterministic insights and manual receipt review remain usable without provider configuration.

## Data boundaries

The dashboard, assistant and receipt views share the same account-specific status key. The server enforces consent and reserves daily requests before external processing. The displayed allowance renews at midnight UTC. A provider failure can consume a request. Configured means a key is present. It does not guarantee that the provider will respond.

Chat sends the typed question plus account, budget and goal counts and separate currency totals for lifetime and current month through today's UTC date. Voids and future transactions are excluded. The prompt has no transaction titles, merchant names or prior transcript. Do not include secrets in questions. Saved chat history remains available on revocation. The newest messages are displayed chronologically. Images and live links in assistant Markdown are suppressed.

The assistant cannot infer category-level amounts from these totals. Use the reports page to verify amounts. Chat cannot move money. Provider requests use the configured timeout in milliseconds after conversion from seconds.

The request quota is reserved atomically per user and UTC date before provider work; provider failures remain charged. Token totals are attributed to the reservation date even if a call crosses midnight. A provider request already in flight cannot be recalled after consent revocation.

## Receipts

Outside tests, use Review for manual entry. Choosing extraction requires consent, available quota, configuration and a per-file confirmation in the UI. Confirming sends the file to Gemini and may incur provider charges. Review extracted values before creating a transaction. The API rejects implicit sample extraction outside test mode. Legacy clients must explicitly request use_ai=true to request external extraction.

## Verification

Run the following from backend with the project virtual environment on PATH. Use only the project's disposable test harness.

```bash
python -m pytest tests/test_ai*.py tests/test_receipt*.py tests/test_categorization*.py -q
python -m tests.browser e2e/ai-integration.spec.js e2e/assistant.spec.js e2e/receipts-standalone.spec.js e2e/receipts.spec.js
```

From frontend run npm run lint, npm test -- --maxWorkers=2 and npm run build. Test responses are synthetic. No live provider, production storage or deployment is verified by these checks.

For the Step 9F threat review, confirmed boundaries, severity summary and residual limitations, see [AI Security and Privacy](AI_SECURITY_AND_PRIVACY.md).
