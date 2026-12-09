"""
Missing retailer prices (issue #4): null with a flag, never treated as free,
and no cost score changes.
"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app, build_rationale, get_data, get_food_by_id

client = TestClient(app)

PRICED = "D01"     # Milk (whole), has a price
UNPRICED = "P09"   # Eggs (whole), no Aldi/ASDA/Tesco price

FIXTURE = Path(__file__).parent / "fixtures" / "cost_scores_v036.json"


def _price_known(food_id):
    return get_food_by_id(food_id)[1] is not None


def test_unpriced_food_reports_null_with_flag():
    body = client.get(f"/foods/{UNPRICED}").json()
    assert body["price_per_kg_gbp"] is None
    assert body["price_available"] is False
    assert body["scores"]["cost"] == 50.0  # neutral default, unchanged


def test_priced_food_reports_price_with_flag():
    body = client.get(f"/foods/{PRICED}").json()
    assert body["price_per_kg_gbp"] > 0
    assert body["price_available"] is True


def test_calculate_impact_lists_items_without_price():
    body = client.post("/calculate-impact", json={"basket": [PRICED, UNPRICED]}).json()
    by_id = {i["food_id"]: i for i in body["items"]}
    assert by_id[UNPRICED]["price_per_kg"] is None
    assert by_id[UNPRICED]["price_available"] is False
    assert by_id[PRICED]["price_available"] is True
    assert body["items_without_price"] == [UNPRICED]


def test_every_cost_score_matches_the_reference():
    """Decision 1(a): the 0.0 price floor keeps cost scores identical, except
    the nine foods whose real ASDA price was hidden by a 0 at Aldi (decision a)."""
    expected = json.loads(FIXTURE.read_text())["cost_scores"]
    foods, _, _ = get_data()
    assert len(expected) == len(foods)
    for food_id, cost in expected.items():
        assert client.get(f"/foods/{food_id}").json()["scores"]["cost"] == cost, food_id


def test_rationale_makes_no_price_claim_without_prices():
    assert "cheaper" in build_rationale(0, 10, 0, None, prices_known=True)
    text = build_rationale(0, 10, 0, None, prices_known=False)
    assert "cheaper" not in text and "pricier" not in text
    text = build_rationale(0, -10, 0, None, prices_known=False)
    assert "cheaper" not in text and "pricier" not in text


def test_swaps_involving_unpriced_food_have_no_money_figure_or_price_claim():
    foods, _, _ = get_data()
    body = client.post("/optimise-basket", json={"basket": list(foods["food_id"])}).json()
    checked = 0
    for s in body["substitutions"]:
        if _price_known(s["original_id"]) and _price_known(s["substitute_id"]):
            continue
        checked += 1
        assert s["cost_delta_gbp_per_kg"] is None, s
        assert "cheaper" not in s["rationale"] and "pricier" not in s["rationale"], s
    assert checked > 0, "expected at least one swap involving an unpriced food"


def test_cost_delta_gbp_only_when_both_prices_known():
    foods, _, _ = get_data()
    body = client.post("/optimise-basket", json={"basket": list(foods["food_id"])}).json()
    for s in body["substitutions"]:
        if s["cost_delta_gbp_per_kg"] is not None:
            assert _price_known(s["original_id"]) and _price_known(s["substitute_id"])


ASDA_FALLBACK = {"D08": 3.67, "D14": 1.05, "P28": 9.4, "P29": 9.5, "P13": 4.42,
                 "P14": 4.73, "C08": 1.78, "C09": 2.2, "C12": 1.3}


def test_zero_at_aldi_falls_back_to_asda():
    for food_id, asda in ASDA_FALLBACK.items():
        body = client.get(f"/foods/{food_id}").json()
        assert body["price_available"] is True, food_id
        assert body["price_per_kg_gbp"] == asda, food_id
