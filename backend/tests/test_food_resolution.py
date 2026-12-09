"""
Food resolution (issue #3): a name must never be scored as a different food.
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app, get_data
from services.food_resolver import FoodResolver

client = TestClient(app)


@pytest.fixture(scope="module")
def resolver():
    foods, _, _ = get_data()
    return FoodResolver(list(zip(foods["food_id"], foods["Food_name"])))


def _resolved_id(resolver, text):
    r = resolver.resolve_one(text)
    assert r["status"] == "resolved", r
    return r["food_id"]


# -- Unit: resolver ---------------------------------------------------------

def test_exact_id_is_case_insensitive(resolver):
    assert _resolved_id(resolver, "d01") == "D01"
    assert resolver.resolve_one("D01")["match"] == "id"


def test_exact_full_name(resolver):
    assert _resolved_id(resolver, "Natural Yoghurt (whole milk)") == "D06"


def test_whole_milk_is_milk_not_yoghurt(resolver):
    r = resolver.resolve_one("whole milk")
    assert r["status"] == "resolved"
    assert r["food_id"] == "D01"
    assert "yoghurt" not in r["food_name"].lower()


@pytest.mark.parametrize("text, food_id", [
    ("semi-skimmed milk", "D02"),
    ("chicken breast", "P01"),
    ("eggs", "P09"),
    ("white rice", "C01"),
    ("Kale", "V08"),
])
def test_high_confidence_names(resolver, text, food_id):
    assert _resolved_id(resolver, text) == food_id


@pytest.mark.parametrize("text", ["milk", "rice", "chicken", "yoghurt", "beef"])
def test_ambiguous_names_are_not_scored(resolver, text):
    r = resolver.resolve_one(text)
    assert r["status"] == "unmatched"
    assert r["reason"] == "ambiguous"
    assert len(r["did_you_mean"]) >= 2


def test_unknown_name_suggests_close_spelling(resolver):
    r = resolver.resolve_one("bananna")
    assert r["status"] == "unmatched"
    assert r["reason"] == "unknown"
    assert [s["food_name"] for s in r["did_you_mean"]] == ["Bananas"]


def test_unknown_name_with_no_suggestions(resolver):
    r = resolver.resolve_one("xyzzy")
    assert r == {"input": "xyzzy", "status": "unmatched", "reason": "unknown", "did_you_mean": []}


# -- API: both basket endpoints ---------------------------------------------

@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
def test_whole_milk_request_scores_milk(path):
    body = client.post(path, json={"basket": ["whole milk"]}).json()
    assert [r["food_id"] for r in body["resolved_items"]] == ["D01"]
    assert body["unmatched"] == []


@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
def test_ambiguous_and_unknown_are_reported_not_scored(path):
    body = client.post(path, json={"basket": ["D01", "milk", "xyzzy"]}).json()
    assert [r["food_id"] for r in body["resolved_items"]] == ["D01"]
    assert body["not_found"] == ["milk", "xyzzy"]
    reasons = {u["input"]: u["reason"] for u in body["unmatched"]}
    assert reasons == {"milk": "ambiguous", "xyzzy": "unknown"}


@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
def test_nothing_resolved_is_404_with_suggestions(path):
    response = client.post(path, json={"basket": ["milk"]})
    assert response.status_code == 404
    body = response.json()
    assert body["detail"] == "No valid foods found in basket"
    assert body["unmatched"][0]["reason"] == "ambiguous"
