# Upstash Redis setup

Rate limiting has two backends. With Upstash REST credentials, a shared Redis
counter is used. Without them, development and test use a process-local memory
window. Staging/production **refuses to start** without Upstash credentials, so
a multi-instance deployment cannot silently degrade to per-process limits.

## Configuration

Create an Upstash Redis database in the desired region and copy its REST URL
and token. Fill both values in `backend/.env`:

```dotenv
UPSTASH_REDIS_REST_URL=https://<your-upstash-endpoint>
UPSTASH_REDIS_REST_TOKEN=
```

Both settings are required together, and the URL must use HTTPS. The client is
created with `rest_retries=0` and telemetry disabled. No credential is sent to
the browser or logged. Restart the API after changing the settings.

## Keys and algorithm

- Keys look like `fintrack-ai:<environment>:v1:<action>:<hmac-sha256>`.
  The HMAC uses `JWT_SECRET_KEY` and the subject (email, IP or session ID), so
  plaintext identities are not stored in Redis.
- A Lua script increments the counter and sets expiry only on the first hit.
  `Retry-After` is the remaining TTL, at least one second.
- Successful login refunds its reserved failure slot with a guarded Lua
  decrement; the same operation works in the memory fallback.
- Redis errors become HTTP 503 `Authentication temporarily unavailable.`
  without exposing provider text. Rate-limit tests assert the exact key shape,
  TTL, refund script and 429 header using a mocked Upstash client.

## Limits

`LOGIN_LIMIT` 5 per account / 15 min, `LOGIN_IP_LIMIT` 30 per IP / 15 min,
`REGISTER_IP_LIMIT` 5 per IP / hour, `RECOVERY_LIMIT` 3 per address / hour,
`RECOVERY_IP_LIMIT` 15 per IP / hour and `REFRESH_LIMIT` 30 per session / min.
Verification, reset, Google and change-password endpoints use additional fixed
windows documented in [security](SECURITY.md).

## Verification status

Local tests use the memory fallback and a mocked REST client; no live Upstash
database was contacted from this workspace. After configuring credentials,
verify that login throttling works across two API instances and that `Retry-After`
is returned on 429 responses.
