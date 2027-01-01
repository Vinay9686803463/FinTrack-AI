# Production security and monitoring

This document records the defensive controls implemented and locally verified
for Step 10, plus the residual risks and manual operational checks. It is not
evidence of a live production penetration test or provider verification.

## Transport, origins, cookies, and CSRF

- Deployed environments require HTTPS `FRONTEND_URL`, `BACKEND_URL`, and every
  `CORS_ORIGINS` entry; `BACKEND_URL` and `FRONTEND_URL` must resolve to the
  same public site origin in the supported same-site Vercel proxy architecture.
- Cookies are set with `HttpOnly`, `Secure=true`, `SameSite=Lax` (in deployed
  settings), host-only (no `Domain` attribute), and narrow paths:
  `fintrack_refresh_<selector>` → `/api/v1/auth`; `fintrack_google_<state digest>` →
  `/api/v1/auth/google/callback`. `SameSite=None` is rejected without Secure
  and is not needed behind the same-site rewrite proxy.
- State-changing requests require BOTH an exact `Origin` match against
  `CORS_ORIGINS` (list-valued exact comparison) and `X-FinTrack-CSRF: 1`;
  CORS is restricted to explicit origins/methods/headers with credentials.
- Vercel API proxy rewrites must preserve `Origin`, `Cookie`, `Authorization`,
  `X-FinTrack-CSRF`, `X-FinTrack-Tab`, `Content-Length`, `Content-Disposition`, and
  `Cache-Control`. Forward `X-FinTrack-Tab` in both directions and redact it in logs.
  The proxy keeps cookies first-party and avoids split-domain third-party cookie
  blocking.

## Authentication and abuse controls

