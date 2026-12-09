"""
Error responses (issue #6): documented in OpenAPI and matching what is returned.
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)

# Status codes each endpoint can return besides 200, as documented.
EXPECTED = {
    ("get", "/"): set(),
    ("get", "/health"): set(),
    ("get", "/ready"): {"503"},
    ("get", "/foods"): set(),
    ("get", "/foods/{food_id}"): {"404", "422"},
    ("post", "/calculate-impact"): {"400", "404", "422"},
    ("post", "/optimise-basket"): {"400", "404", "422"},
    ("get", "/feed-cost-pressure"): set(),
    ("post", "/search-foods"): {"422"},
    ("get", "/get-seasonal-foods"): {"422"},
    ("get", "/supply-pressure"): set(),
    ("post", "/swap-feedback"): {"422"},
}


def test_openapi_documents_each_endpoints_errors():
    paths = client.get("/openapi.json").json()["paths"]
    documented = {
        (method, path): set(op["responses"]) - {"200"}
        for path, ops in paths.items() for method, op in ops.items()
    }
    assert documented == EXPECTED


def test_error_schemas_are_named():
    paths = client.get("/openapi.json").json()["paths"]
    basket_404 = paths["/optimise-basket"]["post"]["responses"]["404"]["content"]["application/json"]["schema"]
    assert basket_404["$ref"].endswith("/BasketNotFoundResponse")
    food_404 = paths["/foods/{food_id}"]["get"]["responses"]["404"]["content"]["application/json"]["schema"]
    assert food_404["$ref"].endswith("/ErrorResponse")


def test_unknown_food_is_404():
    r = client.get("/foods/ZZ99")
    assert r.status_code == 404
    assert r.json() == {"detail": "Food 'ZZ99' not found"}


@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
def test_empty_basket_is_400(path):
    r = client.post(path, json={"basket": []})
    assert r.status_code == 400
    assert r.json() == {"detail": "Basket cannot be empty"}


@pytest.mark.parametrize("path, body", [
    ("/optimise-basket", {"basket": "D01"}),
    ("/calculate-impact", {}),
    ("/search-foods", {}),
    ("/swap-feedback", {"original_id": "P01"}),
])
def test_invalid_body_is_422(path, body):
    r = client.post(path, json=body)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], list)
