# API reference

Base URL: `http://localhost:8001/api/v1` in development. The interactive
contract is at [/docs](http://localhost:8001/docs) and the machine-readable
schema at [/openapi.json](http://localhost:8001/openapi.json).

## Conventions

- Health routes are public: `GET /`, `GET /api/health`, `GET /api/v1/health`
  and `GET /api/v1/health/database`. The first three return
  `{"status":"healthy","service":"FinTrack AI API","version":"1.0.0"}`.
  The database probe returns 200 with `database: connected` or 503 with
  `database: disconnected`.
- Protected endpoints require `Authorization: Bearer <15-minute access token>`
  and an active session. Profile and session endpoints additionally require a
  verified, active user; `/auth/admin-check` requires `role=ADMIN`.
- Every POST/PUT/PATCH/DELETE requires `Origin: <exact allowed origin>` and
  `X-FinTrack-CSRF: 1`. All requests use `withCredentials` in the client.
- Success bodies use camelCase-free snake_case field names. Errors use
  `{"error":{"code":"...","message":"...","fields":[...]}}`; 422 `fields`
  contain only locations and types. 429 includes `Retry-After`. Unexpected
  failures return a generic 500.
- Request models forbid extra fields. For example, sending `role`,
  `is_verified` or `id` to `PATCH /users/me` returns 422.

## Authentication

| Method | Path | Request | Success |
| --- | --- | --- | --- |
| GET | `/auth/config` | optional `X-FinTrack-Tab` | `{"google_enabled":bool,"has_session":bool}`; cookie hint is false without the key |
| POST | `/auth/register` | `full_name`, `email`, `password`, `confirm_password` | 202 generic message; verification email |
| POST | `/auth/verify-email` | `token` | 204; consumes token once |
| POST | `/auth/resend-verification` | `email` | 202 generic message |
| POST | `/auth/login` | Email address, passphrase and remember-me flag | Bearer access token, user profile, refresh cookie and `X-FinTrack-Tab` response header |
| POST | `/auth/refresh` | `X-FinTrack-Tab` and matching session cookie | rotated cookie and new access token |
| POST | `/auth/logout` | browser cookies or bearer | 204; presented session families revoked and corresponding cookies cleared |
| POST | `/auth/logout-all` | bearer | 204; all sessions revoked |
| GET | `/auth/me` | bearer | user profile |
| GET | `/auth/sessions` | bearer | list of `session_id`, `session_started_at`, `last_activity_at`, `expires_at`, `current` |
| DELETE | `/auth/sessions/{session_id}` | bearer | 204 for an owned active session, otherwise 404 |
| POST | `/auth/forgot-password` | `email` | 202 generic message |
| POST | `/auth/reset-password` | `token`, `password`, `confirm_password` | 204; sessions revoked |
| POST | `/auth/change-password` | `current_password`, `password`, `confirm_password` | 204; sessions revoked |
| POST | `/auth/google` | CSRF and Origin headers | Google authorization URL in `url` and `X-FinTrack-Tab` response header |
| GET | `/auth/google` | — | 303 redirect for clients able to capture `X-FinTrack-Tab` before following the redirect |
| POST | `/auth/google/link` | bearer and `current_password` | Google authorization URL in `url` and `X-FinTrack-Tab` response header |
| GET | `/auth/google/callback` | One `state`, one `code`, matching flow cookie | 303 to the frontend; `?error=denied&reason=<category>` on denial |
| GET | `/auth/admin-check` | admin bearer | `{"role":"ADMIN"}` |

Passwords must be 15–256 characters; confirmation must match exactly.
Remember me extends the server limit from 7 to 30 days within the signed-in
tab. Both options use HttpOnly, path-scoped session cookies, Secure in production.
Keep access tokens in memory. Retain the tab key from the login or Google start
response only in the initiating tab. Send it to `/auth/config` and `/auth/refresh`;
never put it in a URL or log. Retry a private 401 once after rotation.
See [tab sessions and browser limitations](AUTHENTICATION.md#client-session-behavior).

## Profile

| Method | Path | Request | Success |
| --- | --- | --- | --- |
| GET | `/users/me` | bearer | user profile |
| PATCH | `/users/me` | `full_name` only | updated user profile |

User fields are `id`, `full_name`, `email`, `role`, `is_active`, `is_verified`,
`last_login_at` and `created_at`. Role and verification flags are never
accepted from a payload.

## Financial workspace

The operations below use `/api/v1`, an active verified owner and the
request conventions above. IDs are UUIDs. Never submit owner IDs or computed
balances. Pass money as decimal strings, dates as `YYYY-MM-DD` and currencies
as three uppercase letters. Money and percentage responses have two decimal
places. `POST` creates return 201; archive/restore, reads, edits and voids
return 200. Receipt deletion returns 204.

| Method | Path | Contract |
| --- | --- | --- |
| GET, POST | `/accounts` | All accounts including archived; create with `name`, `account_type`, optional `opening_balance` (0), `currency` (INR), `institution_name`, `description`, `credit_limit`, `color`, `icon`. |
| GET, PATCH | `/accounts/{account_id}` | Details with `current_balance` and `available_balance`; writable fields as above, currency immutable. |
| POST | `/accounts/{account_id}/archive`, `/accounts/{account_id}/restore` | Toggle active status; historical balances are retained. |
| GET, POST | `/categories` | Defaults and custom; optional `kind=INCOME\|EXPENSE`, `include_archived=false`. Create with `name`, `category_type`, optional `icon`, `color`. |
| GET, PATCH | `/categories/{category_id}` | Includes active `usage_count`; update `name`, `icon` or `color` on custom categories. |
| POST | `/categories/{category_id}/archive`, `/categories/{category_id}/restore` | Toggle an owned custom category. |
| GET, POST | `/transactions` | Paginated history (below); create with `account_id`, `category_id`, `transaction_type`, `title`, `amount`, `transaction_date`. Optional `payment_method` (OTHER), `description`, `merchant_name`, `reference_number`, `idempotency_key`. |
| GET, PATCH, DELETE | `/transactions/{transaction_id}` | Detail includes `receipt_count`, `currency`, `is_void`, `voided_at`; patch create fields except request key. DELETE voids once, preserving history. |
| GET, POST | `/transfers` | Paginated list; create with `source_account_id`, `destination_account_id`, `amount`, `transfer_date`, `idempotency_key`; optional `description`, `reference_number`. |
| GET | `/transfers/{transfer_id}` | Includes account names, currency, `reversed` and `is_reversal`. |
| POST | `/transfers/{transfer_id}/reverse` | Opposite transfer after funds checks; returns the same reversal on replay (201). |
| GET, POST | `/transactions/{transaction_id}/receipts` | Metadata list or multipart `file` upload to an active entry. PDF/JPEG/PNG/WebP, 5 MiB maximum. |
| POST | `/receipts/upload` | Multipart `file`, optional `transaction_id` query parameter. The response flags a duplicate file for this owner. |
| GET | `/receipts`, `/receipts/{receipt_id}` | List or read private metadata, processing state, saved extraction and linked transaction. |
| POST | `/receipts/{receipt_id}/extract` | Explicit `use_ai=true`, consent and quota required outside tests. While processing, another extraction, review or new posting conflicts (409). An attempt left processing for over five minutes becomes retryable. |
| PATCH | `/receipts/{receipt_id}/review` | `{"extraction":{...}}` saves draft fields including optional `title`, `account_id`, `category_id`, `line_items`, `notes` and decimal totals. Saving a review leaves the ledger unchanged. |
| POST | `/receipts/{receipt_id}/confirm` | `account_id`, `category_id`, `title`, `amount`, `transaction_date`; optional `currency`, `merchant_name`, `reference_number`, `description`, `notes`, `idempotency_key` and final `extraction`. Posts once using the category type and account currency. Replays return the linked receipt. |
| GET | `/receipts/{receipt_id}/download` | Owner-only binary attachment; the browser also uses it for preview. |
| DELETE | `/receipts/{receipt_id}` | Remove the metadata and clean up the private object. |
| GET | `/finance/summary` | All-time income, expenses, net savings, rate, assets, liabilities, net worth and counts. |
| GET | `/finance/monthly-summary` | `months=6` (1–24); oldest month through current local month, including zero months. |
| GET | `/finance/breakdown` | `kind=EXPENSE` or `INCOME`, `group_by=category` or `account`; all-time `id`, `name`, `amount` rows. |
| GET, PATCH | `/finance/settings` | `currency`, `language`, `timezone`, `theme`, local `today`; only `theme` is writable (`DARK`, `LIGHT`, `SYSTEM`). |

The three summary reads accept `currency=INR` by default. Transaction and
transfer pages return `items`, `total`, `page` (1–1,000,000), `page_size`
(1–100, default 20) and `pages`. History also returns `totals` per currency
over all matching rows, excluding voids and transfers. Filters:

- `search` (up to 100 characters, literal case-insensitive substring),
  `kind=INCOME|EXPENSE|TRANSFER`, `account_id` (either transfer leg),
  `category_id`, `currency`, inclusive `date_from`, `date_to`, `min_amount`,
  `max_amount`, `include_void=false`, `include_transfers=false`. The workspace
  requests combined activity; `kind=TRANSFER` also includes transfer rows.
- `sort=date|amount|title|created` and `order=asc|desc` default to date
  descending with deterministic ties. Rows include `month` (`YYYY-MM`).
- `tag_id`, `source=MANUAL|IMPORT|RECURRING|SUBSCRIPTION|BILL`, `void_only`
  (takes precedence over `include_void`). Rows carry `source` and `tag_ids`.
  Search includes title, description, merchant, reference, category and both
  account names. All filters apply before totals and pagination.
- Request keys are unique per owner and resource type. Retry the same payload
  with the same key. Transfer prefixes `reverse:` and `bill:` are reserved.
- Creates and edits check owner-scoped references and normalized fingerprints.
  An existing external reference conflicts even with confirmation. For a
  `409 possible_duplicate`, review before submitting the same request with
  `?confirm_duplicate=true`. The edited entry is excluded from its own check.

## Schedules, subscriptions and bills

These and the following workflow routes use the verified session and the same
CSRF rules. Workflow operations share 240 requests per minute per owner;
imports, exports and PDFs share a separate 40/minute limit. Plan lists accept
`id`, `account_id`, `category_id`, `currency`, `search`, `status`, inclusive
`date_from` / `date_to`, `sort=date|title|amount`, `order=asc|desc`, `page`
and `page_size` (1–100). `PUT` replaces editable fields. Frequencies are
`DAILY`, `WEEKLY`, `BIWEEKLY`, `MONTHLY`, `QUARTERLY`, `HALF_YEARLY`, `YEARLY`.

| Method | Path | Contract |
| --- | --- | --- |
| GET, POST | `/recurring` | List standalone schedules or create with `title`, `transaction_type`, `amount`, `currency`, `account_id`, `category_id`, `frequency`, `start_date`; optional `end_date`, `description`, `interval_count` (1–365), `mode` (MANUAL default, AUTOMATIC), `reminder_days_before` (0–365). |
| GET, PUT | `/recurring/{id}` | Read or replace an open schedule. A processed anchor cannot be moved. |
| POST | `/recurring/{id}/{action}` | `pause`, `resume` or `cancel`; a linked subscription follows this transition. |
| GET | `/recurring/{id}/preview` | `count=6` (1–24); dates only, no posting. |
| GET, POST | `/recurring/{id}/occurrences` | History (`page`, 20 per page) or process `{"scheduled_date":"2026-01-31","skip":false}`. Returns `PROCESSED`, `SKIPPED` or `FAILED`. Check `error_message` on failure; retry the same date after correction. |
| GET, POST | `/subscriptions` | List or create with `name`, `start_date`, `next_renewal_date`, `billing_cycle`, `amount`, `currency`, `account_id`, `category_id`; optional `trial_end_date`, `mode`, `provider`, `notes`, `reminder_days_before`. |
| PUT | `/subscriptions/{id}` | Edit subscription and linked schedule together. Use `linked_recurring_transaction_id` on the recurring action, preview and occurrence routes for lifecycle and payments. |
| GET | `/subscriptions/summary` | Per currency: active count, monthly/annual equivalents, annual projections by category and actual payments by category (`paid`). |
| GET, POST | `/bills` | List or create with `title`, `amount`, `currency`, `account_id`, `due_date`, expense `category_id` or repayment `destination_account_id`; optional `provider`, `notes`, `bill_type`, `frequency`, `reminder_days` (up to ten offsets, 0–365). |
| PUT, DELETE | `/bills/{id}` | Edit unpaid bill or cancel and retain history. |
| POST | `/bills/{id}/pay` | Returns a paid bill with `payment_transaction_id` or `payment_transfer_id`; retries return the original settlement. |
| GET | `/bills/calendar` | `month=YYYY-MM-DD`; counts by due date for the containing month, excluding cancelled rows. |
| GET | `/upcoming` | `currency` (default INR); overdue count and next four open items per group. |

## Budgets and savings goals

Under `/api/v1`, both resources require an active verified session and share
the workflow limit (240 requests per owner per minute). Send an allowed
`Origin` and `X-FinTrack-CSRF: 1` on writes. Use UUIDs, `YYYY-MM-DD` civil
dates, three uppercase currency letters and positive decimal amount strings.
Money and percentages are returned as fixed two-place strings. Reads are
private and `no-store`. The server supplies the owner.

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/budgets`, `/goals` | Arrays. `include_archived=false`, `page` (1–1000), `page_size` (1–100, default 50). Budgets accept optional `currency`. |
| GET | `/budgets/summary`, `/goals/summary` | One `currency` (default `INR`). Current budget counts, limits, spending, remaining, utilization and items; or non-archived goal counts, total target, total saved, `as_of`, `contribution_trend` and up to five active goals, upcoming dates first. |
| POST | `/budgets` | `amount`, `start_date`, `end_date`; optional `name`, `category_id` (null = overall), `currency`, `period_type` (`WEEKLY`, `MONTHLY` by default, `QUARTERLY`, `ANNUAL`, `CUSTOM`), `alert_thresholds`, `rollover_enabled`, `rollover_cap`. Returns 201. |
| GET, PATCH | `/budgets/{id}` | Current spending and utilization. Patch name, amount, thresholds, rollover flag or nullable cap. Scope, dates and currency are fixed. |
| GET, PUT | `/budgets/{id}/allocations` | Overall budgets only for replacement. `{"allocations":[{"category_id":"…","amount":"125.50"}]}` replaces all; `[]` clears. Up to 100 distinct expense categories within the base limit. Includes actuals and remaining per category. |
| GET | `/budgets/{id}/periods` | `page` (1–1000), 24 records newest first, live open period and closed snapshots including carry in/out. |
| GET | `/budgets/{id}/comparison` | Up to 12 recent periods, previous dates and spending, signed `spending_change` in the budget currency and current daily `trend` on days with spending. |
| POST | `/budgets/{id}/rollover` | `{"period_end":"2026-02-28"}` uses the original inclusive end. After that local day, close once and advance one period. Replaying a closed end returns the current budget. |
| POST | `/goals` | `title`, `target_amount`; optional `description`, `target_date`, `currency`, `linked_account_id`, `icon`, `color`. Returns 201. |
| GET, PATCH | `/goals/{id}` | Saved, remaining, progress, status and nullable estimate. Update creation fields except currency; null clears optional fields. |
| POST | `/goals/{id}/pause`, `/goals/{id}/resume`, `/goals/{id}/complete` | Pause active goals, resume paused goals, or confirm a reached target. Repeating the current state is safe. |
| GET, POST | `/goals/{id}/contributions` | GET: `page` (1–1000), 50 newest first. POST: `account_id`, `amount`, `contribution_date`, `idempotency_key` (1–128 characters), optional `contribution_type` (`DEPOSIT` default or `WITHDRAWAL`) and `notes`. Returns 201 with `contribution` and current `goal`. |
| POST | `/budgets/{id}/archive`, `/budgets/{id}/restore`, `/goals/{id}/archive`, `/goals/{id}/restore` | Retain history. Restoring a budget rechecks overlap. |

The goal summary's `as_of` is the owner's civil date. `contribution_trend` is
empty if there are no eligible goals. Otherwise it returns six calendar months
through that date, oldest first, including zero months. Each point has a
first-of-month `month` date and exact `deposits` and `withdrawals` strings.
Totals include contributions older than this window and goals outside the preview.

Retry a contribution with the same key **and** the same goal, account, amount,
date, type and notes. A changed payload under that owner/key conflicts (409).
Use a new key for a new allocation. Invalid amounts or business rules return
422 or 400, foreign records 404, conflicting states or overlaps 409, and
rate limits 429. See [planning rules](FINANCIAL_CALCULATIONS.md#planning).

## Notifications, tags and selections

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/notifications` | `kind`, `unread_only`, `page` (1–1,000), `page_size` (1–100); visible items, total and unread count in scope. |
| POST | `/notifications/generate` | Check this owner's reminders only; returns `updated`. |
| POST | `/notifications/{id}/read`, `/notifications/read-all` | Single item uses `read=true` or `false`; read-all marks every visible item read. |
| DELETE | `/notifications/{id}` | Dismiss, keeping the deduplication key. |
| GET, PUT | `/notifications/preferences` | `in_app_enabled`, `bill_reminders_enabled`, `recurring_reminders_enabled`, `subscription_reminders_enabled`, `budget_alerts_enabled` (default true). Filter the inbox by `kind=BUDGET_ALERT` or `kind=GOAL_ACHIEVEMENT`. |
| GET, POST | `/tags` | `include_archived` optional. Create with `name` and optional `color` (`#RRGGBB`). Includes `usage_count`. |
| PATCH, DELETE | `/tags/{id}` | Update `name`, `color` or `is_archived`; delete only unused tags. |
| GET, PUT | `/tags/transaction/{id}` | List or replace with `{"tag_ids":[...]}` (up to 20; `[]` clears). |
| POST | `/transactions/bulk` | `transaction_ids` (1–100 distinct), UUID `request_key`, `confirm:true`, `action` (`category` plus `category_id`, `add`/`remove` plus `tag_ids`, or `void`). Atomic; returns `count` and `replay`. A different payload with a used key conflicts. |

## CSV and PDF

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/imports/template` | UTF-8 CSV header: `date,type,amount,currency,description,account,category,reference,tags`. Last two optional; separate tag names with `\|`. |
| POST | `/imports/preview` | Multipart `file` (.csv, UTF-8 with optional BOM, 512 KiB, 500 records) and optional `mapping` JSON string. `columns` maps canonical field to uploaded header; `accounts`/`categories` map uploaded values to authorized UUIDs. Returns `headers`, `missing`, `seen_file`, numbered `rows` and a private batch `id` when mapped. |
| POST | `/imports/{id}/confirm` | Submit only row numbers: e.g. `{"skip":[3,6],"import_possible":[5]}`. All INVALID and EXACT rows must be skipped; each POSSIBLE row requires a decision. READY rows import unless skipped. Preview expires after 24 hours. A committed replay returns the same batch. |
| GET | `/imports`, `/imports/{id}/errors` | History (`page`, ten per page) and CSV of row numbers, review status and errors. |
| GET | `/exports/{kind}`, `/exports-xlsx/{kind}` | `transactions`, `income`, `expenses`, `subscriptions`, `bills` or `occurrences`. Inclusive dates, currency, account and category; ledger exports accept history filters except pagination, with transfers included by default for `transactions`. Repeat `selected=<uuid>` for up to 100 non-transfer entries. 10,000 records maximum. |
| GET | `/reports/preview`, `/reports/pdf` | `report=monthly` (default), `annual`, `custom`, `statement`, `income`, `expenses`, `categories`, `accounts`, `transactions`, `cashflow`, `budgets`, `goals`, `forecast`, `anomalies`, `savings` or `commitments`. Optional `currency`, `account_id`, `category_id`, paired `start_date` and `end_date` (required for custom). Preview includes up to 100 transaction rows for ledger reports. PDF limits: 1,096 days and 1,000 detailed entries. |

Downloads are private attachments with a server-generated `fintrack-` filename.
Oversized reports return a range error rather than silently partial totals.
See [financial workflows](FINANCIAL_MANAGEMENT.md) for retry semantics.

## Analytics and reports

Read-only authenticated endpoints under `/api/v1/analytics` (verified owner,
rate-limited). IDs are UUIDs; no client owner IDs are accepted. Money and
percentages are decimal strings with two decimal places. Transfers are excluded
from income/expense totals and included in balances/net worth effects. Voided
transactions are excluded.

Common filters (where supported): `period` (`today`, `yesterday`, `last_7_days`,
`last_30_days`, `this_week`, `last_week`, `this_month`, `last_month`,
`last_3_months`, `last_6_months`, `this_year`, `last_year`, `custom`),
`start_date`/`end_date` (`YYYY-MM-DD`, required for custom), `interval`
(`auto|daily|weekly|monthly|yearly`), `currency` (default INR), `timezone`
(IANA, default profile timezone), `account_id`, `category_id`. Custom ranges are
bounded (max 1096 days; daily interval max 366 days).

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/analytics/dashboard` | Dashboard payload: window, summary metrics, comparison, income-vs-expenses series, expense categories, monthly summary, recent transactions, account distribution, observations. |
| GET | `/analytics/overview` | Full report: window, comparison, cash-flow series, net worth, category breakdown, accounts, heatmap, observations. |
| GET | `/analytics/income-expenses` | Income/expense/net series for selected range/interval. |
| GET | `/analytics/spending-trends` | Spending trend series (income/expenses/net/cumulative savings). |
| GET | `/analytics/savings` | Savings summary and trend series. |
| GET | `/analytics/expense-categories` | Expense category totals, share, counts, previous comparison. |
| GET | `/analytics/net-worth` | Historical assets/liabilities/net worth points (`available=false` when opening history cannot be reconstructed). |
| GET | `/analytics/accounts` | Per-account balance, income, expenses, net cash flow, transaction count. |
| GET | `/analytics/heatmap` | Daily expense totals/counts for calendar heatmap. |
| GET | `/analytics/comparison` | Current vs previous equivalent-period metric comparison. |
| GET | `/analytics/top-expenses` | Largest expense rows (`limit` 1-20, default 8). |

## Forecasts, insights and AI

See [Forecasting](FORECASTING.md) for the projection methods, filters and
calendar rules. The deterministic insight reads below take `currency` (three
uppercase letters, default `INR`). Send the same currency on review and
generation requests. History covers all currencies for the signed-in owner.

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/anomaly/user`, `/anomaly/transaction/{id}`, `/savings-recs`, `/savings-recs/priority` | Current findings. Recommendations support `min_priority=low\|medium\|high`. |
| GET | `/anomaly/history`, `/savings-recs/history` | Persisted reviews including dismissed items. |
| POST | `/anomaly/generate`, `/savings-recs/generate` | Refresh findings and create deduplicated notifications where enabled. |
| POST | `/anomaly/{id}/{action}`, `/savings-recs/{id}/{action}` | `acknowledge` or `dismiss`. A first review can save the selected current finding directly, without generating other notifications. |
| GET, POST | `/ai/status`, `/ai/usage` (GET); `/ai/consent` (POST) | Check access and usage or update consent with `granted`. |
| GET, POST | `/ai/conversations` | List private chats or create a conversation. |
| GET, PATCH, DELETE | `/ai/conversations/{id}` | Read, rename using `title`, or delete a conversation. |
| GET | `/ai/conversations/{id}/messages` | `limit` 1–500, default 200. |
| POST | `/ai/chat` | `message`, optional `conversation_id`. Requires consent and available quota. |
| GET | `/ai/categorize` | Required `transaction_id` query parameter. Optional `ai_fallback` defaults to false. |
| POST | `/ai/categorize/preview`, `/ai/categorize/bulk` | Preview `merchant_name`, `description` and `transaction_type`, or supply `transaction_ids` for a read-only bulk preview. |
| POST | `/ai/categorize/accept`, `/ai/categorize/reject` | Submit `transaction_id` to apply the current suggestion or keep the manual category. |
| POST | `/ai/categorize/accept-bulk` | `{"categories":{"<transaction UUID>":"<category UUID>"}}`, 1–100 confirmed mappings. Revalidates every suggestion before applying ledger edits atomically. A changed suggestion conflicts (409). |
| GET, POST, DELETE | `/ai/merchant-preferences` | List preferences, save a `merchant` and active `category_id` (default or owned), or delete by `merchant` query parameter. |

## Status codes

| Code | Meaning |
| --- | --- |
| 200 / 201 / 202 / 204 | Success; 202 for intentionally generic email responses. |
| 303 | Google authorization or application callback redirect. |
| 400 | Invalid token, business rule violation, insufficient funds or invalid receipt. |
| 401 | Missing, invalid or revoked identity; failed refresh clears only its matching tab cookie. |
| 403 | CSRF/origin rejection, unverified account, non-admin role or protected default category. |
| 404 | Missing or inaccessible session or financial resource. |
| 409 | Conflicting request key, duplicate category, immutable void/reversal or concurrent refresh. |
| 413 | Import multipart envelope too large or missing a valid Content-Length. |
| 422 | Request validation failure without submitted values. |
| 429 | Rate limit; see `Retry-After`. |
| 503 | Provider unavailable: unconfigured Google, Redis or failed limiter, or disconnected database probe. |
