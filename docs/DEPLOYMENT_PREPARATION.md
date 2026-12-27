# Deployment Preparation (local preparation only)

This early preparation note is superseded by the detailed Step 10 guides. Use
[DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md), [VERCEL_SETUP.md](VERCEL_SETUP.md),
[NEON_SETUP.md](NEON_SETUP.md), [STORAGE_SETUP.md](STORAGE_SETUP.md),
[ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md) and
[DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md). **No live deployment,
external account creation/change, Neon migration, DNS change, paid service or
secret rotation was performed.**

- **Frontend:** `frontend/` Vite SPA builds to `dist/`; `frontend/vercel.json`
  configures SPA fallback plus the same-site `/api/:path*` rewrite to the
  backend deployment. Public env is `VITE_API_BASE_URL=/api/v1` (replace the
  placeholder backend destination in `vercel.json` manually).
- **Backend:** `backend/` FastAPI entrypoint `main.py` exports `app`
  (`app.main:app`); `backend/vercel.json` sets `maxDuration`, exclusions and a
  Vercel Schedule. Health `GET /api/health` and readiness
  `GET /api/health/ready` report minimal status; `/api/v1/health` remains the
  client connectivity endpoint. No startup migrations or workers run.
- **Database:** Neon PostgreSQL 15+ with a pooled runtime `DATABASE_URL` and
  direct `DIRECT_DATABASE_URL`; TLS/timeouts/NullPool are enforced; isolated
  migration/seed/preflight verification is documented in [Neon setup](NEON_SETUP.md).
- **Storage:** private S3-compatible bucket via `RECEIPT_STORAGE_BACKEND=s3`
  ([Storage setup](STORAGE_SETUP.md)); local filesystem remains the
  development/test default.
- **Integrations:** Google OAuth, Gmail SMTP, Upstash Redis and Gemini are
  documented for manual configuration and remain mocked in tests; deployed
  configuration validation requires the core security/rate-limit/mail/storage
  settings. `CRON_SECRET` protects `POST /api/v1/tasks/run` for Vercel Schedules.
- **Pre-deploy gate:** `backend/scripts/verify_step10.sh`; complete the manual
  provider steps and [deployment checklist](DEPLOYMENT_CHECKLIST.md) before any
  live release. No deployment, push or database mutation is performed by the
  local verification script.
