"""
CORS (issue #8): no wildcard; only origins listed in CORS_ALLOWED_ORIGINS.
"""

from fastapi.testclient import TestClient

from api.main import CORS_ALLOWED_ORIGINS, app, parse_origins

client = TestClient(app)


def test_default_allowlist_is_empty():
    # CI sets no CORS_ALLOWED_ORIGINS, matching production.
    assert CORS_ALLOWED_ORIGINS == []


def test_other_origins_get_no_cors_headers():
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert r.status_code == 200  # non-browser callers are unaffected
    assert "access-control-allow-origin" not in r.headers


def test_preflight_from_other_origin_is_not_allowed():
    r = client.options("/optimise-basket", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
    })
    assert "access-control-allow-origin" not in r.headers


def test_parse_origins():
    assert parse_origins("") == []
    assert parse_origins(" https://a.example , http://localhost:5000/ ,") == [
        "https://a.example", "http://localhost:5000",
    ]
