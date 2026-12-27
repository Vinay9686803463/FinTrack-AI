# Environment variables

This is the reference for `backend/app/core/config.py` and the two Vite
build-time settings. Never commit a filled `.env` file, credentials, connection
strings, private keys, or provider tokens. The examples in
`backend/.env.example`, `backend/.env.production.example`,
`frontend/.env.example`, and `frontend/.env.production.example` contain only
safe local/default values or obvious placeholders.

Validate the backend environment without printing values:

```bash
cd backend
.venv/bin/python -m app.core.config_check                 # uses backend/.env
.venv/bin/python -m app.core.config_check --env-file .env.production
.venv/bin/python -m app.core.config_check --env-file .env.example
```

`config_check` prints only field names, status labels, and generic validation
reasons. It exits non-zero for invalid configuration, missing required
production values, weak/placeholder secrets, non-HTTPS origins, local database
hosts in deployed environments, or unsafe cookie/debug settings.

## Backend application and security

| Variable | Default | Production expectation |
| --- | --- | --- |
| `APP_NAME` | `FinTrack AI API` | Optional display name. |
| `APP_ENV` | `development` | `production` or `staging` enables deployment guards. `test` is for disposable tests only. |
| `DEBUG` | `false` | Must be `false` in staging/production. |
| `FRONTEND_URL` | `http://localhost:5174` | Required HTTPS public site origin; used for email links and OAuth redirect completion. |
| `BACKEND_URL` | `http://localhost:8001` | Required HTTPS public API origin. In the same-site Vercel architecture this equals `FRONTEND_URL` (the public site origin proxied to the API). |
| `CORS_ORIGINS` | unset (derived from `FRONTEND_URL`) | JSON list of exact HTTPS origins; must include `FRONTEND_URL`. No wildcards, paths, credentials, or trailing paths. |
| `TRUSTED_PROXIES` | `[]` | JSON list of trusted proxy IPs (e.g. platform egress proxies if known). Leave empty unless the platform requires it; spoofed forwarded headers are otherwise ignored. |
| `JWT_SECRET_KEY` | generated in memory in development | Required strong random value (at least 32 bytes of entropy; placeholder and low-variety values rejected). Use a secret manager/random generator; never reuse another secret. |
| `JWT_ALGORITHM` | `HS256` | Only `HS256` is accepted. |
| `JWT_ISSUER` | `fintrack-ai` | Optional token issuer constant. |
| `JWT_AUDIENCE` | `fintrack-web` | Optional token audience constant. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | At most 15 in staging/production. |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | At most 7 in staging/production. |
| `REMEMBER_ME_EXPIRE_DAYS` | `30` | At most 30 in staging/production. |
| `COOKIE_SECURE` | `false` | Must be `true` in staging/production. Keep refresh/flow cookies host-only; do not set a parent-domain cookie for split Vercel domains. |
| `COOKIE_SAMESITE` | `lax` | `lax`, `strict`, or `none`; `none` requires `COOKIE_SECURE=true`. Use `lax` with the same-site proxy. |

## Database (Neon PostgreSQL and local development)

| Variable | Default | Production expectation |
| --- | --- | --- |
| `DATABASE_URL` | blank (development resolves the private local socket cluster) | Required managed PostgreSQL URL using the Neon **pooled** host. TLS is enforced for non-local hosts; `sslmode=disable` is rejected in deployed environments. |
| `DIRECT_DATABASE_URL` | blank (development resolves the private local owner socket) | Required **direct** (non-pooler) Neon URL for Alembic migrations. A host containing `-pooler.` is rejected. |
| `TEST_DATABASE_URL` | blank | Local disposable provisioning database only (`fintrack_test` on loopback) for the test harness. Never point it at Neon or an application database. |
| `DB_NULL_POOL` | `true` | Keep `true` for serverless/Vercel; `false` opts into a process pool with pre-ping for long-lived hosts. |
| `DB_ECHO` | `false` | Must be `false` in staging/production; only statement type names, never SQL values, are logged if enabled in development. |
| `DB_CONNECT_TIMEOUT` | `5` | Connection timeout seconds (2–60). |

The local Unix-socket development cluster remains supported: with blank
`DATABASE_URL`/`DIRECT_DATABASE_URL` in `APP_ENV=development`, the guarded
`backend/.local-pg/` resolver is used. Explicit URLs are never overridden.

## Authentication and external providers

