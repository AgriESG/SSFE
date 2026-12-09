"""
Telemetry identifiers (issue #9): swap feedback IDs must look like food IDs.
"""

import re

import pytest
from fastapi.testclient import TestClient

from api.main import FOOD_ID_PATTERN, app, get_data

client = TestClient(app)


def _post(original_id, substitute_id="P02"):
    return client.post("/swap-feedback", json={
        "original_id": original_id, "substitute_id": substitute_id, "accepted": False,
    })


def test_every_real_food_id_is_accepted_by_the_pattern():
    foods, _, _ = get_data()
    assert all(re.match(FOOD_ID_PATTERN, fid) for fid in foods["food_id"])


@pytest.mark.parametrize("food_id", ["P01", "d04", "C12"])
def test_valid_ids_are_recorded(food_id):
    r = _post(food_id)
    assert r.status_code == 200
    assert r.json() == {"status": "recorded", "outcome": "dismissed"}


@pytest.mark.parametrize("bad", [
    "", "P", "01", "P01:x", "P01-P02", "P 01", "P01\n", "../P01", "ABCD1", "P12345", "<script>",
])
def test_malformed_ids_are_rejected(bad):
    assert _post(bad).status_code == 422
    assert _post("P01", bad).status_code == 422
