"""
Missing-price behaviour as documented in the README (issue #58). Pins what
the README says: unpriced foods score a neutral 50 on cost, that 50 feeds
cost_delta in both directions, and the rationale makes no price claim. The
README's figures are checked against the data so they cannot go stale.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.main as api
from api.main import app, get_data, get_food_by_id, score_food_row

client = TestClient(app)

README = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
MISSING_SECTION = README.split("### Missing prices", 1)[1].split("\n### ", 1)[0]


def _cost(food_id):
    row, price = get_food_by_id(food_id)
    return score_food_row(row, price)["cost"]


def _unpriced_ids():
    foods, _, _ = get_data()
    return [f for f in foods["food_id"].astype(str) if get_food_by_id(f)[1] is None]


def test_unpriced_food_scores_neutral_50():
    for food_id in _unpriced_ids():
        assert _cost(food_id) == 50.0


@pytest.mark.parametrize("orig, sub, expected", [
    ("V06", "V05", 38.48),   # cauliflower (unpriced) -> broccoli: credited as cheaper
    ("F16", "F15", -36.95),  # plums -> peaches (unpriced): penalised as dearer
])
def test_cost_delta_uses_the_neutral_score(orig, sub, expected):
    assert round(_cost(orig) - _cost(sub), 2) == expected
    assert f"{expected:.2f}".replace("-", "−") in MISSING_SECTION


def test_two_unpriced_foods_have_zero_cost_delta():
    assert _cost("F01") - _cost("F04") == 0  # apples -> pears, both unpriced


def test_swap_from_unpriced_food_makes_no_price_claim():
    body = client.post("/optimise-basket", json={"basket": ["V06"]}).json()
    swap = body["substitutions"][0]
    assert swap["cost_delta"] > 0
    assert swap["cost_delta_gbp_per_kg"] is None
    assert "cheaper" not in swap["rationale"] and "pricier" not in swap["rationale"]


def test_readme_figures_match_the_data():
    foods, _, prices = get_data()
    unpriced = _unpriced_ids()
    max_price = api._score_bounds["price"][1]
    priced = prices["best_price_per_kg"].dropna()
    share_cheaper = round(100 * (priced < max_price / 2).mean())

    assert f"{len(unpriced)} of the {len(foods)} foods" in MISSING_SECTION
    assert f"£{max_price:.2f}/kg" in MISSING_SECTION
    assert f"£{max_price / 2:.2f}/kg" in MISSING_SECTION
    assert f"{share_cheaper}% of priced foods" in MISSING_SECTION