| Variable | Default | Production expectation |
| --- | --- | --- |
| `GOOGLE_CLIENT_ID` | blank | Optional Google OAuth web client ID; set with secret to enable Google sign-in. |
| `GOOGLE_CLIENT_SECRET` | blank | Optional Google OAuth client secret; placeholder values rejected in deployed environments. |
| `GOOGLE_REDIRECT_URI` | blank | When set, must exactly equal `BACKEND_URL` + `api/v1/auth/google/callback`. In the same-site Vercel setup that is `https://<site>/api/v1/auth/google/callback`. |
| `GEMINI_API_KEY` | blank | Optional server-side Gemini API key; placeholder values rejected in deployed environments. AI remains unavailable when unset. |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Gemini model name. |
| `GEMINI_TIMEOUT_SECONDS` | `20` | Provider timeout seconds (5–120). |
| `GEMINI_MAX_RETRIES` | `2` | Provider retries (0–5); errors are sanitized and quota is enforced per user/day. |
| `AI_DAILY_REQUEST_LIMIT` | `50` | Per-user daily AI request limit. |
| `AI_MAX_INPUT_CHARS` | `12000` | AI input bound (500–50000). |
| `UPSTASH_REDIS_REST_URL` | blank | Required HTTPS Upstash REST URL in staging/production (shared rate limiting). |
| `UPSTASH_REDIS_REST_TOKEN` | blank | Required Upstash REST token; placeholder values rejected in deployed environments. |
| `SMTP_HOST` | blank | Required transactional SMTP host in staging/production (e.g. `smtp.gmail.com`). |
| `SMTP_PORT` | `587` | STARTTLS SMTP port. |
| `SMTP_USERNAME` | blank | Required SMTP username in staging/production. |
| `SMTP_PASSWORD` | blank | Required SMTP password/app password; placeholder values rejected. |
| `SMTP_FROM_EMAIL` | blank | Required sender address; must be authorized by the SMTP account/domain. |
| `SMTP_FROM_NAME` | `FinTrack AI` | Sender display name. |
| `LOGIN_LIMIT` | `5` | Per-account login failures per 15 minutes. |
| `LOGIN_IP_LIMIT` | `30` | Per-IP login attempts per 15 minutes. |
| `REGISTER_IP_LIMIT` | `5` | Per-IP registrations per hour. |
| `VERIFY_IP_LIMIT` | `30` | Per-IP verification attempts per 15 minutes. |
| `RESET_IP_LIMIT` | `30` | Per-IP reset attempts per 15 minutes. |
| `GOOGLE_IP_LIMIT` | `30` | Per-IP Google flow attempts per 15 minutes. |
| `RECOVERY_LIMIT` | `3` | Per-address recovery links per hour. |
| `RECOVERY_IP_LIMIT` | `15` | Per-IP recovery requests per hour. |
| `REFRESH_LIMIT` | `30` | Per-session refresh attempts per minute. |

## Receipt storage and scheduled tasks

| Variable | Default | Production expectation |
| --- | --- | --- |
| `RECEIPT_STORAGE_BACKEND` | `local` | Local private filesystem for development/tests. Must be `s3` in staging/production. |
| `RECEIPT_STORAGE_DIR` | `backend/.receipts` | Local private directory (mode 0700; files 0600). Ignored by Git; not durable on serverless. |
| `RECEIPT_S3_BUCKET` | blank | Required private S3-compatible bucket when backend is `s3`. |
| `RECEIPT_S3_REGION` | `auto` | Bucket region; `auto` is typical for R2, e.g. `us-east-1` for AWS S3. |
| `RECEIPT_S3_ENDPOINT_URL` | blank | HTTPS S3-compatible endpoint (required in practice for R2/MinIO; HTTPS required when set in deployed environments). |
| `RECEIPT_S3_ACCESS_KEY_ID` | blank | Required object-storage access key ID; placeholder values rejected. |
| `RECEIPT_S3_SECRET_ACCESS_KEY` | blank | Required object-storage secret; placeholder values rejected. |
| `RECEIPT_S3_PREFIX` | `receipts/` | Private key prefix (path-safe characters only; normalized with a trailing slash). |
| `RECEIPT_S3_FORCE_PATH_STYLE` | `true` | Use path-style addressing (`true` is required by most R2/S3-compatible endpoints). |
| `RECEIPT_S3_CONNECT_TIMEOUT` | `5` | Object-store connection timeout seconds (1–60). |
| `RECEIPT_S3_READ_TIMEOUT` | `20` | Object-store read timeout seconds (2–120). |
| `CRON_SECRET` | blank | Required in staging/production, at least 32 random characters. Vercel Schedules sends it as `Authorization: Bearer <CRON_SECRET>` to `POST /api/v1/tasks/run`. |
| `REQUEST_MAX_BODY_BYTES` | `6291456` | Global request-body bound (6 MiB; range 1 KiB–12 MiB). Receipts remain capped at 5 MiB and CSV import preview at 600 KiB. |

## Frontend (public build-time values)

| Variable | Default in development | Production expectation |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://localhost:8001/api/v1` | `VITE_API_BASE_URL=/api/v1` in `frontend/.env.production.example`; with the same-site Vercel rewrite this keeps cookies/CSRF first-party. When unset in a production build, the code falls back to `/api/v1` and never embeds localhost. |

Only `VITE_*` values are exposed to the browser. Never place backend secrets
or database/provider credentials in frontend environment variables.

See [Step 10 report](STEP_10_REPORT.md), [Neon setup](NEON_SETUP.md),
[Vercel setup](VERCEL_SETUP.md), and [Storage setup](STORAGE_SETUP.md) for the
operational procedures.
