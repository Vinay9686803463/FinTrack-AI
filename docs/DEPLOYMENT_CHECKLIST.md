# Deployment checklist

Status key: `[x]` locally implemented/verified; `[ ]` requires manual provider
configuration or a live deployment/smoke test. Nothing below was deployed or
configured in external dashboards during Step 10 local preparation.

## Local release gate

- [x] Work on reviewed commit; no secrets, real `.env` files, private receipts,
      backups, or DB dumps staged (`git diff --check`, secret review).
- [x] Backend dependency compatibility: `.venv/bin/python -m pip check`.
- [x] Backend lint/format: `ruff check .`, `ruff format --check .`.
- [x] Backend config validation CLI safe output:
      `.venv/bin/python -m app.core.config_check --env-file .env.example`
      (and production missing/placeholder rejection tests).
- [x] Backend full pytest suite (disposable PostgreSQL, no dev DB).
- [x] Isolated migrations: `python -m tests.postgres` (fresh upgrade, check,
      downgrade, re-upgrade, 35 app tables/36 incl. Alembic, seed twice).
- [x] Single Alembic head `0011_receipt_hash_and_extraction`; `alembic history`
      reviewed.
- [x] Frontend lint, Vitest, production build (`npm run lint`, `npm test`,
      `npm run build`), no localhost API URL in production artifact, lazy route
      chunks preserved.
- [x] Production preview/SPA history fallback smoke locally (`vite preview`).
- [x] Dedicated Step 10 backend tests (config/safety/S3/tasks/headers/logs) and
      frontend deployment tests.
- [x] Full existing backend/frontend/browser regression run (see
      [STEP_10_REPORT.md](STEP_10_REPORT.md) for exact recorded results).
- [x] `backend/scripts/verify_step10.sh` passes and fails on skipped tests;
      path-with-spaces safe, existing venv used, no reset/secrets/commits/push.
- [x] Dependency audits recorded: backend `pip-audit` residual Pillow advisory
      reviewed/mitigated (TIFF excluded, ImageMath unused); frontend `npm audit`
      0 vulnerabilities.

## Manual external configuration (not performed)

### Domains and Vercel projects

- [ ] Decide public site origin (e.g. `https://app.example.com`) and configure
      DNS/TLS for the frontend Vercel project.
- [ ] Create backend Vercel project from `backend/`, framework FastAPI,
      entrypoint `main.py`; set `maxDuration`/schedules; confirm production URL.
- [ ] Create frontend Vercel project from `frontend/`, framework Vite, `npm ci`,
      `npm run build`, output `dist/`.
- [ ] Replace `frontend/vercel.json` rewrite destination
      `https://backend.example.com` with the actual backend production URL and
      commit the reviewed non-secret config.
- [ ] Set backend Production environment variables from
      [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md) with
      `APP_ENV=production`, `DEBUG=false`, `DB_ECHO=false`,
      `FRONTEND_URL=BACKEND_URL=https://app.example.com`,
      `CORS_ORIGINS=["https://app.example.com"]`, `COOKIE_SECURE=true`,
      `COOKIE_SAMESITE=lax`, Neon/S3/Upstash/SMTP/Google/Gemini/CRON settings.
- [ ] Set frontend Production `VITE_API_BASE_URL=/api/v1`; ensure no backend
      secret is in the frontend project.
- [ ] Confirm Vercel rewrite proxies `/api/*` to the backend and preserves
      method/path/query and `Origin`, `Cookie`, `Authorization`,
      `X-FinTrack-CSRF`, `X-FinTrack-Tab` (request and response), `Content-Length`, `Content-Disposition`,
      `Cache-Control`; confirm no redirect to the backend host exposes cookies.
- [ ] Confirm Vercel Schedule `fintrack-due-tasks` (`POST /api/v1/tasks/run`,
      daily UTC `15 0 * * *`) exists, has `CRON_SECRET`, and respects plan
      scheduling limits.

### Neon PostgreSQL

- [ ] Confirm dedicated project/branch/database/roles in Neon console (not a
      similarly named project); PostgreSQL 15+.
- [ ] Collect pooled runtime URL and direct migration URL with
      `sslmode=require` (or stronger) and any `channel_binding`; store securely.
