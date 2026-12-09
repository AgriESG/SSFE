"""
Scoring snapshots (issue #16): fixed inputs, saved outputs. Any change to food
scores, supply pressure, the feed-cost calculation or which swaps are chosen
and how they rank fails here.

If a change is intended (and approved), regenerate the snapshot and review the
diff in the PR:

    UPDATE_SNAPSHOTS=1 pytest tests/test_scoring_snapshots.py
"""

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import main
from engines.feed_cost_pressure import current_feed_pressure, load_feed_series

SNAPSHOT = Path(__file__).parent / "fixtures" / "scoring_snapshot.json"
FROZEN_FEED = Path(__file__).resolve().parents[1] / "data" / "validation" / "UK_feed_ingredient_prices.xlsx"

client = TestClient(main.app)

SMALL_BASKET = ["D01", "P01", "P06", "P17", "C01", "C05", "V01", "F01"]
SCENARIOS = {
    "whole_catalogue_default": (None, {}),
    "small_budget_low_sustain_high": (SMALL_BASKET, {
        "budget_preference": "low", "sustainability_priority": "high", "nutrition_goal": "balanced"}),
    "small_budget_high_protein": (SMALL_BASKET, {
        "budget_preference": "high", "sustainability_priority": "low", "nutrition_goal": "high_protein"}),
}
SUB_FIELDS = ["original_id", "substitute_id", "env_delta", "cost_delta", "nutrition_delta",
              "pareto_rank", "pareto_front_size", "preference_score", "supply_stability",
              "realism_score", "carbon_delta_kg_per_kg", "cost_delta_gbp_per_kg"]


def _r(v):
    return round(v, 4) if isinstance(v, float) else v


def build_snapshot() -> dict:
    foods, _, _ = main.get_data()
    snap = {"food_scores": {}, "supply_pressure": {}, "frozen_feed_pressure": {}, "optimise": {}}

    for fid in foods["food_id"]:
        row, price = main.get_food_by_id(fid)
        snap["food_scores"][fid] = {k: _r(v) for k, v in main.score_food_row(row, price).items()}

    sp = main._supply_pressure
    snap["supply_pressure"] = {
        "grain_pressure": {k: _r(float(v)) for k, v in sp["grain_pressure"].items()},
        "food_category_pressure": {k: _r(float(v)) for k, v in sp["food_category_pressure"].items()},
    }

    feed = current_feed_pressure(load_feed_series(str(FROZEN_FEED)), "pork")
    snap["frozen_feed_pressure"] = {k: _r(feed[k]) for k in
                                    ("pressure", "pct_change_13w", "price_now", "price_13w_ago", "as_of")}

    for name, (basket, prefs) in SCENARIOS.items():
        basket = basket or list(foods["food_id"])
        body = client.post("/optimise-basket", json={"basket": basket, "user_preferences": prefs}).json()
        snap["optimise"][name] = {
            "before": {k: _r(v) for k, v in body["before"].items()},
            "after": {k: _r(v) for k, v in body["after"].items()},
            "substitutions": [{f: _r(s[f]) for f in SUB_FIELDS} for s in body["substitutions"]],
        }
    return snap


def _assert_close(actual, expected, path="snapshot"):
    if isinstance(expected, dict):
        assert set(actual) == set(expected), f"{path}: keys differ"
        for k in expected:
            _assert_close(actual[k], expected[k], f"{path}.{k}")
    elif isinstance(expected, list):
        assert len(actual) == len(expected), f"{path}: length {len(actual)} != {len(expected)}"
        for i, (a, e) in enumerate(zip(actual, expected)):
            _assert_close(a, e, f"{path}[{i}]")
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, abs=1e-3), f"{path}: {actual} != {expected}"
    else:
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"


def test_scoring_matches_snapshot():
    snap = build_snapshot()
    if os.getenv("UPDATE_SNAPSHOTS") == "1":
        SNAPSHOT.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n")
        pytest.skip("snapshot updated; review the diff")
    _assert_close(snap, json.loads(SNAPSHOT.read_text()))


def test_realism_threshold_override_takes_effect():
    """Issue #24: filter_by_realism(threshold=...) used to ignore its argument."""
    from engines.behavioural_realism import REALISM_THRESHOLD, filter_by_realism

    main.get_data()
    _, subs, _ = main.get_data()
    candidates = [{"original_id": str(r.food_id), "substitute_id": str(r.substitute_food_id)}
                  for r in subs.itertuples()]
    default = filter_by_realism(candidates, main._food_lookup)
    same = filter_by_realism(candidates, main._food_lookup, threshold=REALISM_THRESHOLD)
    none_pass = filter_by_realism(candidates, main._food_lookup, threshold=1.01)
    all_pass = filter_by_realism(candidates, main._food_lookup, threshold=0.0)
    assert len(default) == len(same)
    assert none_pass == []
    assert len(all_pass) == len(candidates) >= len(default)
