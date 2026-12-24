# Google OAuth Repair Report

## Scope

FinTrack AI Google OAuth repair (Step 7 final checkpoint). No Google/Gemini/Upstash/SMTP credentials changed. No PostgreSQL cluster/data changes. No `.env` committed.

## 1. Actual sign-in verification (evidence from local backend logs)

Manual browser flow completed by the user (sanitized log evidence, `/tmp/opencode/fintrack-backend.log`):

1. `POST /auth/login` → 200 (password sign-in).
2. `POST /auth/google/link` → 200 (password-confirmed link flow started).
3. `GET /auth/google/callback` → 303, followed by `POST /auth/refresh` → 200 and authenticated dashboard API calls → 200 (Google account linked and session established).
4. `POST /auth/logout` → 204.
5. `GET /auth/google` → 303 (Google sign-in start).
6. `GET /auth/google/callback` → 303, followed by `POST /auth/refresh` → 200 and authenticated dashboard API calls → 200 (direct Google sign-in succeeded).

A single transient `auth.google_denied reason=invalid_token` callback (303) was observed during verification; the user retried and completed sign-in successfully. No secrets/tokens/codes/cookies were logged.

## 2. Root cause (why sign-in "didn’t finish" before linking)

- The existing FinTrack account (verified, active, password set, no Google ID) had the same email as the Google account.
- `google_auth_service.complete()` correctly refuses auto-linking by email and raises `ValueError("Sign in to link accounts")`.
- The callback maps this to sanitized category `denied`, audits `LOGIN/DENIED`, clears the flow cookie, and redirects to frontend `?error=denied` (HTTP 303).
- This is the intended secure behavior (no account enumeration/auto-link). The fix was to sign in with password first, then use password-confirmed Google linking.

## 3. Database connectivity recovery

- PostgreSQL 18 `main` cluster was online on `127.0.0.1:5432`; the existing private FinTrack local cluster at `backend/.local-pg` (socket-only) contained the real development data (`fintrack_dev`, owner `fintrack_owner`, app role `fintrack_app`).
- `backend/.env` had empty `DATABASE_URL`/`DIRECT_DATABASE_URL`; values were restored to the existing local socket DSN for the existing roles/db (no credentials printed). `TEST_DATABASE_URL` left unset. `.env` permissions kept at `0600`.
- Read-only verification: `SELECT 1` OK for app and owner roles; `alembic_version = 0008_planning_integrity`; 34 public tables; existing user records intact. No migrations, no reset, no destructive operations.

## 4. Account linking procedure (safe)

1. Sign in with existing email/password.
2. Open account page and use “Link Google to a password account”.
3. Confirm current password (`POST /api/v1/auth/google/link`, authenticated + password-confirmed).
4. Complete Google consent; callback validates signed flow/state/nonce/PKCE/ID token and links only when email matches, account is verified/active, session is active, and no Google ID is already set.
5. Subsequent Google sign-in uses the linked `google_id`.

Read-only DB confirmation (no personal data): the single existing user is verified/active, has password, and `google_linked=true`; Alembic `0008_planning_integrity`.

## 5. Security checks

- OAuth callback validates state (compare_digest), signed flow JWT, nonce, PKCE verifier, ID token signature/issuer/audience/expiry/required claims, `email_verified`, and subject.
- No auto-link by email. Password confirmation required before linking.
- Flow cookie cleared on callback; HttpOnly/SameSite=lax/secure-by-config.
- Denials logged as sanitized categories only (`auth.google_denied` + request_id + fixed reason category); no tokens/codes/cookies/secrets logged.
- Stale, expired or tampered flow cookies now raise `InvalidFlow` and are classified as `invalid_flow` rather than being misreported as `invalid_token` (ID-token validation). `GoogleCallback.jsx` renders a distinct, sanitized message for `invalid_flow` so the user is guided to restart sign-in or use their password. A regression test (`test_google_expired_flow_cookie_is_invalid_flow`) verifies the reason code and flow-cookie deletion.
- No `.env`/secret files tracked. `backend/.env` and `backend/.env.save` are gitignored.

## 6. Automated verification

Executed locally (isolated/disposable test DB for pytest as configured by project tests):

- `cd backend && .venv/bin/python -m ruff check .` — PASS
- `cd backend && .venv/bin/python -m ruff format --check .` — PASS (142 files already formatted)
- `cd frontend && npm run lint` — PASS
- `cd backend && .venv/bin/python -m pytest tests/test_google.py -v --tb=short` — PASS (7 passed)
- `cd backend && .venv/bin/python -m pytest -q` — PASS (185 passed, 122.59s)
- `git diff --check` — PASS

## 7. Runtime health (local)

- Backend: `GET /api/health` 200 healthy; `GET /api/v1/health/database` 200 database connected.
- Google OAuth endpoints: `/api/v1/auth/config` returns `google_enabled=true`; `/api/v1/auth/google` returns 303 to Google with PKCE/state/nonce flow cookie.
- Frontend served locally (Vite) and completed manual linking/sign-in flow.

## 8. Remaining notes

- `TEST_DATABASE_URL` intentionally left unset; tests use disposable private PostgreSQL clusters.
- Credentials previously exposed in earlier troubleshooting should be rotated per security policy (no values recorded here).
- Repository auto-sync was paused for this repair and must only be resumed after successful verification/push/CI confirmation.
