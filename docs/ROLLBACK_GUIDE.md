# Rollback and recovery guide

Use this runbook when a deployment, configuration change, migration, storage
change, or scheduler run causes errors or unexpected financial behavior.
**Do not force-push, rewrite history, reset/truncate the database, or run a
destructive downgrade against live data.** Preserve evidence and choose the
smallest controlled rollback.

## 1. Triage and freeze changes

1. Stop new writes or schedule dispatch if financial integrity is in doubt:
   disable the Vercel Schedule / external cron job and, if necessary, put the
   API in maintenance or restrict traffic at the platform level. Record the
   affected release SHAs, timestamps, request IDs, and environment names.
2. Capture sanitized diagnostics: `/api/health` and `/api/health/ready` status,
   structured Vercel logs filtered by time/request ID (never paste tokens,
   cookies, env values, or receipt contents), and database connectivity.
3. Identify the last known-good backend and frontend deployments and whether
   the failure is code/config, provider outage, database schema, or storage.
4. If a schema migration is involved, determine whether its transaction
   committed and whether it is backward-compatible with the previous app
   revision. Do not guess; query `alembic_version` using the direct operator
   connection and compare with release notes.

## 2. Application/config rollback

### Vercel deployments

- In the Vercel dashboard for the affected project, promote/rollback to the
  previous verified deployment (or redeploy the last known-good commit).
- Roll back the backend and frontend as a coordinated pair if a shared contract
  changed; preserving the same-site rewrite destination/domain is essential.
- Revert bad non-secret environment variables in Project Settings and redeploy;
  do not print or commit secret values. Rotate any credential that may have
  leaked or been misconfigured, then update it in the platform secret store.
- Confirm `/api/health/ready` is 200 and the `/api/*` rewrite still reaches the
  intended backend before re-enabling traffic.

### Frontend rewrite/config errors

- If a bad `frontend/vercel.json` edit sends `/api/*` to the wrong host, fix
  the rewrite destination to the verified backend deployment and redeploy
  immediately. Never forward production cookies/authorization to an unowned or
  debug domain.
- If only the frontend is broken, the API can remain up while you promote the
  previous frontend deployment; browsers will reconnect through the fixed
  rewrite.

### Scheduler/task rollout

- Disable the schedule or external cron while diagnosing. The endpoint is
  idempotent by design, but do not repeatedly trigger it against a suspected
  ledger bug.
- If a bad scheduler release created unexpected rows, stop writes, preserve the
  transaction/audit records and request IDs, and reconcile in a copy before
  deciding whether a new forward corrective transaction is appropriate. Do not
  delete or edit ledger rows ad hoc.

## 3. Database recovery

Neon provides branch/point-in-time recovery; verify the exact capabilities of
the project before an incident. Always restore/validate in an isolated target
first.

1. Identify the last verified backup/branch/PITR timestamp before the bad
   migration or data event. Confirm it predates the incident and covers the
   intended database/branch.
2. Restore a **new branch or separate database** from that point (or restore a
   logical `pg_dump` with `pg_restore --exit-on-error --single-transaction
   --no-owner --no-privileges` into a fresh target). Never restore over the live
   database.
3. On the isolated target, verify:
   - PostgreSQL version/connectivity, `alembic_version`/head and
     `alembic check`;
   - application table count/grants;
   - owner isolation, account/transaction/transfer/budget/goal/receipt row
     counts and key financial totals against the last known-good report;
   - test queries using a restricted runtime role, not the owner role.
4. If the target is healthy and authorized for cutover, point the runtime
   environment at it (or promote/restore according to Neon's supported
   procedure), restart/redeploy the matching API revision, and run the
   post-deploy smoke checks. Keep the old target read-only/preserved until
   validation is complete.
5. For schema-only failures where the data is intact and the previous code is
   compatible, prefer a reviewed forward migration. A downgrade is appropriate
   only for disposable/local test databases with explicit authorization; live
   data should be restored from a verified backup instead of destructive
   downgrade.

See [NEON_SETUP.md](NEON_SETUP.md) and [MIGRATIONS.md](MIGRATIONS.md) for
preflight, backup, and migration commands.

## 4. Receipt storage recovery

- Private receipt objects in the production bucket are the source of truth for
  file bytes; PostgreSQL holds owner/transaction metadata and keys. Keep bucket
  versioning or a backup policy enabled according to the data-retention policy.
- If the app/storage credential fails, restore the previous credential or issue
  a new least-privilege key and update the backend secret. Confirm upload,
  authorized download, cross-owner 404, and delete in a non-destructive smoke
  check.
- Do not make the bucket public as a troubleshooting shortcut. If metadata and
  objects diverge, stop receipt writes and reconcile in an isolated process
  using immutable audit logs and versioned objects; do not delete metadata
  blindly.

## 5. Provider failures and credential rotation

- **Upstash/rate limiting:** auth endpoints return safe 503 on Redis failure.
  Restore service/credentials or roll back config; do not disable rate limiting
  in production.
- **SMTP/Gmail:** mail delivery failures are logged as `mail.delivery_failed`
  without secrets. Fix the app password/sender configuration or rotate the
  credential; verification/reset flows should be re-tested manually.
- **Google OAuth:** verify client ID/secret, exact redirect URI, and public
  same-site origin; roll back the configuration if callback errors begin after
  a domain/env change. Keep PKCE/state/nonce validation intact.
- **Gemini:** AI errors are sanitized and don't affect non-AI finance routes.
  Remove/rotate the key or disable the feature in config; preserve consent and
  quota controls.
- Rotate any exposed `JWT_SECRET_KEY` (invalidates active sessions), Upstash
  token, SMTP app password, Google client secret, Gemini key, S3 keys, database
  passwords, and `CRON_SECRET`. Update the secret store/environment and redeploy
  both affected services as needed; never write rotated values into Git.

## 6. Post-recovery verification

- Run `backend/scripts/verify_step10.sh` on the rollback commit if code changed
  (locally/CI; not against production).
- Complete production smoke checks in
  [DEPLOYMENT_CHECKLIST.md](DEPLOYMENT_CHECKLIST.md), including health/ready,
  auth cookie/CSRF behavior, finance reconciliation, receipt S3 privacy, and
  scheduler duplicate safety.
- Record incident timeline, impacted users/data, root cause, actions taken, and
  follow-up tests in the private operations log without including secrets or
  private financial data.
