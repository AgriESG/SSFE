"""
Input limits (issue #7): oversized requests get 422 with a clear message;
requests at the limit still work.
"""

import json

import pytest
from fastapi.testclient import TestClient

from api.main import (
    MAX_BASKET_ITEMS, MAX_BODY_BYTES, MAX_ITEM_LENGTH, MAX_PREFERENCES_BYTES,
    MAX_QUERY_LENGTH, app, get_data,
)

client = TestClient(app)


def _messages(response):
    return " ".join(str(e.get("msg", "")) for e in response.json()["detail"])


@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
def test_too_many_basket_items(path):
    r = client.post(path, json={"basket": ["D01"] * (MAX_BASKET_ITEMS + 1)})
    assert r.status_code == 422
    assert str(MAX_BASKET_ITEMS) in _messages(r)


def test_whole_catalogue_is_within_the_limit():
    foods, _, _ = get_data()
    assert len(foods) <= MAX_BASKET_ITEMS
    assert client.post("/calculate-impact", json={"basket": list(foods["food_id"])}).status_code == 200


@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
def test_basket_entry_too_long(path):
    r = client.post(path, json={"basket": ["x" * (MAX_ITEM_LENGTH + 1)]})
    assert r.status_code == 422
    assert str(MAX_ITEM_LENGTH) in _messages(r)


def test_preferences_too_large():
    prefs = {"dislikes": ["y" * 50] * 100}
    assert len(json.dumps(prefs)) > MAX_PREFERENCES_BYTES
    r = client.post("/optimise-basket", json={"basket": ["D01"], "user_preferences": prefs})
    assert r.status_code == 422
    assert "user_preferences" in _messages(r)


def test_typical_app_preferences_are_accepted():
    prefs = {"diet_type": "omnivore", "budget_preference": "medium",
             "sustainability_priority": "medium", "nutrition_goal": "balanced",
             "allergies": ["Nuts"], "dislikes": ["Broccoli"], "household_size": 2}
    r = client.post("/optimise-basket", json={"basket": ["D01"], "user_preferences": prefs})
    assert r.status_code == 200


def test_search_query_too_long():
    r = client.post("/search-foods", json={"query": "m" * (MAX_QUERY_LENGTH + 1)})
    assert r.status_code == 422


def test_feedback_rejects_extra_fields():
    r = client.post("/swap-feedback", json={
        "original_id": "P01", "substitute_id": "P02", "accepted": True, "padding": "z" * 1000,
    })
    assert r.status_code == 422


def test_feedback_rejects_long_ids():
    r = client.post("/swap-feedback", json={"original_id": "P" * 17, "substitute_id": "P02", "accepted": True})
    assert r.status_code == 422


def test_oversized_body_rejected_before_parsing():
    body = json.dumps({"basket": ["D01"], "pad": "z" * MAX_BODY_BYTES})
    r = client.post("/optimise-basket", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json() == {"detail": f"Request body too large: the limit is {MAX_BODY_BYTES} bytes."}
