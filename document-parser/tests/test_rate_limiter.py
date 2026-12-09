"""Tests for the in-memory rate limiter middleware."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from infra.rate_limiter import RateLimiterMiddleware, _ClientBucket


class TestClientBucket:
    def test_count_recent_filters_old_entries(self):
        bucket = _ClientBucket(timestamps=[1.0, 2.0, 3.0, 10.0])
        count = bucket.count_recent(window=5.0, now=12.0)
        assert count == 1  # only 10.0 is within [7.0, 12.0]

    def test_count_recent_keeps_all_when_within_window(self):
        bucket = _ClientBucket(timestamps=[10.0, 11.0, 12.0])
        count = bucket.count_recent(window=60.0, now=15.0)
        assert count == 3

    def test_add(self):
        bucket = _ClientBucket()
        bucket.add(1.0)
        bucket.add(2.0)
        assert len(bucket.timestamps) == 2


@pytest.fixture
def limited_app():
    """FastAPI app with a very low rate limit for testing."""
    app = FastAPI()
    app.add_middleware(
        RateLimiterMiddleware,
        requests_per_window=3,
        window_seconds=60,
        exclude_paths=("/health",),
    )

    @app.get("/test")
    def test_endpoint():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


@pytest.fixture
def client(limited_app):
    return TestClient(limited_app)


class TestRateLimiterMiddleware:
    def test_allows_requests_under_limit(self, client):
        for _ in range(3):
            resp = client.get("/test")
            assert resp.status_code == 200

    def test_blocks_requests_over_limit(self, client):
        for _ in range(3):
            client.get("/test")

        resp = client.get("/test")
        assert resp.status_code == 429
        assert resp.json()["detail"] == "Too many requests"
        assert "Retry-After" in resp.headers

    def test_health_excluded_from_limit(self, client):
        # Exhaust the limit
        for _ in range(3):
            client.get("/test")

        # Health should still work
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_window_resets(self, client):
        """After the window expires, requests should be allowed again."""
        for _ in range(3):
            client.get("/test")

        assert client.get("/test").status_code == 429

        # Simulate time passing beyond the window
        with patch("time.monotonic", return_value=1e12):
            resp = client.get("/test")
            assert resp.status_code == 200


def _limiter(app: FastAPI) -> RateLimiterMiddleware:
    """Return the middleware instance the app built on its first request."""
    layer = app.middleware_stack
    while not isinstance(layer, RateLimiterMiddleware):
        layer = layer.app
    return layer


def _get_from(app: FastAPI, ip: str, *, at: float) -> int:
    """Send GET /test from client ``ip`` with the clock set to ``at``."""
    with patch("time.monotonic", return_value=at):
        return TestClient(app, client=(ip, 50000)).get("/test").status_code


class TestIdleBucketEviction:
    def test_one_off_clients_are_dropped_once_the_window_has_passed(self, limited_app):
        for i in range(50):
            _get_from(limited_app, f"10.0.0.{i}", at=1000.0)
        assert len(_limiter(limited_app)._buckets) == 50

        _get_from(limited_app, "10.0.1.1", at=1061.0)

        assert set(_limiter(limited_app)._buckets) == {"10.0.1.1"}

    def test_memory_stays_bounded_with_ever_new_clients(self, limited_app):
        # One request from a new IP every 5 s for an hour: 720 clients.
        held = []
        for i in range(720):
            _get_from(limited_app, f"10.0.{i // 256}.{i % 256}", at=1000.0 + 5 * i)
            held.append(len(_limiter(limited_app)._buckets))

        # Only the clients seen in the last two windows (2 x 60 s / 5 s) can be held.
        assert max(held) <= 24

    def test_client_active_in_the_window_is_kept(self, limited_app):
        _get_from(limited_app, "10.0.0.1", at=1000.0)
        _get_from(limited_app, "10.0.0.2", at=1000.0)
        _get_from(limited_app, "10.0.0.2", at=1030.0)

        _get_from(limited_app, "10.0.0.3", at=1061.0)

        assert set(_limiter(limited_app)._buckets) == {"10.0.0.2", "10.0.0.3"}

    def test_eviction_does_not_reset_a_limited_client(self, limited_app):
        for t in (1000.0, 1030.0, 1050.0):
            assert _get_from(limited_app, "10.0.0.9", at=t) == 200
        assert _get_from(limited_app, "10.0.0.9", at=1055.0) == 429

        # A sweep runs here; 10.0.0.9 still has two requests in the window.
        assert _get_from(limited_app, "10.0.0.1", at=1061.0) == 200
        assert _get_from(limited_app, "10.0.0.9", at=1062.0) == 200
        assert _get_from(limited_app, "10.0.0.9", at=1063.0) == 429
