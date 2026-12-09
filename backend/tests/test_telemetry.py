"""
Telemetry (issue #10): every status is counted, including 5xx and crashes,
and telemetry failures are logged rather than swallowed.
"""

import asyncio
import logging

import pytest
from fastapi.testclient import TestClient

from api import metrics
from api.main import app


@pytest.fixture
def recorded(monkeypatch):
    calls = []
    monkeypatch.setattr(metrics, "record", lambda commands: calls.append([c[1] for c in commands]))
    return calls


def _boom():
    raise RuntimeError("deliberate test failure")


# Hidden route used only to provoke an unhandled exception.
if not any(getattr(r, "path", None) == "/__test_boom" for r in app.routes):
    app.add_api_route("/__test_boom", _boom, include_in_schema=False)


def test_counter_keys_include_status_class():
    keys = metrics.counter_keys("optimise-basket", 503, "2026-12-09")
    assert "m:status:5xx" in keys
    assert "m:status:5xx:daily:2026-12-09" in keys
    assert "m:endpoint:optimise-basket" in keys


def test_success_is_counted_as_2xx(recorded):
    TestClient(app).get("/foods")
    assert any("m:status:2xx" in keys for keys in recorded)


def test_client_error_is_counted_as_4xx(recorded):
    TestClient(app).get("/foods/ZZ99")
    assert any("m:status:4xx" in keys for keys in recorded)


def test_unhandled_exception_is_counted_as_5xx(recorded):
    r = TestClient(app, raise_server_exceptions=False).get("/__test_boom")
    assert r.status_code == 500
    assert any("m:status:5xx" in keys for keys in recorded)


def test_excluded_paths_are_not_counted(recorded):
    TestClient(app).get("/health")
    assert recorded == []


def test_telemetry_failure_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(metrics, "UPSTASH_URL", "http://127.0.0.1:9")  # nothing listens here
    monkeypatch.setattr(metrics, "UPSTASH_TOKEN", "test")
    with caplog.at_level(logging.WARNING, logger="agriesg.metrics"):
        assert asyncio.run(metrics._pipeline([["INCR", "m:test"]])) is None
    assert "telemetry write failed" in caplog.text
