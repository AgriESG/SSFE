"""
Smoke tests: the app imports and its liveness endpoint answers.

Deliberately minimal. The full suite (matching, prices, endpoints, limits,
data loading, scoring snapshots) is tracked in issue #16.
"""

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health_is_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_openapi_schema_builds():
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert "/health" in response.json()["paths"]
