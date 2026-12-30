# Vercel setup

Step 10 prepares two independent Vercel projects with a **same-site proxy
architecture**. **No Vercel project was created, deployed, or changed during
local preparation.** Replace all example domains and placeholders before a real
deployment.

## Why the same-site proxy

The frontend and FastAPI API are separate Vercel projects by default. If the
browser called a backend on `backend.vercel.app` while the page runs on
`frontend.vercel.app`, the refresh cookie and Google flow cookie would be
third-party cookies. Browsers increasingly block those cookies, and CSRF
`Origin` checks would have to allow cross-site credentials.

Instead, the frontend Vercel project serves the React SPA and rewrites
`/api/:path*` to the actual backend deployment URL. The browser therefore sees
one public origin, for example `https://app.example.com`:

```text
Browser (https://app.example.com)
  ├── /assets/*, SPA routes ──> Vercel frontend static build
  └── /api/* (rewrite/proxy) ──> Vercel backend FastAPI project
                                  └── Neon PostgreSQL / private S3 / providers
```

Consequences:

- `VITE_API_BASE_URL=/api/v1` (same-origin path); no cross-site cookies.
- `FRONTEND_URL=https://app.example.com`, `BACKEND_URL=https://app.example.com`,
  and `CORS_ORIGINS=["https://app.example.com"]` in the backend environment.
  `BACKEND_URL` is the **public API origin as seen by browsers/Google**, not the
  internal `*.vercel.app` deployment hostname.
- `GOOGLE_REDIRECT_URI=https://app.example.com/api/v1/auth/google/callback` and
  Google Cloud Authorized redirect URI must match it.
- Refresh and Google flow cookies remain `HttpOnly`, host-only, `Secure`, and
  `SameSite=Lax`; the exact-Origin + `X-FinTrack-CSRF: 1` CSRF checks still
  apply. No `SameSite=None` or parent-domain wildcard cookie is needed.
- Keep proxy headers intact (Vercel rewrites preserve method, path/query,
  `Cookie`, `Origin`, `Authorization`, `X-FinTrack-CSRF`, `Content-Type`, and
  `Content-Length`). Forward `X-FinTrack-Tab` on requests and responses without
  logging its value. Verify in a production smoke test before launch.

## 1. Backend project (FastAPI)

Repository root for this Vercel project: `backend/`.

- Framework preset: FastAPI (`backend/vercel.json` sets `"framework": "fastapi"`).
- ASGI entrypoint: `backend/main.py` exports the FastAPI instance named `app`
  (`from app.main import app`). No startup migration/reset/worker runs at import
  or lifespan startup; the database engine is lazy.
- Install from `backend/requirements.txt` (includes `boto3==1.45.8` for S3
  receipts); Python 3.12 runtime is expected.
- `backend/vercel.json` sets `functions.main.py.maxDuration = 60` and excludes
  tests, scripts, local clusters, local receipts/mail, Alembic files, `.env`,
  development requirements, and caches from the deployment bundle.
- `backend/.vercelignore` mirrors those exclusions while allowing the example
  templates to remain visible in the repository.
- Set all required variables from [Environment variables](ENVIRONMENT_VARIABLES.md)
  in **Project Settings → Environment Variables** for Production (and Preview
  separately if used). Include `APP_ENV=production`, `FRONTEND_URL`,
  `BACKEND_URL`, `CORS_ORIGINS`, Neon pooled/direct URLs, `JWT_SECRET_KEY`,
  `COOKIE_SECURE=true`, Upstash, SMTP, Google (if enabled), Gemini (if enabled),
  S3 receipt storage, `CRON_SECRET`, and `REQUEST_MAX_BODY_BYTES`.
- Do not commit a filled `.env.production`; use `backend/.env.production.example`
  as the checklist. Validate locally/CI with
  `.venv/bin/python -m app.core.config_check`.

### Scheduled task trigger

`backend/vercel.json` defines a Vercel Schedule named `fintrack-due-tasks`:

```json
{
  "schedule": "15 0 * * *",
  "path": "/api/v1/tasks/run",
  "requestMethod": "POST"
}
```

The endpoint requires `Authorization: Bearer <CRON_SECRET>` (constant-time
comparison, rate limited, 503 when unconfigured) and reuses the existing
transactional scheduler. Each owner runs under a row lock with
`SKIP LOCKED`; due occurrence identities and notification dedupe keys make
duplicate deliveries and retries safe. It does not add a new financial mutation
type or advance budget periods/goal deposits. Dates are computed in each
owner's configured timezone; the daily UTC invocation processes due work for
all verified active owners and failed/backlogged work is safe to retry.

