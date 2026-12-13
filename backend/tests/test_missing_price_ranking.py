"""
Missing prices in swap ranking (issue #58). When either food in a pair has no
retailer price, cost is left out of that pair's comparison: dominance uses the
other objectives, ranking weights are renormalised without cost, cost_delta is
0, and the rationale says the price was unavailable.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import PRICE_UNAVAILABLE_NOTE, app, build_rationale, get_data, get_food_by_id
from engines.pareto_optimiser import (
    OBJECTIVES, build_preference_weights, dominates, optimise_substitutions,
)

client = TestClient(app)

README = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
MISSING_SECTION = README.split("### Missing prices", 1)[1].split("\n### ", 1)[0]


def _candidate(sub_id, cost, nutrition, env, cost_known=True):
    return {"original_id": "X", "substitute_id": sub_id, "substitute_name": sub_id,
            "role": "protein", "food_category": "unknown", "cost_delta": cost,
            "nutrition_delta": nutrition, "env_delta": env, "cost_known": cost_known}


def _top_swap(food_id, prefs=None):
    body = client.post("/optimise-basket",
                       json={"basket": [food_id], "user_preferences": prefs or {}}).json()
    return body["substitutions"][0]


# -- Engine -------------------------------------------------------------------

def test_cost_is_not_compared_when_either_candidate_is_unpriced():
    priced = _candidate("A", cost=30, nutrition=5, env=5)
    unpriced = _candidate("B", cost=0, nutrition=5, env=5, cost_known=False)
    # On cost alone A would dominate B; with cost excluded they tie.
    assert not dominates(priced, unpriced, OBJECTIVES)
    assert not dominates(unpriced, priced, OBJECTIVES)


def test_priced_candidates_still_compare_on_cost():
    assert dominates(_candidate("A", 30, 5, 5), _candidate("B", 10, 5, 5), OBJECTIVES)


def test_unpriced_candidate_is_ranked_with_cost_weight_removed():
    result = optimise_substitutions([_candidate("B", 0, 10, 10, cost_known=False)], {})
    weights = result["recommendations"][0]["weights_applied"]
    default = build_preference_weights({})
    assert "cost_delta" not in weights
    assert sum(weights.values()) == pytest.approx(1.0, abs=1e-3)
    rest = default["env_delta"] + default["nutrition_delta"] + default["supply_stability"]
    assert weights["env_delta"] == round(default["env_delta"] / rest, 4)


def test_priced_candidate_keeps_full_weights():
    result = optimise_substitutions([_candidate("A", 5, 10, 10)], {})
    assert result["recommendations"][0]["weights_applied"] == build_preference_weights({})


# -- API ----------------------------------------------------------------------

@pytest.mark.parametrize("food_id", ["V06", "F15", "D04"])  # unpriced orig, unpriced sub, mixed
def test_unpriced_swap_reports_cost_not_compared(food_id):
    swap = _top_swap(food_id)
    orig_priced = get_food_by_id(swap["original_id"])[1] is not None
    sub_priced = get_food_by_id(swap["substitute_id"])[1] is not None
    assert not (orig_priced and sub_priced), "example should involve an unpriced food"
    assert swap["cost_compared"] is False
    assert swap["cost_delta"] == 0
    assert swap["cost_delta_gbp_per_kg"] is None
    assert "cost_delta" not in swap["weights_applied"]
    assert swap["rationale"].endswith(PRICE_UNAVAILABLE_NOTE)


def test_priced_swap_is_unchanged_in_shape():
    swap = _top_swap("D01")
    assert get_food_by_id(swap["substitute_id"])[1] is not None
    assert swap["cost_compared"] is True
    assert PRICE_UNAVAILABLE_NOTE not in swap["rationale"]
    assert "cost_delta" in swap["weights_applied"]


def test_no_swap_involving_an_unpriced_food_carries_a_cost_delta():
    foods, subs, _ = get_data()
    for food_id in sorted(set(subs["food_id"].astype(str))):
        body = client.post("/optimise-basket", json={"basket": [food_id]}).json()
        for swap in body["substitutions"]:
            priced = (get_food_by_id(swap["original_id"])[1] is not None
                      and get_food_by_id(swap["substitute_id"])[1] is not None)
            assert swap["cost_compared"] is priced
            if not priced:
                assert swap["cost_delta"] == 0


def test_rationale_note_only_when_price_missing():
    assert build_rationale(5, 5, 5, None, prices_known=True) == \
        "Swap for lower environmental impact (+5 pts), cheaper (+5 cost pts), better nutrition (+5 pts)."
    assert build_rationale(0, 30, 0, None, prices_known=False) == \
        "Marginal combined improvement. " + PRICE_UNAVAILABLE_NOTE


def test_readme_figures_match_the_data():
    foods, _, _ = get_data()
    unpriced = [f for f in foods["food_id"].astype(str) if get_food_by_id(f)[1] is None]
    assert f"{len(unpriced)} of the {len(foods)} foods" in MISSING_SECTION
    assert PRICE_UNAVAILABLE_NOTE in MISSING_SECTION
