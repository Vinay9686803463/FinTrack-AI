# Security controls

This document describes controls that are implemented in Step 3, how they were
verified locally, and which settings are required before a deployment. It is
not a claim that external providers have been configured.

## Request boundary

| Control | Implementation |
| --- | --- |
| Transport/origin | Explicit `FRONTEND_URL`/`CORS_ORIGINS`; no wildcard, path, userinfo or query in an origin. Credentialed CORS allows only GET, POST, PATCH and DELETE. |
| CSRF | Every non-safe request must send exactly one allowed `Origin` and `X-FinTrack-CSRF: 1`. The non-simple header forces a successful preflight; CORS is not treated as authorization. |
| Headers | `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, restrictive `Permissions-Policy`, `Cache-Control: no-store` and CSP for auth/profile paths. HSTS in staging/production. |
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
- Refresh tokens are high-entropy opaque values stored only as SHA-256 digests.
  Rotation preserves the family and absolute expiry; replay revokes the family.
  A partial unique index plus user-row locking serializes concurrent writers.
- Cookies are `HttpOnly`, `SameSite=Lax`, path-scoped to `/api/v1/auth`, and
  `Secure` in deployed environments. Failed refresh clears the cookie.
  The browser keeps only access tokens in memory and clears its query cache on
  logout, expiry or deactivation.
- Logout works from cookie or bearer alone. Session listing/revocation is
  owner-scoped; another user's session ID returns 404. Role and verification
  flags cannot be injected through registration or profile updates.
- Google flows use PKCE, signed state/nonce cookies, exact state comparison,
  RS256 JWKS validation and strict claim checks. Email linking requires an
  authenticated password confirmation and the same verified address.

## Data privacy and audit

- All financial reads and writes remain scoped to the authenticated owner.
  UUIDs are identifiers, never proof of ownership. Admins have no owner
  override. These are application controls, not PostgreSQL row-level security.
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
virtual environments and `node_modules` ignored. See
[setup](SETUP.md), [Redis](REDIS_SETUP.md) and [email](EMAIL_SETUP.md).

## Verification and remaining work

The repository's automated suite exercises consent-free CSRF rejection,
insecure-configuration rejection, replay and race handling, redacted 500s,
mocked SMTP/Upstash behavior, concurrent verification, bearer-only logout and
migration preservation of existing token rows. Browser tests check protected
routes, admin denial, two-tab logout, remote revocation, responsive widths,
keyboard access, no horizontal overflow, no storage of sensitive tokens and no
unexpected console errors.

Not yet verified against live services: Google, SMTP, Upstash and Neon. They
require credentials and explicit authorization described in the Step 3 report.
Production deployment, CI and Step 4 financial screens are out of scope.
