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
