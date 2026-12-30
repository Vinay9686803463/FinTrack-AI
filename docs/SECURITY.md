# Security controls

This document describes controls implemented through Step 7, how they were
verified locally, and which settings are required before a deployment. It is
not a claim that external providers have been configured.

## Request boundary

| Control | Implementation |
| --- | --- |
| Transport/origin | Explicit `FRONTEND_URL`/`CORS_ORIGINS`; no wildcard, path, userinfo or query in an origin. Credentialed CORS allows only GET, POST, PUT, PATCH and DELETE. |
| CSRF | Every non-safe request must send exactly one allowed `Origin` and `X-FinTrack-CSRF: 1`. The non-simple header forces a successful preflight; CORS is not treated as authorization. |
| Headers | `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, restrictive `Permissions-Policy`, `Cache-Control: no-store` and CSP on `/api/v1/` responses. HSTS in staging/production. |
| Proxy trust | `X-Forwarded-For` is read only from an exact configured `TRUSTED_PROXIES` address; otherwise the immediate peer is used. |
| Validation | Pydantic models forbid extra fields. Emails are normalized; token values are bounded; passwords use `SecretStr`. Field locations and error types are returned without submitted values. |
| Errors | Unexpected exceptions are caught inside request middleware. Responses say only `Internal server error`; logs record exception type and request ID, never provider text, SQL values, passwords or tokens. |
| Limits | Per-account, per-IP and per-session fixed windows with `Retry-After`. Redis is required outside development/test. |

## Identity and sessions

- Argon2id (64 MiB, t=3, p=2) hashes the exact password string; a dummy hash
  reduces user-enumeration timing. Legacy hashes are rehashed on login.
- Registration, resend and forgot password return the same generic response
  regardless of account existence. Login failures and inactive, unverified or
  absent accounts share one response.
- Access JWTs are short-lived (15 minutes), signed HS256, and checked for
  issuer, strict audience, type, required claims and an active session.
- Refresh cookies are high-entropy opaque values. The database stores a SHA-256
  digest that includes the cookie name selected by the tab key.
  Rotation preserves the family and absolute expiry; replay revokes the family.
  A partial unique index plus user-row locking serializes concurrent writers.
- Cookies are `HttpOnly`, `SameSite=Lax`, path-scoped to `/api/v1/auth`, and
  `Secure` in deployed environments. Renewal requires both the session cookie and
  its matching `X-FinTrack-Tab` key. Failed refresh clears only the selected cookie.
  Access JWTs stay in memory. The client clears private state on logout, expiry
  or deactivation. See [tab handoff and browser limitations](AUTHENTICATION.md#client-session-behavior).
  Finance query keys contain the authenticated owner ID. A refresh with a
  different user or an ended session cannot replay a pending private write.
- Explicit logout revokes sessions presented by the browser's cookies or bearer
  and broadcasts to other tabs. Session listing and targeted revocation are
  owner-scoped; another user's session ID returns 404. Role and verification
  flags cannot be injected through registration or profile updates.
- Google flows use PKCE, signed state/nonce cookies, exact state comparison,
  RS256 JWKS validation and strict claim checks. Email linking requires an
  authenticated password confirmation and the same verified address.

## Data privacy and audit

- All financial reads and writes remain scoped to the authenticated owner.
  UUIDs are identifiers, never proof of ownership. Admins have no owner
  override. These are application controls, not PostgreSQL row-level security.
- The ledger derives ownership from the verified bearer session. Requests
  cannot set computed balances, void flags or other read-only fields. SQL
  uses bound values, allowlisted sort columns and escaped substring searches.
  Missing and foreign detail IDs return 404. Default categories are immutable
  through the finance API.
- Account locks serialize balance checks. Transaction and transfer keys are
  owner-scoped. The service checks edits, transfers, income voids and reversals
  against spendable funds. Void preserves history.
- [Receipt validation](RECEIPT_STORAGE.md) checks decoded content, size, names
  and owner. Preview and download share an authenticated endpoint; files live
  outside the web root. Local storage is not durable on serverless hosts.
- Audit rows record action, actor, session or subject ID and outcome only.
  They never contain raw payloads, secrets, receipt data or financial details.
- Tokens are digest-only. Passwords, API keys, database URLs and provider
  credentials are represented with `SecretStr` or kept out of the process.
- Structured logs record method, route template, status, duration and request
  ID. Query strings, headers, bodies and user identifiers are excluded.

## Rate limits

| Action | Default window | Scope |
| --- | --- | --- |
| Login | 5 / 15 min | account, plus 30 / 15 min per IP |
| Registration | 5 / hour | per IP |
| Verification/resend and forgot password | 3 / hour | address, plus 15 / hour per IP |
| Reset and verify POST | 30 / 15 min | per IP |
| Change password/link confirmation | login limit | account |
| Refresh | 30 / min | session, plus coarse per-IP guard |
| Google start and callback | 30 / 15 min | per IP |
| Receipt upload | 30 / min | verified user |

Redis keys are HMAC-SHA256 of the subject under the signing key, prefixed by
environment and API version, so email addresses and tokens are not stored in
plaintext. Successful logins refund their reserved failure slot. Provider
failure returns 503 without leaking the REST token or URL.

## Deployment requirements

`APP_ENV=staging` or `production` refuses to start unless all of the following
hold:

- HTTPS-only frontend and backend URLs with explicit allowed origins that
  include the frontend; `SECURE` cookies.
- Configured strong `JWT_SECRET_KEY`, `DATABASE_URL`, `SMTP_HOST`,
  `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, Upstash REST URL and
  token.
