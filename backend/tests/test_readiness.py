"""
Readiness (issue #12): /ready checks the datasets and reports freshness;
/health stays a pure liveness check.
"""

from fastapi.testclient import TestClient

from api import main

client = TestClient(main.app)


def test_ready_when_datasets_load():
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True
    assert {"food_catalogue", "retailer_prices", "supply_balance_sheets", "feed_prices"} <= set(body["checks"])
    assert all(c["ok"] for c in body["checks"].values())


def test_ready_reports_freshness():
    fresh = client.get("/ready").json()["freshness"]
    feed = fresh["feed_prices"]
    assert set(feed) == {"as_of", "days_old", "stale"}
    assert isinstance(feed["days_old"], int)
    assert fresh["supply_balance_sheets_vintage"]


def test_missing_required_dataset_is_503(monkeypatch):
    main.get_data()
    monkeypatch.setattr(main, "_supply_pressure", {})
    r = client.get("/ready")
    assert r.status_code == 503
    body = r.json()
    assert body["ready"] is False
    assert body["checks"]["supply_balance_sheets"]["ok"] is False


def test_missing_feed_prices_is_reported_but_still_ready(monkeypatch):
    main.get_data()
    monkeypatch.setattr(main, "_feed_series", None)
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["checks"]["feed_prices"]["ok"] is False


def test_health_stays_liveness_only():
    assert client.get("/health").json() == {"status": "ok"}
