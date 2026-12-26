# Deployment Preparation (local preparation only)

## Status
- **Prepared locally:** configuration/docs guidance only.
- **Not performed:** live deployment, external account creation/changes, Neon migration, DNS, paid services, secret rotation.

## Frontend (Vercel-compatible)
- App: `frontend/` (Vite + React SPA).
- Build: `npm run build` (output `dist/`).
- SPA routing: configure rewrite to `index.html` for client routes.
- Env (public): `VITE_API_BASE_URL=https://<backend-domain>/api/v1` (set in Vercel project env; do not commit).
- Security headers: configure in Vercel headers (CSP/HSTS/X-Content-Type-Options/Referrer-Policy/Permissions-Policy) per platform support.

## Backend (FastAPI)
- App: `backend/` entrypoint `app.main:app`.
- Requirements: `backend/requirements.txt` (includes `openpyxl` for XLSX exports).
- Health/readiness: `GET /api/v1/health` (and DB readiness as implemented).
- Env: use `.env.example` as template; never commit real secrets. Keep `.env` mode `0600`.
- CORS/cookies/CSRF: set `CORS_ORIGINS`, secure cookie settings, and trusted origins for production domain.
- Serverless note: use pooled DB connections appropriate for platform; verify Vercel Python/serverless limits before live deploy.

## Database (managed PostgreSQL/Neon - preparation only)
- Use managed PostgreSQL with SSL required.
- Runtime: pooled connection string.
- Migrations: direct/non-pooled connection string; run Alembic on disposable/staging first, then approved production window.
- Backups/restore/rollback: take verified backup before migration; test restore on disposable DB; rollback via app+DB restore plan (no destructive reset).

## Storage (receipts)
- Production must use durable private object storage (S3-compatible/GCS/etc.), not ephemeral serverless disk.
- Downloads remain authenticated and owner-scoped; no public receipt URLs.

## Integrations (configure only with explicit approval)
- Google OAuth: production redirect URI(s), consent config, secret in env only.
- Gemini: server-side key only, quotas/consent/fallback retained; mock in tests.
- SMTP: transactional mail creds in env; mocked in tests.
- Upstash Redis (optional): rate-limit/cache only if configured.

## Pre-deploy checklist
- Full backend/frontend/browser regression green.
- Migration verified on disposable DB copy.
- Secrets/env reviewed; no secrets tracked.
- Exact-SHA CI green.
- Manual approval for any DB migration/live deployment/external account change.