Confirm in the Vercel project that `CRON_SECRET` is configured and that the
selected plan supports the desired schedule frequency. If your plan supports
hourly/more frequent execution and you need lower timezone delay, adjust the
cron expression in `backend/vercel.json` and redeploy. For external cron
instead, send a POST with the same Bearer secret; do not expose the secret to
the frontend. Vercel Schedules does not retry failed runs, so monitor the
endpoint response/logs and trigger a safe retry on 503/failure.

## 2. Frontend project (React/Vite)

Repository root for this Vercel project: `frontend/`.

- Framework preset: Vite (`frontend/vercel.json` sets `"framework": "vite"`).
- Install `npm ci`, build `npm run build`, output `dist/`.
- Environment: set `VITE_API_BASE_URL=/api/v1` for Production (public
  build-time value). When unset, production code also falls back to `/api/v1`;
  a production bundle must never contain `localhost:8001`.
- **Required manual edit:** `frontend/vercel.json` currently contains the
  reserved documentation placeholder
  `"destination": "https://backend.example.com/api/:path*"`. Replace
  `https://backend.example.com` with your actual **backend project's
  production URL** (for example `https://fintrack-api-<scope>.vercel.app`)
  before building/deploying the frontend. `vercel.json` cannot interpolate a
  runtime environment variable into a rewrite destination. Alternatively
  configure the equivalent `/api/:path*` rewrite in the Vercel project
  dashboard and keep the checked-in file updated for review.
- The rewrite rule appears before the SPA fallback:
  - `/api/:path*` → actual backend deployment URL `/api/:path*`
  - other app routes → `/index.html` (deep-link refresh support for `/dashboard`,
    `/transactions/...`, `/admin`, etc.)
- Headers in `frontend/vercel.json` set:
  - `Cache-Control: public, max-age=31536000, immutable` for hashed `/assets/*`;
  - `Cache-Control: no-cache` for HTML/SPA routes and non-asset paths;
  - strict CSP (`default-src 'self'`, API `connect-src 'self'`, `frame-src
    'self' blob:` for PDF previews), `X-Content-Type-Options`,
    `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, and HSTS.
- All React pages remain lazy-loaded by route in `frontend/src/routes/AppRoutes.jsx`;
  the existing UI, dark/light modes, responsive layouts, and routes are
  preserved.

### Local build and preview validation

```bash
cd frontend
npm run lint
VITE_HISTORY_BENCH=1 npm test -- --maxWorkers=2 --testTimeout=20000
npm run build
npm run preview
```

Local `vite preview` verifies the production bundle and SPA history fallback;
it does **not** execute Vercel's rewrite proxy. Validate the actual `/api/:path*`
proxy and deep-link refresh on the deployed Vercel project as described in the
[deployment checklist](DEPLOYMENT_CHECKLIST.md).

## 3. Post-deployment smoke checks (manual)

After both projects are deployed and the frontend rewrite points at the backend:

1. Visit the public frontend root; confirm HTTPS, security headers, and that
   `/assets/*` has immutable caching while HTML has `no-cache`.
2. Refresh a deep link such as `/dashboard` and `/transactions`; the SPA loads
   (authentication may redirect to `/login`).
3. Call `https://<public-site>/api/health` and `/api/health/ready`: liveness is
   200; readiness is 200 only when Neon is reachable. Confirm `Cache-Control:
   no-store`. `GET /api/health/ready` should be 503 if the database is
   unavailable and must not reveal connection details.
4. Register/login over the public site and refresh the page. Confirm the
   refresh cookie is host-only on the public site (HttpOnly, Secure, Lax,
   path `/api/v1/auth`) and the same tab restores without third-party-cookie
   errors. A new tab must require sign-in, including with Remember me checked.
5. Complete Google sign-in if configured; confirm the callback stays on the
   public-site origin and returns to `/auth/google/callback`.
6. Upload/download/delete a receipt via S3; run the receipt smoke checks in
   [Storage setup](STORAGE_SETUP.md).
7. Trigger a controlled scheduler run with the secret from an operator shell
   (or wait for the schedule), confirm 200 and a second call creates no
   duplicate ledger rows/reminders; check `/api/v1/health/ready` and logs.
8. Confirm `/docs` and `/openapi.json` are 404 in production and logs contain
   request IDs but no tokens, cookies, emails, signed URLs, or financial data.

No live Vercel deployment or domain setup was performed in this workspace.
See [Deployment checklist](DEPLOYMENT_CHECKLIST.md) and
[Rollback guide](ROLLBACK_GUIDE.md).
