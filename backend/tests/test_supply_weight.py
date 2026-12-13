"""
Applied supply stability weight (issue #57). The base weight is a fixed 0.15,
but build_preference_weights normalises all four weights together, so the
applied share varies with the other three. These tests pin that behaviour and
check the README states the same figures. They do not change any weight.
"""

import itertools
from pathlib import Path

from engines.pareto_optimiser import (
    BUDGET_WEIGHTS, NUTRITION_WEIGHTS, SUPPLY_STABILITY_WEIGHT,
    SUSTAINABILITY_WEIGHTS, build_preference_weights,
)

README = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")

# Every known value plus one unknown, which falls back to the default.
COMBINATIONS = [
    {"budget_preference": b, "sustainability_priority": s, "nutrition_goal": n}
    for b, s, n in itertools.product(
        [*BUDGET_WEIGHTS, "unknown"],
        [*SUSTAINABILITY_WEIGHTS, "unknown"],
        [*NUTRITION_WEIGHTS, "unknown"],
    )
]


def _supply(prefs):
    return build_preference_weights(prefs)["supply_stability"]


def test_base_weight_is_unchanged():
    assert SUPPLY_STABILITY_WEIGHT == 0.15


def test_default_preferences_apply_0_1765():
    assert _supply({}) == 0.1765
    assert _supply({"budget_preference": "medium", "sustainability_priority": "medium",
                    "nutrition_goal": "balanced"}) == 0.1765


def test_applied_weight_varies_with_preferences():
    values = {_supply(p) for p in COMBINATIONS}
    assert len(values) > 1
    assert min(values) == 0.12
    assert max(values) == 0.2727


def test_extremes_are_the_documented_combinations():
    assert _supply({"budget_preference": "low", "sustainability_priority": "high",
                    "nutrition_goal": "high_protein"}) == 0.12
    assert _supply({"budget_preference": "low", "sustainability_priority": "high",
                    "nutrition_goal": "muscle_gain"}) == 0.12
    assert _supply({"budget_preference": "high", "sustainability_priority": "low",
                    "nutrition_goal": "balanced"}) == 0.2727


def test_applied_weight_is_base_over_sum_of_raw_weights():
    for prefs in COMBINATIONS:
        raw_total = (
            BUDGET_WEIGHTS.get(prefs["budget_preference"], 0.25)
            + SUSTAINABILITY_WEIGHTS.get(prefs["sustainability_priority"], 0.25)
            + NUTRITION_WEIGHTS.get(prefs["nutrition_goal"], 0.20)
            + SUPPLY_STABILITY_WEIGHT
        )
        assert _supply(prefs) == round(SUPPLY_STABILITY_WEIGHT / raw_total, 4)


def test_readme_states_the_computed_figures():
    values = {_supply(p) for p in COMBINATIONS}
    for figure in (SUPPLY_STABILITY_WEIGHT, _supply({}), min(values), max(values)):
        assert f"{figure:g}" in README, f"README does not mention {figure:g}"
    assert "regardless of preferences" not in README
