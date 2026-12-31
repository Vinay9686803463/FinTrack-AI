# Authentication

**Sign in separately in each tab.** Refreshing the same tab keeps you signed in.
Closing it and opening FinTrack in a new tab requires a fresh password or Google
sign-in, even with **Remember me in this tab** checked. **Sign Out** ends access
across FinTrack tabs in that browser profile. Use it before leaving a shared
computer. See [browser limitations](#browser-limitations).

## Architecture

```text
Browser                         FastAPI /api/v1                   PostgreSQL
  forms → Zod → Axios             CSRF + Origin → routers           users
  memory access token       →     bearer + active session      →    refresh_tokens
  tab key + HttpOnly cookie →     rotating cookie digest        →    audit_logs
  BroadcastChannel logout         Google PKCE / SMTP / Upstash        token tables
```

- `app/api/dependencies.py` resolves settings, CSRF, bearer identity, active
  and verified users, and the admin role. `app/api/v1/endpoints/auth.py` and
  `users.py` are intentionally thin.
- `app/services/auth_service.py`, `token_service.py`, `email_service.py` and
  `google_auth_service.py` own the behavior. `app/repositories/` performs
  user-first row locking and session revocation.
- `app/models/refresh_token.py` and migration `0002_auth_sessions` extend the
  Step 2 token table with session family, rotation and activity fields. No
  table was replaced and no user data was rewritten.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/auth/config` | `google_enabled` and a cookie-presence hint for the supplied `X-FinTrack-Tab` key. |
| POST | `/auth/register` | Create an unverified account and send a verification link (202). |
| POST | `/auth/verify-email` | Consume a verification token exactly once (204). |
| POST | `/auth/resend-verification` | Send a fresh verification link without enumeration (202). |
| POST | `/auth/login` | Issue an access JWT, session cookie and `X-FinTrack-Tab` response header. |
| POST | `/auth/refresh` | Require the matching tab header and cookie, rotate that cookie, and issue a new access JWT. |
| POST | `/auth/logout` | Revoke the families presented by this browser's cookies and any valid bearer (204). |
| POST | `/auth/logout-all` | Revoke every active session for the signed-in user (204). |
| GET | `/auth/me` | Return the current user profile. |
| GET | `/auth/sessions` | List active sessions with `current`, start, last activity and expiry. |
| DELETE | `/auth/sessions/{session_id}` | Revoke one owned session; current-session revocation clears the cookie. |
| POST | `/auth/forgot-password` | Send a reset link if the address is eligible (202). |
| POST | `/auth/reset-password` | Consume a reset token, replace the password and revoke sessions (204). |
| POST | `/auth/change-password` | Confirm the current password, replace it and revoke sessions (204). |
| POST | `/auth/google` | Start sign-in in the SPA. Return the Google URL and a fresh `X-FinTrack-Tab` header. |
| GET | `/auth/google` | Redirect form of the start endpoint (303) for clients that can retain the response header. |
| POST | `/auth/google/link` | Confirm the password, then start a flow that links Google to this verified account. |
| GET | `/auth/google/callback` | Complete Google login or linking and start a session. |
| GET | `/auth/admin-check` | Return `{"role":"ADMIN"}` only for an active, verified admin. |
| GET/PATCH | `/users/me` | Read or update only `full_name`; extra fields are rejected. |

Every mutating request must send `Origin: <exact allowed origin>` and
`X-FinTrack-CSRF: 1`. Credentialed CORS permits only the configured origins and
GET, POST, PUT, PATCH and DELETE methods. See [API reference](API_REFERENCE.md).

## Passwords

- Passwords are **15–256 characters**, including spaces and Unicode. The exact
  submitted string is hashed; NFKC/casefold/strip are used only for the local
  common-password comparison.
- Argon2id uses `memory_cost=65536` KiB (64 MiB), `time_cost=3` and
  `parallelism=2`. Legacy hashes are transparently rehashed on successful
  login. Failed or absent accounts verify against a dummy hash to reduce timing
  differences.
- The 30,000-entry `zxcvbn` frequency list plus predictable-pattern checks
  reject common or repeated passphrases. Client-side strength feedback mirrors
  the server policy but the server remains authoritative.
- Passwords are Pydantic `SecretStr`; validation errors, request logs, audit
  rows, emails and unexpected-error responses never contain their values.

## Access and refresh tokens

- Access tokens are HS256 JWTs signed with a strong `JWT_SECRET_KEY`, with
  `sub`, `sid`, unique `jti`, `type=access`, `iss`, `aud`, `iat` and `exp`.
  Lifetime is 15 minutes; `exp` is also capped at the parent session expiry.
  A token is rejected if its session family is no longer active, if the user is
  inactive, or if any claim, signature, issuer or audience is wrong.
- The server generates two independent random values: a tab key and an opaque
  refresh cookie value. The first 32 hex characters of SHA-256 of the key select
  a cookie named `fintrack_refresh_<selector>`. The existing `token_hash` column
  holds SHA-256 of `cookie_name:cookie_value`. Renaming a cookie cannot rebind it
  to another key. `session_id` is the family ID; one unrevoked successor per family
  is enforced by a partial unique index, and token writers lock the user row
  first.
- Rotation reuses the family ID and absolute expiry while advancing
  `last_activity_at`. The default server limits are 7 days, or 30 days with
  `remember_me`. Both modes issue session cookies without `Expires` or `Max-Age`.
  Replaying a rotated token revokes the whole family and writes a denied audit
  event. Concurrent in-flight rotations can return 409 without overwriting the
  winner's cookie. A 401 clears only the matching cookie; a missing or incorrect
  key cannot erase another tab's session.
- Refresh cookies are `HttpOnly`, host-only, `SameSite=Lax`, scoped to
  `/api/v1/auth` and `Secure` in staging/production. A new sign-in trims the
  browser's refresh cookies to 16 to limit header growth from closed tabs.
  Older open tabs may then need to sign in again. The legacy `fintrack_refresh`
  cookie cannot refresh and is cleared on the next login. Roll out the API
  and SPA together; existing sessions will need a fresh sign-in to renew.

## Email verification and recovery

- Verification links last 24 hours and reset links 30 minutes. Links use a URL
  fragment; the client removes the fragment before React initializes and then
  sends an explicit POST to consume the token.
- Registration, resend and forgot-password responses are identical whether or
  not an eligible account exists. Role, verification and active status cannot
  be supplied by a client.
- Reset and password changes revoke all sessions, clear the cookie and send a
  notification email. Changing the password requires re-confirming the current
  password and is rate limited.
- Concurrent verification consumption yields one success and one 400 because
  token lookup uses `FOR UPDATE`. Links are single use.

## Google sign-in

Google uses the authorization-code flow with PKCE `S256`, a signed 5-minute
state/nonce/verifier cookie, strict state comparison, RS256 ID-token validation
against Google's JWKS, issuer/audience/`azp`/nonce checks and `email_verified`.
Each flow cookie is scoped to its own state and carries the tab's cookie selector.
The SPA saves the new key before leaving for Google. Only a successful callback
navigation in the initiating tab within five minutes can use this pending key.
Opening the callback URL alone never grants access. The key stays out of URLs.
Linking requires an authenticated password confirmation and a matching verified
email. A denied sign-in redirects to the client with `?error=denied&reason=<category>`.
Provider tokens are never stored. The API keeps provider and database diagnostics
out of the redirect. See [callback troubleshooting](GOOGLE_OAUTH_SETUP.md#5-diagnosing-a-denied-callback).

## Client session behavior

- `src/store/authStore.js` holds the user, access JWT and tab key in memory.
  The browser shares cookies across tabs. A new tab has no key, so it skips
  `/auth/refresh` even if the API claims a cookie exists. The API independently
  requires exactly one valid key and a matching cookie before rotation.
- `src/services/tabSession.js` uses `sessionStorage` only to pass the key
  between documents. On `pagehide` it records the key and timestamp. The next
  document removes the entry before it checks it. Ordinary renewal requires a
  reload or navigation already underway when the old page was hidden, a
  handoff at most 30 seconds old, and a previous same-origin entry when the
  browser exposes navigation activation. History restores and discarded pages
  fail closed. The Google round trip uses the separate rule above.
  Neither JWTs nor refresh cookies enter Web Storage; nothing is placed in
  `localStorage`. Treat the tab key as sensitive and redact it at proxies.
- Two signed-in tabs can renew independently, including different accounts.
  `src/services/api.js` attaches a bearer token to private requests, coalesces
  simultaneous refreshes and retries once. `navigator.locks` serializes browser
  rotations where available.
- Failed or expired refresh clears the React Query cache and marks the session
  expired. `BroadcastChannel` propagates explicit logout across tabs, including
  other accounts in the same browser. Other browsers retain their own sessions.
  Targeted revocation and password changes remain scoped to the affected user.
  `ProtectedRoute` rechecks `/auth/me` every five minutes and on tab
  visibility, so deactivation and remote revocation end an open protected tab.
- `/login`, `/register` and recovery pages are public; `/dashboard` and
  `/admin` are protected; `/admin` additionally requires the ADMIN role.

### Browser limitations

Browsers do not reliably announce a tab close. FinTrack sends no logout request
on close. Losing the tab key prevents a fresh tab from renewing, even if
`pagehide` never fired. The server may still list that session until expiry
or revocation. An already issued bearer remains valid until its own expiry or
revocation. Use **Sign Out** for immediate server-side revocation.

Session restore can preserve cookies and `sessionStorage`. FinTrack rejects
stale handoffs and hides a page entering the back/forward cache; on a persisted
`pageshow` it clears private state and reloads signed out. A browser that
resumes the entire live document without a lifecycle signal, or reproduces
all the signals of a real reload, cannot be distinguished reliably by a web app.
Same-origin malicious scripts or access to browser memory also fall outside
this protection. If storage or timing information is blocked, a navigation
is interrupted, or startup takes too long, even a real reload can require
sign-in. Google sign-in needs per-tab storage for the provider round trip.

## Roles and administrator promotion

Application roles are `USER` and `ADMIN`; role changes are never accepted from
an API payload. An operator promotes an existing account only with direct
database access and an interactive confirmation:

```bash
cd backend
.venv/bin/python -m app.db.promote_admin \
  --user-id <verified-active-user-uuid> \
  --expected-database <confirmed-database-name>
```

The command checks the current database name, requires an active, verified
`USER`, sets `ADMIN`, revokes that user's sessions and records an audit entry.
It cannot promote itself through HTTP and does not grant PostgreSQL privileges.

## Local development

Start the persistent private database and API together:

```bash
cd backend
.venv/bin/python -m app.db.local
```

This uses the ignored `backend/.local-pg/` cluster and seeds a new cluster once.
With no SMTP host configured, messages are written as private `.eml` files to
the ignored `backend/.mail/` directory; nothing is sent externally. Tests use
an in-memory outbox or a temporary capture directory.

## Verification

`tests/test_auth.py`, `tests/test_google.py` and `tests/test_security.py` use
disposable PostgreSQL databases. Browser coverage lives in `frontend/e2e/`
(`auth.spec.js`, `logout.spec.js`, `tab-session.spec.js`), and client unit
coverage in `frontend/src/test/session.test.js`. See [testing](TESTING.md).