- [ ] Run read-only preflight against the confirmed database name.
- [ ] Verify PITR/branch backup/restore procedure and record baseline.
- [ ] With explicit authorization, run `alembic upgrade head`, `current`,
      `check`, `app.db.seed`, preflight on the new empty target; expect head
      `0011_receipt_hash_and_extraction`, 30 defaults, zero users.
- [ ] Confirm runtime role has least-privilege table/sequence grants (no schema
      creation, no `alembic_version` writes).

### Private receipt storage

- [ ] Create dedicated S3-compatible private bucket; block all public access;
      enable encryption/versioning/lifecycle; confirm anonymous read/list is
      denied.
- [ ] Create least-privilege credentials (`PutObject`/`GetObject`/`DeleteObject`
      scoped to bucket/prefix) and set backend S3 environment variables with
      `RECEIPT_STORAGE_BACKEND=s3` and HTTPS endpoint.
- [ ] Smoke test upload/download/delete/cross-owner 404 and inspect logs/keys.

### Identity, mail, Redis, AI

- [ ] Google Cloud OAuth consent screen and Web application client configured;
      Authorized redirect URI exactly
      `https://app.example.com/api/v1/auth/google/callback`; client ID/secret
      in backend env (or leave disabled).
- [ ] Gmail/SMTP sender configured (2FA + app password or transactional
      provider), `SMTP_HOST/PORT/USERNAME/PASSWORD/FROM_EMAIL` set and tested
      with verification/reset emails.
- [ ] Upstash Redis database created; HTTPS REST URL/token set; rate limiting
      tested across server instances.
- [ ] Gemini API key (if AI enabled) set backend-only, billing/quota reviewed,
      consent/quota behavior tested with non-sensitive input.

## Post-deploy smoke (manual)

- [ ] `GET https://app.example.com/api/health` 200 minimal JSON, `Cache-Control:
      no-store`; `GET /api/health/ready` 200 with Neon reachable (and safe 503
      without connection details when unavailable).
- [ ] `/docs` and `/openapi.json` return 404 in production.
- [ ] Frontend root/deep-link refresh works for `/dashboard`, `/transactions/...`,
      `/admin`; `/assets/*` immutable cache and HTML `no-cache`; security/CSP
      headers present.
- [ ] Register → verification email → verify → login → refresh page restores
      session → logout; refresh cookie HttpOnly/Secure/Lax/host-only/path
      `/api/v1/auth`, no persistent expiry; no third-party cookie errors.
- [ ] With and without Remember me, check a fresh tab and a reopened closed tab
      require sign-in. Sign in separately in two tabs, reload both, then verify
      Sign Out ends access in both. Confirm tab keys are absent from logs.
- [ ] Forgot/reset/change password flows and session revocation smoke tested.
- [ ] Google sign-in/link callback works if enabled; failure callback shows
      sanitized error; no provider token in browser storage/logs.
- [ ] Finance smoke: account, income/expense, transfer, edit/void, budget/goal,
      import preview/confirm, CSV/PDF/XLSX export, analytics/dashboard; balances
      reconcile; unauthorized/cross-owner access denied.
- [ ] Receipt upload via frontend succeeds to S3; preview/download/delete work;
      object private; cross-owner 404.
- [ ] AI assistant/receipt extraction/categorization behavior with consent,
      quota, and provider failure sanitized (no live paid calls without
      authorization).
- [ ] Scheduler run returns 200 counts; immediate duplicate trigger creates no
      duplicate transactions/reminders; check owner timezone dates and error
      logs; monitor `tasks.run_failed`.
- [ ] Rate-limit 429/Retry-After behavior verified on an auth endpoint;
      unexpected errors return generic 500 + request ID.
- [ ] Logs contain structured JSON/request IDs and no secrets, emails, cookies,
      signed URLs, or financial data; monitoring/log drain and uptime probes
      configured.

## Rollback readiness (manual)

- [ ] Record previous known-good backend/frontend deployments and migration
      revision; know Vercel promote/rollback procedure.
- [ ] Confirm Neon backup/PITR/branch restore steps and isolated validation.
- [ ] Keep `CRON_SECRET`/provider credentials rotatable without code changes;
      know how to disable the schedule and stop writes.
- [ ] Review [ROLLBACK_GUIDE.md](ROLLBACK_GUIDE.md) before enabling production
      traffic.
