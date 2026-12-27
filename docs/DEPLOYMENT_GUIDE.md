# Deployment guide

FinTrack AI is prepared for a two-project Vercel deployment (Vite frontend +
FastAPI backend) using Neon PostgreSQL, private S3-compatible receipt storage,
Upstash Redis, Gmail/transactional SMTP, and optional Google OAuth/Gemini.
**Nothing in this guide was executed against production by the Step 10 local
work.** Follow the linked guides for exact dashboard fields and complete the
[deployment checklist](DEPLOYMENT_CHECKLIST.md) during the authorized release
window.

## 0. Safety and prerequisites

- Work on a reviewed commit; run `backend/scripts/verify_step10.sh` locally and
  confirm it exits 0. Do not deploy from an unverified worktree.
- Never commit or paste secrets; use a password/secret manager and platform
  environment variables.
- Do not run destructive database commands, reset data, force-push, or enable
  a production schedule before the schema and API are ready.
- Choose the public site origin, for example `https://app.example.com`, and
  decide whether Google sign-in and Gemini are enabled for the release.

## 1. Provision external services (manual)

Complete these in provider dashboards and record only non-secret identifiers:

1. **Neon PostgreSQL** — create/confirm the project/branch/database/roles and
   obtain pooled runtime + direct migration URLs. Run read-only preflight and
   then the owner-authorized initial migration/seed when ready. See
   [NEON_SETUP.md](NEON_SETUP.md).
2. **Private receipt bucket** — create a private S3-compatible bucket, block
   public access, enable encryption/versioning, and issue least-privilege
   credentials. See [STORAGE_SETUP.md](STORAGE_SETUP.md).
3. **Google OAuth (if enabled)** — create a Web application OAuth client with
   the exact public-site callback
   `https://app.example.com/api/v1/auth/google/callback`; add only authorized
   test users/consent-screen details as appropriate. See
   [GOOGLE_OAUTH_SETUP.md](GOOGLE_OAUTH_SETUP.md).
4. **Gmail SMTP** — enable 2-Step Verification and create a Google App Password
   for a dedicated sender account (or use another transactional SMTP provider).
   Configure `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`,
   `SMTP_USERNAME=<full Gmail address>`,
   `SMTP_PASSWORD=<16-character app password>`, `SMTP_FROM_EMAIL=<same
   address, authorized sender>`. The API uses STARTTLS and multipart mail. See
   [EMAIL_SETUP.md](EMAIL_SETUP.md).
5. **Upstash Redis** — create a regional Redis database and copy the HTTPS REST
   URL and token; both are mandatory in deployed environments for shared rate
   limiting. See [REDIS_SETUP.md](REDIS_SETUP.md).
6. **Gemini (if enabled)** — create a Gemini API key in Google AI Studio for a
   project with billing/quota configured as desired. Keep it backend-only;
   consent and daily quotas are enforced by FinTrack. Leave blank to keep AI
   unavailable.
7. **Generate secrets** — create independent high-entropy values for
   `JWT_SECRET_KEY` and `CRON_SECRET` (at least 32 random characters for the
   cron secret; use a cryptographically secure generator). Do not reuse values
   between services.

## 2. Apply database migrations (separate authorized step)

From an operator environment with the Neon URLs exported privately:

```bash
cd backend
.venv/bin/python -m app.db.preflight --expected-database "$FINTRACK_DB_NAME"
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
.venv/bin/python -m alembic check
.venv/bin/python -m app.db.seed
```

Current expected head is `0011_receipt_hash_and_extraction` (35 application
tables plus `alembic_version`, 30 default categories). The API never runs
migrations or resets on startup. Back up/verify restorability before schema
changes; use a forward fix or verified restore target for failures instead of
destructive downgrades (see [ROLLBACK_GUIDE.md](ROLLBACK_GUIDE.md)).

## 3. Deploy the backend project (Vercel)

