from types import SimpleNamespace

import pytest

from app import main
from app.services.rate_limit import (
    MemoryRateLimiter,
    RedisRateLimiter,
    build_rate_limiter,
    client_identity,
)


class _FakeRedis:
    def __init__(self):
        self.counts: dict[str, int] = {}

    async def eval(self, _script, _keys, key, window):
        self.counts[key] = self.counts.get(key, 0) + 1
        return [self.counts[key], int(window)]


class _UnavailableLimiter:
    async def check(self, *_args, **_kwargs):
        raise ConnectionError("shared limiter unavailable")


@pytest.mark.anyio
async def test_memory_rate_limiter_enforces_window():
    limiter = MemoryRateLimiter()
    assert (await limiter.check("client", 2, 60)).allowed is True
    second = await limiter.check("client", 2, 60)
    assert second.allowed is True
    assert second.remaining == 0
    denied = await limiter.check("client", 2, 60)
    assert denied.allowed is False
    assert denied.retry_after >= 1


@pytest.mark.anyio
async def test_redis_rate_limiter_is_shared_and_atomic_by_backend():
    redis = _FakeRedis()
    first_replica = RedisRateLimiter("redis://unused", client=redis)
    second_replica = RedisRateLimiter("redis://unused", client=redis)

    assert (await first_replica.check("same-client", 2, 60)).allowed is True
    assert (await second_replica.check("same-client", 2, 60)).allowed is True
    assert (await first_replica.check("same-client", 2, 60)).allowed is False


def test_production_requires_shared_rate_limit_backend():
    with pytest.raises(RuntimeError, match="RATE_LIMIT_REDIS_URL"):
        build_rate_limiter(env="production", redis_url=None)
    assert isinstance(build_rate_limiter(env="testing", redis_url=None), MemoryRateLimiter)


def test_forwarded_client_identity_requires_explicit_trusted_hops():
    request = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.8"),
        headers={"x-forwarded-for": "198.51.100.3, 10.0.0.7"},
    )
    assert client_identity(request, 0) == "10.0.0.8"
    assert client_identity(request, 1) == "10.0.0.7"
    assert client_identity(request, 2) == "198.51.100.3"
    request.headers["x-forwarded-for"] = "spoofed"
    assert client_identity(request, 1) == "10.0.0.8"


def test_authentication_bucket_is_stricter_and_separate(client, monkeypatch):
    monkeypatch.setattr(
        main,
        "settings",
        SimpleNamespace(
            rate_limit_window_seconds=60,
            rate_limit_requests=100,
            rate_limit_auth_requests=2,
            trusted_proxy_hops=0,
            env="testing",
        ),
    )
    main._rate_windows.clear()

    for _ in range(2):
        response = client.post("/login", data={"username": "missing", "password": "invalid"})
        assert response.status_code == 200
        assert response.headers["x-ratelimit-limit"] == "2"
    denied = client.post("/login", data={"username": "missing", "password": "invalid"})
    assert denied.status_code == 429
    assert denied.headers["retry-after"]

    # The general bucket is distinct, so health-adjacent product access remains.
    assert client.get("/").status_code == 200


def test_versioned_auth_and_webhook_use_strict_separate_buckets(client, monkeypatch):
    monkeypatch.setattr(
        main, "settings",
        SimpleNamespace(rate_limit_window_seconds=60, rate_limit_requests=100,
                        rate_limit_auth_requests=2, trusted_proxy_hops=0, env="testing"),
    )
    main._rate_windows.clear()
    for _ in range(2):
        assert client.post("/api/v1/login", data={"username": "missing", "password": "invalid"}).headers["x-ratelimit-limit"] == "2"
        assert client.post("/api/v1/work/mission-hooks/unknown").headers["x-ratelimit-limit"] == "2"
    assert client.post("/api/v1/login", data={"username": "missing", "password": "invalid"}).status_code == 429
    assert client.post("/api/v1/work/mission-hooks/unknown").status_code == 429
    assert client.get("/").status_code == 200


def test_production_fails_closed_when_shared_limiter_is_unavailable(client, monkeypatch):
    monkeypatch.setattr(
        main,
        "settings",
        SimpleNamespace(
            rate_limit_window_seconds=60,
            rate_limit_requests=100,
            rate_limit_auth_requests=10,
            trusted_proxy_hops=0,
            env="production",
        ),
    )
    monkeypatch.setattr(main, "_rate_limiter", _UnavailableLimiter())

    response = client.get("/")
    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json()["detail"] == "Request protection is temporarily unavailable."
