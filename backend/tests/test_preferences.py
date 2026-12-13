"""
App preference values reach the optimiser (issue #41).
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app, normalise_preferences

client = TestClient(app)
BASKET = ["D01", "P01", "P06", "C01", "V01", "F01"]


def _weights(prefs):
    body = client.post("/optimise-basket", json={"basket": BASKET, "user_preferences": prefs}).json()
    return body["substitutions"][0]["weights_applied"]


def test_app_high_protein_gets_the_high_protein_weights():
    assert _weights({"nutrition_goal": "highProtein"}) == _weights({"nutrition_goal": "high_protein"})
    assert _weights({"nutrition_goal": "highProtein"}) != _weights({"nutrition_goal": "balanced"})


@pytest.mark.parametrize("goal", ["lowCarb", "highFibre"])
def test_goals_without_an_equivalent_rank_as_balanced(goal):
    assert normalise_preferences({"nutrition_goal": goal})["nutrition_goal"] == "balanced"


def test_engine_keys_and_other_preferences_pass_through():
    prefs = {"nutrition_goal": "high_protein", "budget_preference": "low", "allergies": ["nuts"]}
    assert normalise_preferences(prefs) == prefs


def test_every_app_goal_maps_to_a_known_engine_goal():
    app_goals = ["balanced", "highProtein", "lowCarb", "highFibre"]  # incl. goals builds <= 11 send
    for goal in app_goals:
        mapped = normalise_preferences({"nutrition_goal": goal})["nutrition_goal"]
        assert mapped in {"balanced", "high_protein", "weight_loss", "muscle_gain"}
