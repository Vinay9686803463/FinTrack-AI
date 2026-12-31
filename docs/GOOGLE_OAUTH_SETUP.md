# Google OAuth setup

Google sign-in requires both client credentials. Without them,
`GET /api/v1/auth/config` reports `google_enabled: false` and `/auth/google`
returns 503. `google_enabled: true` confirms configuration presence only.

## 1. Create Google credentials

1. In Google Cloud Console, select or create a project and configure its OAuth
   consent screen. For a private development project, add your own Google
   account as a test user.
2. Create an **OAuth client ID** of type **Web application**.
3. Add the exact FinTrack callback as an authorized redirect URI. Development
   default:
   `http://localhost:8001/api/v1/auth/google/callback`
   Production: `https://<public-frontend-host>/api/v1/auth/google/callback`.
   Include `/api/v1` and omit the trailing slash. The shorter
   `/auth/google/callback` is the React result page.
4. Copy the client ID and client secret privately. Do not commit them.

## 2. Configure the backend

Copy the example file if needed and fill these values in `backend/.env`:

```dotenv
BACKEND_URL=http://localhost:8001
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://localhost:8001/api/v1/auth/google/callback
```

`GOOGLE_REDIRECT_URI` is optional but, when set, must exactly match the value
computed from `BACKEND_URL`. Set `COOKIE_SECURE=true` with HTTPS URLs in a
deployed environment. Restart the API after changing settings.

On Vercel, set `FRONTEND_URL` and `BACKEND_URL` to the same public HTTPS
frontend origin and include it in `CORS_ORIGINS`. The frontend proxies `/api/*`
to FastAPI. Keep the web client's matching ID and secret in the backend
project's environment for the target deployment. See [Vercel setup](VERCEL_SETUP.md).

## 3. Flow and verification

- The SPA calls `POST /auth/google` with CSRF protection. It reads the
  `X-FinTrack-Tab` response header before following the returned Google URL.
  The redirecting GET variant is for clients able to retain the header from
  the 303 response. Start browser sign-in from the FinTrack button.
- The API signs the state, nonce, PKCE verifier and tab selector in a
  five-minute HttpOnly `fintrack_google_<state digest>` cookie scoped to the
  callback path. Simultaneous attempts use independent cookies.
  Authlib builds the authorization URI with `openid email profile`, `prompt=select_account`
  and `code_challenge_method=S256`.
- The callback exchanges the code over HTTPS with the verifier, fetches Google's
  JWKS, validates the ID token as RS256 with `iss`, strict `aud`, `azp`, `exp`,
  `iat`, `nonce`, `sub`, `email` and `email_verified`, then starts a normal
  FinTrack session. Only the initiating tab has the key for that session.
  The SPA removes the pending key from `sessionStorage` on return and requires
  the successful callback path and matching cookie before requesting a JWT.
- A new Google subject with no existing account creates a verified user with a
  default settings row. An address already registered with a password is not
  silently joined: the client must sign in and explicitly link Google.
- `POST /auth/google/link` accepts only an authenticated, verified session and
  the correct current password. The callback then checks that the flow belongs
  to that user, the email still matches, the account is verified and the
  session is active before setting `google_id`.
- A denied callback clears the matching flow cookie and redirects with HTTP
  303 to `/auth/google/callback?error=denied&reason=<category>`. The API rolls
  back pending user and session changes before recording `LOGIN/DENIED` in a
  separate transaction. A failure to record that denial still returns the
  redirect. Successful sign-ins require their normal audit and session commit.

Automated coverage in `tests/test_google.py` mocks the token endpoint and JWKS
and signs a test ID token to validate the complete flow, state/nonce/signature
rejection, missing configuration and password-confirmed linking. These are
**mocked** checks, not live-provider verification.

## 4. Local verification checklist

1. Confirm `google_enabled: true` from `/api/v1/auth/config`.
2. Sign in with a Google test user from `/login` and land on `/dashboard`.
3. Reload the page; the same tab should regain access. Open `/dashboard` in a
   new tab and verify it asks for sign-in. A direct visit to the client callback
   in a fresh tab must not activate the session.
4. Sign out and confirm the Google account cannot access `/dashboard`.
5. For an existing password account, use “Link Google” in the account screen,
   confirm the password, and verify the linking callback.
6. Confirm two state values or an altered ID token are rejected.
7. Check that no provider access token appears in browser storage or logs.

## 5. Diagnosing a denied callback

Correlate the callback response's `X-Request-ID` with `request_id` in the
backend logs. Keep callback URLs, query strings, cookies, tab keys, provider
payloads and database error messages out of logs and support tickets.

| Event and stage | What to check |
| --- | --- |
| `auth.google_denied`, `token_exchange` | Check `http_status` and the optional allowlisted `provider_error`. For `invalid_client`, verify the credentials belong to the same Google Web application. For `redirect_uri_mismatch`, compare the public callback above with the Google Cloud authorized redirect URI. For `invalid_grant`, start a fresh sign-in; codes expire and can only be redeemed once. |
| `auth.google_denied`, `signing_keys` | The token endpoint returned an ID token. Check outbound HTTPS to `www.googleapis.com/oauth2/v3/certs` and Google's service availability. Verification must succeed before a session is issued. |
| `auth.google_denied`, `reason=provider_timeout` | Check connectivity to the named stage. A timeout can occur without an HTTP status. Start a fresh login instead of replaying the callback. |
| `auth.google_db_error`, `authentication` | The database operation for sign-in or account linking failed. Check the runtime database and schema. |
| `auth.google_db_error`, `denial_audit` or `rollback` | The original denial is in `auth.google_denied` with the same request ID. Investigate the database failure separately; the denied audit row may be missing. |

Database events include `exception_type` and a five-character `sqlstate` when
available. For `42P01`, confirm the runtime database and search path can see
`audit_logs`. For `42703`, compare its columns and deployed Alembic revision
with the application. For `42501`, check schema usage and the runtime role's
`INSERT` and `SELECT` privileges for `INSERT ... RETURNING`. Inspect metadata
before making any changes. See [Neon setup](NEON_SETUP.md).
