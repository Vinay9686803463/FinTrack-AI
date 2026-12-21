# Authentication

FinTrack AI Step 3 adds real identity, sessions and account recovery to the
Step 2 database foundation. The React client never holds a refresh token or a
password after submission; access tokens stay in memory. All privileged routes
require a verified, active user.

## Architecture

```text
Browser                         FastAPI /api/v1                   PostgreSQL
  forms → Zod → Axios             CSRF + Origin → routers           users
  memory access token       →     bearer + active session      →    refresh_tokens
  HttpOnly refresh cookie   →     rotating cookie digest        →    audit_logs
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
| GET | `/auth/config` | Public `google_enabled` and `has_session` flags for the client. |
| POST | `/auth/register` | Create an unverified account and send a verification link (202). |
| POST | `/auth/verify-email` | Consume a verification token exactly once (204). |
| POST | `/auth/resend-verification` | Send a fresh verification link without enumeration (202). |
| POST | `/auth/login` | Issue a 15-minute access token and a rotating refresh cookie. `remember_me` selects 30 days instead of 7. |
| POST | `/auth/refresh` | Rotate the refresh cookie using the shared family and return a new access token. |
| POST | `/auth/logout` | Revoke the current family; also works with only a bearer token when the cookie is already absent (204). |
| POST | `/auth/logout-all` | Revoke every active session for the signed-in user (204). |
| GET | `/auth/me` | Return the current user profile. |
| GET | `/auth/sessions` | List active sessions with `current`, start, last activity and expiry. |
| DELETE | `/auth/sessions/{session_id}` | Revoke one owned session; current-session revocation clears the cookie. |
| POST | `/auth/forgot-password` | Send a reset link if the address is eligible (202). |
| POST | `/auth/reset-password` | Consume a reset token, replace the password and revoke sessions (204). |
| POST | `/auth/change-password` | Confirm the current password, replace it and revoke sessions (204). |
| GET | `/auth/google` | Start the Google authorization-code flow (303). |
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
- Refresh tokens are opaque, high-entropy strings. Only their SHA-256 digest
  is stored. `session_id` is the family ID; one unrevoked successor per family
  is enforced by a partial unique index, and token writers lock the user row
  first.
- Rotation reuses the family ID and absolute expiry while advancing
  `last_activity_at`. Normal sessions last 7 days; `remember_me` lasts 30 days.
  Replaying a rotated token revokes the whole family and writes a denied audit
  event. Concurrent in-flight rotations can return 409 without overwriting the
  winner's cookie. Failed refresh requests clear the invalid cookie.
- The `fintrack_refresh` cookie is `HttpOnly`, `SameSite=Lax`, scoped to
  `/api/v1/auth` and `Secure` in staging/production. `SameSite=None` requires
  `Secure`. No token is written to `localStorage` or `sessionStorage`.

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
Linking requires an authenticated password confirmation and a matching verified
email. A provider error redirects to the client callback with `?error=denied`;
no provider tokens are stored. See [Google OAuth setup](GOOGLE_OAUTH_SETUP.md).

## Client session behavior

- `src/store/authStore.js` holds the user and memory access token in Zustand.
  `src/services/api.js` attaches a bearer token to private requests, coalesces
  simultaneous refreshes and retries once. `navigator.locks` serializes browser
  rotations where available.
- Failed or expired refresh clears the React Query cache and marks the session
  expired. `BroadcastChannel` propagates explicit logout across tabs.
  `ProtectedRoute` rechecks `/auth/me` every five minutes and on tab
  visibility, so deactivation and remote revocation end an open protected tab.
- `/login`, `/register` and recovery pages are public; `/dashboard` and
  `/admin` are protected; `/admin` additionally requires the ADMIN role.
- The minimal authenticated account screen is intentionally small. The full
  personal workspace starts at Step 4.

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

All authentication behavior is covered by `tests/test_auth.py`,
`tests/test_google.py` and `tests/test_security.py` against disposable
PostgreSQL databases. Browser coverage lives in `frontend/e2e/auth.spec.js`
and unit coverage in `frontend/src/test/`. See the
[Step 3 report](STEP_3_REPORT.md) for the exact results of this checkout.