- Argon2id password hashing, password strength checks, short-lived JWT access
  tokens (15 minutes in production), rotating opaque refresh tokens with family
  revocation and reuse detection, email verification, single-use password reset
  and change flows. Refresh requires a [tab key](AUTHENTICATION.md#client-session-behavior)
  alongside the session cookie, including for Remember me.
- Google OAuth uses PKCE S256, signed state/nonce/verifier flow cookie,
  strict audience/issuer/expiry/azp/email verification checks, and never exposes
  provider tokens to the browser.
- Shared fixed-window rate limiting is required in deployed environments
  through Upstash Redis (HTTPS, token required, atomic Lua increment/TTL and
  refund, provider errors sanitized to 503). Process-local fallback is allowed
  only in development/test.
- The scheduler endpoint `POST /api/v1/tasks/run` is not public: it requires
  constant-time Bearer `CRON_SECRET` (minimum 32 characters in deployed
  validation), is rate limited, returns generic retry-safe 503 on internal
  failure, and reuses per-owner locks/occurrence/reminder dedupe guarantees.
- Deployed configuration rejects debug mode, DB echo, local/socket/unencrypted
  database hosts, pooled migration URLs, placeholder/low-variety secrets,
  incomplete provider configuration, insecure S3 endpoints, and weaker
  cookie/token lifetime settings.

## HTTP response and request hardening

- Backend middleware adds `X-Request-ID` (random per request), `nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, restrictive
  `Permissions-Policy`, `X-Permitted-Cross-Domain-Policies: none`, and HSTS in
  staging/production. All `/api/*` responses get `Cache-Control: no-store` and
  a restrictive `Content-Security-Policy: default-src 'none'; frame-ancestors
  'none'`.
- Frontend `vercel.json` sets long-lived immutable caching only for hashed
  assets, no-cache for HTML, a self-only CSP (with `blob:` only for receipt PDF
  previews), and baseline security headers. `index.html` also includes
  `referrer=no-referrer`.
- Request-body limiting middleware enforces `REQUEST_MAX_BODY_BYTES` (default
  6 MiB) using both declared `Content-Length` and replay-buffered chunked
  bodies for mutating methods; rejected requests get JSON 413 with no-store and
  security headers. Existing 5 MiB receipt validation and 600 KiB CSV preview
  limits remain in place.
- On-demand API documentation is disabled in `APP_ENV=production`
  (`/docs` and `/openapi.json` return 404).
- `.env`, credentials, tokens, private keys, database dumps, and receipts are
  excluded from Git via `.gitignore`; examples contain only placeholders.

## Logging, errors, and monitoring

- Logging uses structured one-line JSON (`python-json-logger`) with request IDs,
  method, route template, status, duration, scheduler counts, and sanitized
  provider failure categories. The redacting formatter scrubs sensitive keys
  (password/secret/token/cookie/authorization/email/Database URL etc.) and
  patterns (Bearer tokens, URL credentials, query secrets, email addresses)
  while preserving safe token-count metrics.
- HTTP/client library debug logs (`httpx`, `httpcore`, Upstash, boto3/botocore,
  urllib3) are quieted; Uvicorn access logs are disabled to avoid callback query
  or credential leaks.
- Unexpected exceptions return generic `500 internal_error` with `X-Request-ID`.
  The `http.unexpected_error` event records the matching `request_id`, route
  template, exception type and validated PostgreSQL `sqlstate` when available.
  For `42P01`, `relation` appears only for a recognized authentication table.
  Unknown names, raw driver messages, SQL and parameters are omitted. See
  [login database checks](NEON_SETUP.md#diagnosing-login-sqlstate-42p01).
- Validation errors omit input values; database/provider/S3 errors are mapped
  to fixed safe messages. Receipt filename/content-type/PDF-active-feature/
  animation/size checks are retained.
- Public health is minimal: `/`, `/api/health`, `/api/v1/health` liveness do not
  touch external services; `/api/health/ready` and `/api/v1/health/ready` report
  only a boolean database up/down and return 503 when unavailable.
- **Optional monitoring configuration:** no paid APM SDK or external monitoring
  service is bundled or enabled. The recommended production setup is to use
  Vercel runtime log drains/alerting on the JSON logs (filter `http.unexpected_error`,
  `tasks.run_failed`, `db.unavailable`, `mail.delivery_failed`, `ai.provider_failure`,
  HTTP 5xx/429 rates), plus an external uptime check on `/api/health` and
  readiness alerts on `/api/health/ready`. If adding a vendor SDK later, keep
  its DSN/key in backend-only environment secrets, enable send-default-PII off,
  and re-run log-redaction/privacy tests; do not put monitoring secrets in the
  frontend build.

## Dependency audit and residual risk

Step 10A audited dependencies locally:

- Backend `pip check`: **PASS** (`No broken requirements found` for Python
  3.12.16 in `backend/.venv`). `boto3==1.45.8` was added for the opt-in S3
  receipt adapter; no major upgrades or force fixes were applied. Outdated
  patch/minor releases were reviewed and left unchanged to avoid unrequested
  churn; the major `google-genai`/`websockets` jumps were explicitly avoided.
- Backend vulnerability scan via ephemeral `uvx pip-audit -r
  backend/requirements.txt`: **1 known advisory** —
  `Pillow 13.0.0` / `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`), with **no fix
  version available** at audit time (13.0.0 is the latest installed/available).
  The advisory requires an application to run `PIL.ImageMath` divide/modulo
  with `-1` on a crafted mode-`I` **TIFF**. FinTrack does not use `ImageMath`,
  and receipt validation only permits PDF/JPEG/PNG/WebP; TIFF is rejected even
  when declared as another allowed image type (covered by a regression test).
  Keep Pillow monitored for a patched release and update in the normal
  dependency process.
- Frontend `npm audit` and `npm audit --omit=dev`: **0 vulnerabilities** across
  the installed tree.

## Residual limitations and manual verification

- Live Neon, Vercel, Google OAuth, Gmail SMTP, Upstash, Gemini, and S3
  operations were not executed or verified; provider dashboards must be
  configured manually as linked from [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).
- Live proxy preservation of headers/cookies, Vercel Schedules delivery, S3
  bucket privacy, and real provider failure/rate-limit behavior require
  post-deployment smoke tests.
- No automated global DDoS/WAF, bot management, malware scanner, or external
  log retention is included; configure platform-level protections appropriate
  to the deployment.
- Recovery and incident procedures are in [ROLLBACK_GUIDE.md](ROLLBACK_GUIDE.md)
  and [MIGRATIONS.md](MIGRATIONS.md); release steps are in
  [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md).
