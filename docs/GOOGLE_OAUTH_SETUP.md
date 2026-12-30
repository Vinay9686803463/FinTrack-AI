# Google OAuth setup

Google sign-in is implemented but **disabled** until credentials are supplied.
`GET /api/v1/auth/config` then reports `google_enabled: false`, the button is
disabled and labeled “Google sign-in unavailable”, and `/auth/google` returns
503. No live Google sign-in was performed in this workspace.

## 1. Create Google credentials

1. In Google Cloud Console, select or create a project and configure its OAuth
   consent screen. For a private development project, add your own Google
   account as a test user.
2. Create an **OAuth client ID** of type **Web application**.
3. Add the exact FinTrack callback as an authorized redirect URI. Development
   default:
   `http://localhost:8001/api/v1/auth/google/callback`
   Production: the HTTPS value of `BACKEND_URL` plus
   `/api/v1/auth/google/callback`.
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
- Failures clear the flow cookie, write a denied audit entry and redirect to
  `/auth/google/callback?error=denied`. Provider tokens are never persisted.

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

Nothing here creates paid resources or modifies Google projects; credential
creation and test-user approval must be performed by the project owner.
