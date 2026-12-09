"""
Structured request logging (issue #11).
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.request_logging import JsonFormatter

client = TestClient(app)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="agriesg.request")
    return lambda: [json.loads(JsonFormatter().format(r))
                    for r in caplog.records if r.name == "agriesg.request"]


def test_one_structured_line_per_request(lines):
    r = client.get("/foods/D01")
    [line] = lines()
    assert line["event"] == "request"
    assert line["method"] == "GET"
    assert line["endpoint"] == "/foods/{food_id}"
    assert line["path"] == "/foods/D01"
    assert line["status"] == 200
    assert isinstance(line["latency_ms"], float) and line["latency_ms"] >= 0
    assert line["request_id"] == r.headers["X-Request-ID"]


def test_error_status_is_logged(lines):
    client.get("/foods/ZZ99")
    assert lines()[-1]["status"] == 404


def test_valid_incoming_request_id_is_kept(lines):
    r = client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert r.headers["X-Request-ID"] == "trace-123"
    assert lines()[-1]["request_id"] == "trace-123"


def test_malformed_request_id_is_replaced(lines):
    r = client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert r.headers["X-Request-ID"] != "bad id\nwith newline"
    assert len(r.headers["X-Request-ID"]) == 32


def test_bodies_are_not_logged(lines):
    client.post("/search-foods", json={"query": "secret-looking-text"})
    assert "secret-looking-text" not in json.dumps(lines())
