# Security Audit (Step 9A)

## Audit date / scope
- Date: 2026-03-11 (local audit)
- Scope: Step 9A authentication/session security only.
- Baseline: `3a7346f2857f3df00adbaa0fcf9756feab9aa689` (main, clean, origin synced).

## Method
- Manual code review of auth endpoints/services/repositories/models/config/dependencies.
- Review of existing automated tests (`tests/test_auth.py`, `tests/test_google.py`).
- Targeted and full backend verification commands (see results).

## Findings

| ID | Severity | Area | Finding | Status |
|---|---|---|---|---|
| A-01 | Informational | Session invalidation | Access JWTs are stateless until expiry, but protected endpoints reject tokens whose session is revoked/inactive via DB session lookup. Short access TTL limits exposure. | Existing control; no change |
| A-02 | Low | Google linking | Google ID uniqueness conflict on link path is not pre-handled explicitly; DB constraint/callback exception path results in sanitized denied redirect (no data leak). | Accepted/hardening opportunity; no code change |
| A-03 | Informational | Password reset eligibility | Password reset requires verified+active account (by design); unverified users use verification flow. | Existing control; no change |

## Controls verified (no issues found)
- **Password hashing:** Argon2id (`argon2.PasswordHasher`, Type.ID, memory_cost=65536, time_cost=3, parallelism=2), dummy-hash verification for missing users, rehash on login when needed.
- **Password policy:** length/complexity/common-password checks; confirmation required; exact password bytes hashed.
- **JWT:** HS256 with configured secret; required claims `sub,sid,jti,type,iss,aud,iat,exp`; issuer/audience validated; strict aud; token type `access` enforced; `exp > iat`; UUID parsing for subject/session/jti.
- **Refresh tokens:** opaque random token (hashed SHA-256 in DB), HttpOnly cookie path-scoped to `/api/v1/auth`, SameSite/secure configurable (secure required for SameSite=None; production guards enforce secure).
- **Rotation/replay:** locked token read, rotated token marked revoked+rotated, new token issued in same session/absolute expiry; reused rotated token after rotation window revokes session and audits `LOGOUT/DENIED`; concurrent refresh returns 409/controlled result.
- **Session revocation:** logout revokes current session; logout-all revokes all; password reset/change revoke sessions and invalidate reset links; get_current_user requires active DB session.
- **Enumeration/rate limiting:** generic login/register/reset/resend responses; IP/email/session throttles; login failure reservation not refunded.
- **CSRF/CORS:** non-safe methods require exact Origin allowlist and `X-FinTrack-CSRF: 1`; CORS allowlist explicit.
- **Google OAuth:** config-gated; PKCE S256 + state + nonce; signed flow cookie (short TTL, HttpOnly, SameSite=Lax, callback path); ID token RS256 signature verified against Google JWKS; issuer/audience/azp/nonce/email_verified checks; link requires current verified same-email session; registration policy enforced.

## Regression evidence
- Existing automated tests cover: registration/verification/login, duplicate race, validation/redaction, no credential/status enumeration, access token validation/tamper cases, refresh rotation/replay/expiry, refresh race one-winner, session ownership/revoke/logout/logout-all, expired links/resend, forgot/reset/change password session invalidation, origin/CSRF/secure cookie, login/recovery/refresh limits, insecure config rejection, Google config/PKCE/state/claims/signature/link/failure redaction/expired flow/rollback.

## Residual risks / limitations
- No live Google/SMTP/Upstash/production deployment verification.
- No penetration test / DAST / dependency CVE audit beyond `pip check`.
- Step 9B–9G controls (endpoint IDOR sweep, headers/CSP review, upload hardening, DB perf, frontend perf, AI security) not audited in this checkpoint.


## Step 9B — API Security Hardening (evidence checkpoint)

### Endpoint classes reviewed
- Public: health, auth config/register/login/refresh/verify/resend/forgot/reset/google start/callback (protected by CSRF/rate limits/state as applicable).
- Authenticated owner-scoped: accounts/transactions/categories/tags/transfers/budgets/goals/schedules/bills/notifications/receipts/analytics/forecast/anomaly/savings/AI/imports/reports/exports/profile/settings.
- Admin-only: admin overview/announcements/registration, auth admin-check.
- External callback: Google OAuth callback.

### Evidence
- Owner-scoping/authz enforced via `Verified`/`require_admin` and user-id scoped service/repo queries.
- CSRF exact-origin+header guard for non-safe methods; CORS allowlist.
- Input validation via Pydantic schemas / typed params; uploads bounded (`MAX_RECEIPT_BYTES`) and validated.
- CSV/XLSX formula-injection-safe export escaping covered by tests.
- Existing regression tests passed (targeted 93 passed): security/admin/receipts/reports/AI/workflows/finance.

### 9B findings
| ID | Severity | Area | Finding | Status |
|---|---|---|---|---|
| B-01 | Informational | Request size | No explicit global request-body size middleware observed; endpoint/service-specific bounds exist (e.g., receipts). Confirm proxy/body limits in deployment. | Open (deployment/config) |
| B-02 | Informational | Dependency audit | `pip check` passed (compatibility). No full CVE advisory scan executed in this run. | Open |

### 9B result
- No new critical/high confirmed API vuln fixed. Full backend pytest on `fa28a2a`: **384 passed** (plus targeted 93 passed).

## Step 9F — AI security and privacy

See [AI_SECURITY_AND_PRIVACY.md](AI_SECURITY_AND_PRIVACY.md) for the data-flow review, findings, evidence and limitations. No critical or high issue was confirmed. Two low-severity issues were corrected: UTC-day token accounting now follows the quota reservation date, and consent UI caches immediately apply the server's successful status response. Existing server-side consent, owner scoping, receipt confirmation, prompt minimization, bounded quota reservation, sanitized logging and safe Markdown controls were retained. Targeted AI/receipt backend regressions: **54 passed**. Full-suite results are added after completion.

The Step 9E user-verified checkpoint is recorded as 91 frontend tests and 44 browser tests; GitHub Actions run **51982108558** passed in 11m22s. These are checkpoint results, not results from a new CI run in Step 9F.

Step 9F completed verification: targeted AI/receipt/categorization/finance **85 passed**; full backend **391 passed**; frontend lint + **91 tests** + build passed; dedicated browser **5 passed**; full browser **44 passed**. Disposable Alembic upgrade reached `0011_receipt_hash_and_extraction` and metadata check found no differences. See [Step 9F report](STEP_9_REPORT.md) and [AI security and privacy](AI_SECURITY_AND_PRIVACY.md).
