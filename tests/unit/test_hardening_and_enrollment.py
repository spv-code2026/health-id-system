from __future__ import annotations

import asyncio
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.contours.identity.pipeline import _summarize_reference_quality
from app.security.hardening import (
    GlobalApiRateLimitMiddleware,
    MLConcurrencyGuard,
    SlidingWindowRateLimiter,
    api_rate_limiter,
)


def test_rate_limiter_sets_retry_after_header():
    lim = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, detail="limit hit")
    lim.check("ip1")
    lim.check("ip1")
    try:
        lim.check("ip1")
        assert False, "Expected HTTPException 429"
    except HTTPException as exc:
        assert exc.status_code == 429
        assert exc.headers and int(exc.headers["Retry-After"]) >= 1


def test_global_api_rate_limit_middleware_exempts_health_and_limits_api():
    api_rate_limiter.reset()
    orig_max = api_rate_limiter.max_requests
    api_rate_limiter.max_requests = 2
    try:
        app = FastAPI()
        app.add_middleware(GlobalApiRateLimitMiddleware)

        @app.get("/api/v1/ready")
        async def ready():
            return {"ok": True}

        @app.get("/api/v1/ping")
        async def ping():
            return {"pong": True}

        client = TestClient(app)
        for _ in range(5):
            assert client.get("/api/v1/ready").status_code == 200
        assert client.get("/api/v1/ping").status_code == 200
        assert client.get("/api/v1/ping").status_code == 200
        r429 = client.get("/api/v1/ping")
        assert r429.status_code == 429
        assert "Retry-After" in r429.headers
    finally:
        api_rate_limiter.max_requests = orig_max
        api_rate_limiter.reset()


def test_ml_concurrency_guard_returns_503_when_saturated():
    async def run():
        guard = MLConcurrencyGuard(max_concurrency=1, queue_timeout_s=0.05)
        async with guard.acquire():
            assert guard.active == 1
            try:
                async with guard.acquire():
                    assert False, "Expected HTTPException 503"
            except HTTPException as exc:
                assert exc.status_code == 503
                assert exc.headers and exc.headers.get("Retry-After") == "5"
        assert guard.active == 0

    asyncio.run(run())


def test_summarize_reference_quality():
    assert _summarize_reference_quality([]) == {"status": "not_evaluable", "issues": []}
    ok = _summarize_reference_quality([
        {"name": "blur", "status": "pass"},
        {"name": "interpupillary_distance", "status": "pass"},
    ])
    assert ok == {"status": "pass", "issues": []}

    warn = _summarize_reference_quality([
        {"name": "blur", "status": "warning"},
        {"name": "interpupillary_distance", "status": "fail"},
    ])
    assert warn["status"] == "fail"
    assert warn["issues"] == ["high_blur", "ipd_too_small"]
