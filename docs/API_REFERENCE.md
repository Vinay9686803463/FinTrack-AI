# API reference

Base URL: `http://localhost:8001/api/v1` in development. The interactive
contract is at [/docs](http://localhost:8001/docs) and the machine-readable
schema at [/openapi.json](http://localhost:8001/openapi.json).

## Conventions

- Health routes are public: `GET /`, `GET /api/health`, `GET /api/v1/health`
  and `GET /api/v1/health/database`. The first three return
  `{"status":"healthy","service":"FinTrack AI API","version":"1.0.0"}`.
  The database probe returns 200 with `database: connected` or 503 with
  `database: disconnected`.
- Protected endpoints require `Authorization: Bearer <15-minute access token>`
  and an active session. Profile and session endpoints additionally require a
  verified, active user; `/auth/admin-check` requires `role=ADMIN`.
- Every POST/PATCH/DELETE requires `Origin: <exact allowed origin>` and
  `X-FinTrack-CSRF: 1`. All requests use `withCredentials` in the client.
- Success bodies use camelCase-free snake_case field names. Errors use
  `{"error":{"code":"...","message":"...","fields":[...]}}`; 422 `fields`
  contain only locations and types. 429 includes `Retry-After`. Unexpected
  failures return a generic 500.
- Request models forbid extra fields. For example, sending `role`,
  `is_verified` or `id` to `PATCH /users/me` returns 422.

## Authentication

| Method | Path | Request | Success |
| --- | --- | --- | --- |
| GET | `/auth/config` | — | `{"google_enabled":bool,"has_session":bool}` |
| POST | `/auth/register` | `full_name`, `email`, `password`, `confirm_password` | 202 generic message; verification email |
| POST | `/auth/verify-email` | `token` | 204; consumes token once |
| POST | `/auth/resend-verification` | `email` | 202 generic message |
| POST | `/auth/login` | Email address, passphrase and remember-me flag | Bearer access token, user profile and refresh cookie |
| POST | `/auth/refresh` | refresh cookie only | rotated cookie and new access token |
| POST | `/auth/logout` | refresh cookie or bearer | 204; family revoked and cookie cleared |
| POST | `/auth/logout-all` | bearer | 204; all sessions revoked |
| GET | `/auth/me` | bearer | user profile |
| GET | `/auth/sessions` | bearer | list of `session_id`, `session_started_at`, `last_activity_at`, `expires_at`, `current` |
| DELETE | `/auth/sessions/{session_id}` | bearer | 204 for an owned active session, otherwise 404 |
| POST | `/auth/forgot-password` | `email` | 202 generic message |
| POST | `/auth/reset-password` | `token`, `password`, `confirm_password` | 204; sessions revoked |
| POST | `/auth/change-password` | `current_password`, `password`, `confirm_password` | 204; sessions revoked |
| GET | `/auth/google` | — | 303 redirect to Google |
| POST | `/auth/google/link` | `current_password` | `{"url": "https://accounts.google.com/..."}` |
| GET | `/auth/google/callback` | `state`, `code`, flow cookie | 303 redirect; `?error=denied` on failure |
| GET | `/auth/admin-check` | admin bearer | `{"role":"ADMIN"}` |

Passwords must be 15–256 characters; confirmation must match exactly. A
remember-me session lasts 30 days, otherwise 7 days. Refresh cookies are
HttpOnly, path-scoped and Secure in production. Client code must keep access
tokens in memory and retry a private 401 once after a shared refresh.

## Profile

| Method | Path | Request | Success |
| --- | --- | --- | --- |
| GET | `/users/me` | bearer | user profile |
| PATCH | `/users/me` | `full_name` only | updated user profile |

User fields are `id`, `full_name`, `email`, `role`, `is_active`, `is_verified`,
`last_login_at` and `created_at`. Role and verification flags are never
accepted from a payload.

## Status codes

| Code | Meaning |
| --- | --- |
| 200 / 201 / 202 / 204 | Success; 202 for intentionally generic email responses. |
| 303 | Google authorization or application callback redirect. |
| 400 | Invalid, expired or already consumed token. |
| 401 | Missing, invalid or revoked identity; invalid refresh also clears the cookie. |
| 403 | CSRF/origin rejection, unverified account or non-admin role. |
| 404 | Session not owned or not active. |
| 409 | Concurrent refresh already in flight. |
| 422 | Request validation failure without submitted values. |
| 429 | Rate limit; see `Retry-After`. |
| 503 | Provider unavailable: unconfigured Google, Redis or failed limiter, or disconnected database probe. |
