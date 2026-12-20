# Email setup

Verification, welcome, reset and password-change notices use Jinja2 templates
in `backend/app/templates/emails/`. Messages are multipart (`text/plain` and
`text/html`) and generated after the database transaction commits. Delivery
failures are logged only as `mail.delivery_failed` with the template name; no
recipient, token, credential or provider response is logged.

## Link lifetimes

| Message | URL | Lifetime |
| --- | --- | --- |
| Verification | `/verify-email#token=…` | 24 hours |
| Welcome after verification | `/login` | no token |
| Password reset | `/reset-password#token=…` | 30 minutes |
| Password changed | `/forgot-password` | no token |

The token is in a URL fragment so ordinary HTTP logs and referrers do not see
it. The client strips the fragment before React starts, then sends the token in
an explicit POST. Tokens are single use, stored only as SHA-256 digests, and
invalidated when a newer link is issued.

## Local development capture

No external email is sent from this workspace. With `APP_ENV=development` and
blank `SMTP_HOST`, `Mailer` writes mode-0600 `.eml` files to the ignored
`backend/.mail/` directory:

```bash
cd backend
.venv/bin/python -m app.db.local
# register or request a reset in the browser, then inspect the newest message
ls -lt .mail | head
```

The development server must be running from `backend/` so this relative path
resolves. Test suites use an in-memory outbox or a disposable capture folder;
browser E2E sets its own temporary mailbox. Never serve `.mail/` statically or
commit its contents.

## SMTP configuration

Set these in `backend/.env` and restart the API:

```dotenv
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM_EMAIL=
SMTP_FROM_NAME="FinTrack AI"
```

- Both username and password must be set together when a host is configured.
- Delivery uses `smtplib.SMTP` with `starttls` and a default verified TLS
  context, then `send_message`. Authentication is used only when a username is
  present.
- In staging/production, SMTP is mandatory for startup validation. Use a
  dedicated transactional-email account and a sender address authorized for
  your domain.
- `SMTP_PASSWORD` is a `SecretStr`; use a provider app password or API token
  issued for this application, not a personal account password.

## Verification status

`tests/test_security.py` mocks SMTP TLS, login and multipart generation for all
four templates. `tests/test_auth.py` checks verification, resend, reset and
change-password flows through the in-memory outbox. Browser tests read the
temporary mailbox to complete verification and reset. **No real SMTP message
was sent**; live delivery remains to be verified by the account owner after
credentials are configured.
