"""
Diet, allergy and dislike filtering in /optimise-basket (issue #64). No swap
may break the user's diet, contain a declared allergen, or be a disliked
food, for any basket item. Users with no restrictions see unchanged results
(the scoring snapshot covers that).
"""

import pytest
from fastapi.testclient import TestClient

from api import main
from api.main import app, get_data
from services.dietary import (
    ALLERGY_LABELS, DIET_ALLOWS, DIETS, DISLIKE_LABELS, load_dietary_tags,
)

client = TestClient(app)

APP_ALLERGIES = ["Dairy", "Lactose Intolerant", "Gluten", "Nuts", "Soy", "Eggs", "Shellfish", "Fish"]
APP_DISLIKES = ["Tofu", "Mushrooms", "Lentils", "Broccoli", "Spinach", "Chickpeas",
                "Beans (kidney, baked, etc.)", "Oats"]


@pytest.fixture(scope="module")
def tags():
    foods, _, _ = get_data()
    return load_dietary_tags(foods["food_id"])


@pytest.fixture(scope="module")
def catalogue():
    foods, _, _ = get_data()
    return list(foods["food_id"].astype(str))


def _optimise(basket, prefs):
    r = client.post("/optimise-basket", json={"basket": basket, "user_preferences": prefs})
    assert r.status_code == 200, r.text
    return r.json()


# -- Every food, every restriction -------------------------------------------

@pytest.mark.parametrize("diet", DIETS)
def test_no_swap_breaks_the_diet(diet, tags, catalogue):
    body = _optimise(catalogue, {"diet_type": diet})
    for swap in body["substitutions"]:
        assert tags[swap["substitute_id"]].diet in DIET_ALLOWS[diet], swap["substitute_name"]


@pytest.mark.parametrize("label", APP_ALLERGIES)
def test_no_swap_contains_a_declared_allergen(label, tags, catalogue):
    allergens = ALLERGY_LABELS[label.lower()]
    body = _optimise(catalogue, {"allergies": [label]})
    for swap in body["substitutions"]:
        assert not (tags[swap["substitute_id"]].allergens & allergens), swap["substitute_name"]


@pytest.mark.parametrize("label", APP_DISLIKES)
def test_no_swap_is_a_disliked_food(label, catalogue):
    disliked = DISLIKE_LABELS[label.lower()]
    body = _optimise(catalogue, {"dislikes": [label]})
    assert not {s["substitute_id"] for s in body["substitutions"]} & disliked


def test_everything_at_once(tags, catalogue):
    prefs = {"diet_type": "vegan", "allergies": APP_ALLERGIES, "dislikes": APP_DISLIKES}
    body = _optimise(catalogue, prefs)
    declared = set().union(*(ALLERGY_LABELS[a.lower()] for a in APP_ALLERGIES))
    disliked = set().union(*(DISLIKE_LABELS[d.lower()] for d in APP_DISLIKES))
    for swap in body["substitutions"]:
        t = tags[swap["substitute_id"]]
        assert t.diet == "vegan" and not (t.allergens & declared)
        assert swap["substitute_id"] not in disliked


# -- The cases reported in #64 -------------------------------------------------

def test_vegan_is_not_offered_milk_or_eggs():
    for food_id in ("D14", "P13"):  # soy milk -> milk, firm tofu -> eggs on main
        body = _optimise([food_id], {"diet_type": "vegan"})
        for swap in body["substitutions"]:
            assert swap["substitute_id"] not in {"D01", "D02", "D03", "P09"}


def test_nut_allergy_and_tofu_dislike():
    body = _optimise(["P09", "P14"], {"allergies": ["Nuts"], "dislikes": ["Tofu"]})
    assert not {s["substitute_id"] for s in body["substitutions"]} & {"P13", "P14", "P19", "P20"}


def test_beans_dislike_keeps_green_beans():
    assert DISLIKE_LABELS["beans"] == DISLIKE_LABELS["beans (kidney, baked, etc.)"] == {"P17", "P18"}


# -- Items with nothing suitable left -----------------------------------------

def test_item_with_no_suitable_swap_is_reported():
    # Find an item whose every candidate is excluded for a vegan.
    body = _optimise(["P01", "P03", "D01", "P10"], {"diet_type": "vegan"})
    reported = {i["food_id"]: i for i in body["items_without_suitable_swap"]}
    swapped = {s["original_id"] for s in body["substitutions"]}
    assert reported, "expected at least one meat or dairy item with only animal swaps"
    for fid, item in reported.items():
        assert fid not in swapped
        assert item["excluded"]["diet"] > 0
    assert body["dietary_restrictions_applied"]["diet_type"] == "vegan"


def test_basket_items_themselves_are_kept():
    body = _optimise(["P01"], {"diet_type": "vegan"})
    assert body["items_scored"] == 1


def test_untagged_food_is_never_offered(monkeypatch, catalogue):
    get_data()
    tags = dict(main._dietary_tags)
    tags.pop("P13")
    monkeypatch.setattr(main, "_dietary_tags", tags)
    body = _optimise(catalogue, {"diet_type": "vegetarian"})
    assert "P13" not in {s["substitute_id"] for s in body["substitutions"]}


# -- No restrictions -----------------------------------------------------------

def test_no_restrictions_applied_by_default():
    body = _optimise(["P13"], {})
    assert body["items_without_suitable_swap"] == []
    assert body["dietary_restrictions_applied"] == {
        "diet_type": "omnivore", "allergens": [], "disliked_foods": []}


# -- Validation ----------------------------------------------------------------

@pytest.mark.parametrize("prefs, message", [
    ({"diet_type": "carnivore"}, "diet_type must be one of"),
    ({"diet_type": ["vegan"]}, "diet_type must be"),
    ({"allergies": ["Peanut dust"]}, "allergies has unrecognised values: Peanut dust"),
    ({"allergies": "Nuts"}, "allergies must be a list of strings"),
    ({"allergies": [1]}, "allergies must be a list of strings"),
    ({"dislikes": ["Kale"]}, "dislikes has unrecognised values: Kale"),
])
def test_bad_restrictions_are_422(prefs, message):
    r = client.post("/optimise-basket", json={"basket": ["P01"], "user_preferences": prefs})
    assert r.status_code == 422
    assert message in " ".join(e["msg"] for e in r.json()["detail"])


def test_every_app_label_is_accepted():
    prefs = {"diet_type": "vegan", "allergies": APP_ALLERGIES,
             "dislikes": APP_DISLIKES + ["Beans"]}  # "Beans" from builds <= 11
    assert client.post("/optimise-basket", json={"basket": ["P01"], "user_preferences": prefs}).status_code == 200


def test_canonical_allergen_names_are_accepted():
    prefs = {"allergies": ["sesame", "mustard", "lupin"]}
    assert client.post("/optimise-basket", json={"basket": ["C03"], "user_preferences": prefs}).status_code == 200
