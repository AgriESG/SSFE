"""
Preference value types (issue #56). budget_preference, sustainability_priority
and nutrition_goal are looked up in the optimiser's weight tables. A list or
object there used to raise TypeError (500), and other non-strings were silently
replaced by defaults. Both now get 422 naming the field.
"""

import pytest
from fastapi.testclient import TestClient

from api.main import STRING_PREFERENCE_KEYS, app

client = TestClient(app, raise_server_exceptions=False)

NON_STRINGS = [["balanced"], {"a": 1}, 5, 1.5, True, None]


def _messages(response):
    return " ".join(str(e.get("msg", "")) for e in response.json()["detail"])


@pytest.mark.parametrize("path", ["/optimise-basket", "/calculate-impact"])
@pytest.mark.parametrize("key", STRING_PREFERENCE_KEYS)
@pytest.mark.parametrize("value", NON_STRINGS, ids=repr)
def test_non_string_weighting_preference_is_422(path, key, value):
    r = client.post(path, json={"basket": ["P01"], "user_preferences": {key: value}})
    assert r.status_code == 422
    assert f"user_preferences.{key} must be a string" in _messages(r)


@pytest.mark.parametrize("key", STRING_PREFERENCE_KEYS)
def test_string_weighting_preference_is_accepted(key):
    r = client.post("/optimise-basket", json={"basket": ["P01"], "user_preferences": {key: "medium"}})
    assert r.status_code == 200


def test_app_payload_with_list_valued_other_keys_is_accepted():
    # allergies and dislikes are lists in the app's payload and must stay valid.
    prefs = {"diet_type": "vegan", "budget_preference": "low",
             "sustainability_priority": "high", "nutrition_goal": "highProtein",
             "allergies": ["nuts", "soy"], "dislikes": []}
    r = client.post("/optimise-basket", json={"basket": ["P01"], "user_preferences": prefs})
    assert r.status_code == 200


def test_omitted_preferences_still_use_defaults():
    r = client.post("/optimise-basket", json={"basket": ["P01"]})
    assert r.status_code == 200
    weights = r.json()["substitutions"][0]["weights_applied"]
    assert weights["supply_stability"] == 0.1765
