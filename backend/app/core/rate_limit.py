"""Atomic fixed windows. Identities never leave the application in plaintext."""

import hmac
from ipaddress import ip_address
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request
from upstash_redis import Redis

from app.core.config import Settings

_INCREMENT = """
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {n, redis.call('TTL', KEYS[1])}
"""
_REFUND = """
if tonumber(redis.call('GET', KEYS[1]) or '0') > 0 then
    return redis.call('DECR', KEYS[1])
end
return 0
"""


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    trusted = request.app.state.settings.trusted_proxies
    try:
        current = ip_address(peer)
        for part in reversed(request.headers.get("x-forwarded-for", "").split(",")):
            if current not in trusted:
                break
            current = ip_address(part.strip())
        return str(current)
    except ValueError:
        return peer


class RateLimiter:
    def __init__(self, settings: Settings):
        self.key = settings.signing_key.encode()
        self.prefix = f"fintrack-ai:{settings.app_env}:v1:"
        self.redis = None
        if settings.upstash_redis_rest_url and settings.upstash_redis_rest_token:
            self.redis = Redis(
                url=str(settings.upstash_redis_rest_url).rstrip("/"),
                token=settings.upstash_redis_rest_token.get_secret_value(),
                rest_retries=0,
                allow_telemetry=False,
            )
        elif settings.app_env not in ("development", "test") and not settings.preview_safe_mode:
            raise ValueError("A shared limiter is required")
        self._lock = Lock()
        self._windows: dict[str, tuple[int, float]] = {}
        self._cleanup = 0.0

    def _eval(self, script: str, key: str, seconds: int):
        try:
            return self.redis.eval(script, keys=[key], args=[str(seconds)])
        except Exception:
            raise HTTPException(503, "Authentication temporarily unavailable.") from None

    def take(self, action: str, subject: str, limit: int, seconds: int) -> str:
        key = self.prefix + action + ":" + hmac.digest(self.key, subject.encode(), "sha256").hex()
        if self.redis:
            count, ttl = self._eval(_INCREMENT, key, seconds)
        else:
            with self._lock:
                now = monotonic()
                if now >= self._cleanup:
                    self._windows = {k: v for k, v in self._windows.items() if v[1] > now}
                    self._cleanup = now + 60
                count, end = self._windows.get(key, (0, 0))
                if end <= now:
                    count, end = 0, now + seconds
                count += 1
                self._windows[key] = count, end
                ttl = ceil(end - now)
        if count > limit:
            raise HTTPException(
                429,
                "Too many attempts. Try again later.",
                headers={"Retry-After": str(max(1, ttl))},
            )
        return key

    def refund(self, key: str) -> None:
        """Successful logins release their reserved failure slot."""
        if self.redis:
            self._eval(_REFUND, key, 0)
        else:
            with self._lock:
                if key in self._windows:
                    count, end = self._windows[key]
                    self._windows[key] = max(0, count - 1), end
