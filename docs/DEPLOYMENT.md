# FinTrack runtime and release requirements

This is an operations reference. The [Step 7 verification](STEP_7_REPORT.md)
uses local services and disposable test infrastructure.

## Build and startup

- Run the [test sequence](TESTING.md) on the release revision. Build the Vite
  client with its public API base ending in `/api/v1`. Serve `frontend/dist`
  with browser-history fallback, including all protected workflow paths.
  Keep private configuration in the API environment.
- Install `backend/requirements.txt` on Python 3.12, IANA timezone data and
  `/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` or
  `/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf`. ReportLab 5.1.3
  embeds the font locally. Verify rupee extraction and multi-page output on
  the target image.
- Follow the [migration runbook](MIGRATIONS.md) against the intended PostgreSQL
  database. Use a direct owner connection for DDL, and only application roles
  for the API and worker. Check the single head, `alembic check`, grants,
  preserved records and 30 defaults. API startup does not perform migrations.
  Planning requires `0008_planning_integrity` and CRUD grants on the three
  budget child tables. Verify `/budgets` and `/goals` SPA fallbacks and their
  `/api/v1` routes, including the two summary reads, after a coordinated restart.
- Serve `main:app` from `backend/` behind TLS. Configure exact credentialed
  origins, secure cookies, trusted proxies, signing key, restricted database
  access and shared rate limiting per [security](SECURITY.md). Use separate
  local and live mail settings. Step 10 adds the [deployment guide](DEPLOYMENT_GUIDE.md),
  Vercel/Neon/S3 configuration, provider setup guidance and local verification;
  live provider verification and deployment remain manual/unperformed.
- Preserve `Origin`, `Authorization`, `X-FinTrack-CSRF`, `X-FinTrack-Tab`, `Content-Length`,
  `Content-Disposition` and `Cache-Control` through the proxy. Permit PUT.
  Set route-specific upload limits (CSV envelope 600 KiB, receipt files up
  to 5 MiB plus multipart overhead). Bypass shared caches for private data.
  Do not log request bodies, tokens, download contents or full query strings.

## One-shot worker

Run `python -m app.scheduler --limit 50` from `backend/` with the same runtime
database as the API, or configure Vercel Schedules (or an external cron) to
send an authenticated `POST /api/v1/tasks/run` with
`Authorization: Bearer <CRON_SECRET>` as configured in `backend/vercel.json`.
`--local` is exclusively for the private development socket. The route is
protected by a constant-time secret check and rate limiting and reuses the same
idempotent per-owner scheduler locks/dedupe, so duplicate deliveries are safe.
Running it posts due automatic entries. It also sweeps expired previews and
writes in-app reminders. Manual plans wait for confirmation.
Budget alerts use the same worker and per-owner preferences. Retry safety
comes from the notification owner/key index. The worker neither advances
budget periods nor deposits into goals. Goal achievements are generated in
the transaction that marks the goal complete.

Each owner is a separate transaction. The worker skips locked owners and
processes 1–100 due occurrences per owner per invocation. Monitor the printed
processed/failed/reminder counts and exit status. Investigate repeated
failures and backlogs; a retry reuses each schedule/date identity. Keep
workers stopped during DDL or recovery and verify the head and both health
routes before resuming. See [scheduled money](FINANCIAL_MANAGEMENT.md#scheduled-money).

## Capacity and recovery

CSV and PDF responses are built in memory with bounded rows; budget for
concurrent requests and test the proxy's response/time limits. Narrow the
date range for larger histories. Monitor latency, errors and database pool
pressure without recording financial data. For recovery, restore the verified
backup to an isolated database, compare balances and record counts, and
coordinate the matching API, frontend and worker revision before cutover.
