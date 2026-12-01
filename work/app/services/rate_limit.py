from __future__ import annotations

import hashlib
import ipaddress
from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int


class MemoryRateLimiter:
    """Deterministic single-process limiter for development and tests."""

    def __init__(self):
        self.windows: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    async def check(self, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        now = monotonic()
        with self._lock:
            bucket = self.windows[key]
            cutoff = now - window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1, int(window_seconds - (now - bucket[0])))
                return RateLimitDecision(False, limit, 0, retry)
            bucket.append(now)
            return RateLimitDecision(True, limit, max(0, limit - len(bucket)), 0)


class RedisRateLimiter:
    """Atomic shared fixed-window limiter for horizontally scaled deployments."""

    _SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('TTL', KEYS[1])
return {current, ttl}
"""

    def __init__(self, url: str, *, client: Any | None = None, prefix: str = "falcon:rate"):
        if client is None:
            try:
                from redis.asyncio import Redis
            except ImportError as exc:  # pragma: no cover - deployment packaging guard
                raise RuntimeError("redis is required for distributed rate limiting") from exc
            client = Redis.from_url(
                url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
        self.client = client
        self.prefix = prefix

    async def check(self, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        digest = hashlib.sha256(key.encode()).hexdigest()
        current, ttl = await self.client.eval(self._SCRIPT, 1, f"{self.prefix}:{digest}", window_seconds)
        count = int(current)
        retry = max(1, int(ttl)) if count > limit else 0
        return RateLimitDecision(
            allowed=count <= limit,
            limit=limit,
            remaining=max(0, limit - count),
            retry_after=retry,
        )


def client_identity(request, trusted_proxy_hops: int = 0) -> str:
    peer = request.client.host if request.client else "unknown"
    if trusted_proxy_hops <= 0:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    values = [value.strip() for value in forwarded.split(",") if value.strip()]
    if len(values) < trusted_proxy_hops:
        return peer
    candidate = values[-trusted_proxy_hops]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return peer


def build_rate_limiter(*, env: str, redis_url: str | None):
    if redis_url:
        return RedisRateLimiter(redis_url)
    if env == "production":
        raise RuntimeError("RATE_LIMIT_REDIS_URL is required in production.")
    return MemoryRateLimiter()
