"""
Response models (issue #5): Swagger gets complete schemas, responses do not change.

Each endpoint function is called directly (no response model involved) and its
JSON is compared with the JSON served through FastAPI (response model applied).
Any field a model drops, renames or retypes (e.g. an int becoming 3.0, which
the app's `as int` casts would reject) makes these differ.
"""

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from api import main
from api.main import BasketRequest, FoodSearchRequest

client = TestClient(main.app)

BASKET = ["D01", "P01", "P06", "C01", "P09", "milk", "xyzzy"]

CASES = [
    ("get", "/", None, lambda: main.root()),
    ("get", "/health", None, lambda: main.health()),
    ("get", "/foods", None, lambda: main.list_foods()),
    ("get", "/foods/D01", None, lambda: main.get_food("D01")),
    ("get", "/foods/P09", None, lambda: main.get_food("P09")),
    ("post", "/calculate-impact", {"basket": BASKET},
     lambda: main.calculate_impact(BasketRequest(basket=BASKET))),
    ("post", "/optimise-basket", {"basket": BASKET},
     lambda: main.optimise_basket(BasketRequest(basket=BASKET))),
    ("get", "/feed-cost-pressure", None, lambda: main.feed_cost_pressure_endpoint()),
    ("post", "/search-foods", {"query": "milk"},
     lambda: main.search_foods(FoodSearchRequest(query="milk"))),
    ("get", "/get-seasonal-foods", None, lambda: main.get_seasonal_foods(None)),
    ("get", "/supply-pressure", None, lambda: main.supply_pressure()),
]


@pytest.mark.parametrize("method, path, body, direct", CASES, ids=[c[1] for c in CASES])
def test_response_is_unchanged_by_its_model(method, path, body, direct):
    served = getattr(client, method)(path, json=body) if body else getattr(client, method)(path)
    assert served.status_code == 200
    assert served.json() == jsonable_encoder(direct())


def test_swap_feedback_response():
    r = client.post("/swap-feedback", json={"original_id": "P01", "substitute_id": "P02", "accepted": True})
    assert r.json() == {"status": "recorded", "outcome": "accepted"}


def test_every_public_endpoint_has_a_success_schema():
    paths = client.get("/openapi.json").json()["paths"]
    missing = []
    for path, ops in paths.items():
        for method, op in ops.items():
            schema = op["responses"]["200"]["content"]["application/json"]["schema"]
            if not schema.get("$ref"):
                missing.append(f"{method.upper()} {path}")
    assert missing == []