- Debug and SQL echo disabled, access token lifetime at most 15 minutes and
  refresh/remember lifetimes at most 7/30 days.
- A shared Upstash limiter: local in-memory fallback is allowed only in
  development and test.

Generate a development secret locally with
`.venv/bin/python -m app.core.dev_secret` when `JWT_SECRET_KEY` is blank. Never
print, commit or reuse it. Keep `.env`, `backend/.local-pg/`, `backend/.mail/`,
`backend/.receipts/`, virtual environments and `node_modules` ignored. See
[setup](SETUP.md), [Redis](REDIS_SETUP.md) and [email](EMAIL_SETUP.md).

## Verification and remaining work

The repository's automated suite exercises CSRF rejection,
insecure-configuration rejection, replay and race handling, redacted 500s,
mocked SMTP/Upstash behavior, concurrent verification, bearer-only logout and
migration preservation of existing token rows. Browser tests check protected
routes, admin denial, two-tab logout, remote revocation, responsive widths,
keyboard access, no horizontal overflow, no storage of sensitive tokens and no
unexpected console errors.

## Step 6 data handling

- Verified user IDs come from the session. Owner-scoped predicates and the
  user write lock cover schedules, tags, notifications, jobs, selections,
  imports and exports. An invalid or foreign selection cannot partially apply.
  The worker runs as a trusted application process, outside the browser.
- New workflow operations share 240 requests/minute per user, including
  transaction creation and editing. Import/report/export operations share
  40/minute. No PDF, CSV or preview is public. Response filenames are selected
  by the server. The browser revokes download URLs and discards late results.
- Import requests require Content-Length within 600 KiB, a CSV name without
  path components, recognized text/file MIME type and validated UTF-8 text.
  The parser checks headers, controls, field and row limits, tag/account
  ownership and Decimal precision. Confirmation accepts only decisions.
  Preview contents are cleared at confirmation or by the expiry sweep.
- CSV writer quoting handles separators, quotes and embedded newlines.
  Potential spreadsheet expressions are prefixed with `'`, including leading
  whitespace plus `=`, `+`, `-` or `@`. Typed decimals are formatted separately.
  PDF uses text drawing with a local font and no user-supplied paths, markup
  or network resources. Generated reports and private backups contain sensitive
  financial information and belong outside source control.

## Planning controls

- The same verified bearer session, active session lookup, CSRF and origin
  checks, private `no-store` responses and workflow limiter cover both planning
  routers. Foreign UUIDs return 404, including history and allocation requests
  made by another owner with an administrator role.
- The user row serializes API writes, including overlapping budget creation,
  restoration, rollover and the account-wide unallocated-funds check. Goal
  contributions additionally lock the account then the goal. Owner-matched FKs,
  a category trigger, immutable goal currency, nonnegative allocation trigger
  and partial unique owner/key index provide database checks. The API checks
  the entire replay payload and historical withdrawal floor.
- Planning writes audit the affected entity ID in the same transaction.
  Notification deduplication survives dismissal. Clients build local links
  from known types rather than following arbitrary notification URLs.
  Account balances, notes, keys and descriptions do not belong in diagnostics.

See [Step 4 verification](STEP_4_REPORT.md) for financial isolation tests
and remaining live Google, SMTP, Upstash, Neon and private object storage work.