1. Import the repository as a Vercel project with root `backend/`.
2. Confirm framework FastAPI and entrypoint `main.py` → `app.main:app`; allow
   Vercel to install `requirements.txt`. `backend/vercel.json` sets
   `maxDuration` and file exclusions.
3. Add the backend environment variables from
   [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md) for Production. In the
   same-site proxy setup set:
   - `APP_ENV=production`, `DEBUG=false`, `DB_ECHO=false`;
   - `FRONTEND_URL=https://app.example.com` and
     `BACKEND_URL=https://app.example.com`;
   - `CORS_ORIGINS=["https://app.example.com"]`;
   - `COOKIE_SECURE=true`, `COOKIE_SAMESITE=lax`;
   - pooled `DATABASE_URL`, direct `DIRECT_DATABASE_URL`, `DB_NULL_POOL=true`;
   - Upstash, SMTP, S3, `CRON_SECRET`, and optional Google/Gemini values;
   - `REQUEST_MAX_BODY_BYTES=6291456` (or a reviewed bound).
4. Validate the values (never print them):
   `.venv/bin/python -m app.core.config_check --no-env-file` against the same
   environment shape; expect `Configuration valid`.
5. Deploy the backend, record its production URL (the rewrite destination),
   and verify directly:
   - `GET https://<backend-deploy>/api/health` → 200 minimal JSON;
   - `GET https://<backend-deploy>/api/health/ready` → 200 only when database is
     reachable; 503 otherwise without connection details;
   - `/docs` and `/openapi.json` → 404;
   - check Vercel log output for `app.started` and redacted JSON request logs.
6. Confirm the Vercel Schedule (`fintrack-due-tasks`, daily UTC `15 0 * * *`,
   POST `/api/v1/tasks/run`) is visible and has access to `CRON_SECRET`; test a
   duplicate/retry manually only against a safe environment and verify no
   duplicate ledger rows or reminders. See [VERCEL_SETUP.md](VERCEL_SETUP.md).

## 4. Configure and deploy the frontend project

1. Before deploying, edit `frontend/vercel.json`: replace the reserved
   `https://backend.example.com` rewrite destination with the actual backend
   production URL, preserving `/api/:path*`. Commit the reviewed config change
   (no secrets in it).
2. Import the repository as a second Vercel project with root `frontend/`;
   framework Vite, install `npm ci`, build `npm run build`, output `dist/`.
3. Set public build-time environment `VITE_API_BASE_URL=/api/v1` for
   Production. Do not put backend secrets in frontend env.
4. Attach the intended domain (`https://app.example.com`) and obtain TLS.
   Verify `/api/*` is rewritten to the backend production deployment, not
   served as SPA HTML. Vercel rewrite destinations cannot interpolate runtime
   env values, so the destination edit/update must match the deployed backend.
5. Deploy and confirm `/assets/*` immutable cache, HTML `no-cache`, security
   headers/CSP, and deep-link refresh for protected routes.

## 5. Post-deployment smoke tests (manual)

Complete every item in [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md):
registration verification email, login/refresh/logout and cookie attributes,
password recovery, Google login/link if enabled, AI consent/quota with a
non-sensitive prompt if enabled, receipts upload/download/delete with S3,
finance CRUD/transfer/import/export smoke, scheduler idempotency, rate-limit
429 behavior, health/readiness, and log redaction review. Then monitor logs and
errors during the observation window; if a release fails, follow
[ROLLBACK_GUIDE.md](ROLLBACK_GUIDE.md).

## 6. Local verification before any deploy

```bash
cd "/path/to/FinTrack-AI"
backend/scripts/verify_step10.sh
```

The script uses the existing `backend/.venv`, runs lint/format/pip/config/
Alembic/pytest/disposable PostgreSQL/frontend lint+Vitest+build/browser checks,
fails on skipped tests, never reads/prints secrets, and never commits, pushes,
deploys, or resets databases. See [STEP_10_REPORT.md](STEP_10_REPORT.md) for the
recorded local results and remaining manual steps.
