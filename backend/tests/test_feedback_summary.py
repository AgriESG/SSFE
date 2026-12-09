"""
Swap feedback summary (issue #19) and the suggested-swaps counter.
"""

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from api import main, metrics

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("feedback_summary", ROOT / "scripts" / "feedback_summary.py")
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)

SAMPLE = {
    "totals": {"m:swaps_suggested": 40, "m:swaps_accepted": 9, "m:swaps_dismissed": 3,
               "m:swappair:P01-P02:accepted": 4, "m:total": 500},
    "daily": {"m:swaps_accepted:daily:2026-11-02": 5, "m:swaps_dismissed:daily:2026-12-08": 3,
              "m:swaps_suggested:daily:2026-12-01": 40, "m:daily:2026-12-08": 20},
}


def test_summary_aggregates():
    s = fs.summarise(SAMPLE)
    assert s["suggested"] == 40 and s["accepted"] == 9 and s["dismissed"] == 3
    assert s["acceptance_rate_of_decided"] == 0.75
    assert s["decided_share_of_suggested"] == 0.3
    assert s["feedback_dates"] == ["2026-11-02", "2026-12-08"]
    assert s["suggestions_counted_since"] == "2026-12-01"


def test_summary_handles_no_data():
    s = fs.summarise({"totals": {}, "daily": {}})
    assert s["acceptance_rate_of_decided"] is None and s["feedback_dates"] is None


def test_summary_output_has_no_pairs_or_identifiers(capsys, tmp_path):
    f = tmp_path / "m.json"
    import json
    f.write_text(json.dumps(SAMPLE))
    import sys
    sys.argv = ["feedback_summary.py", "--json", str(f)]
    assert fs.main() == 0
    out = capsys.readouterr().out
    assert "P01" not in out and "swappair" not in out
    assert "Acceptance rate:   75.0 %" in out


def test_optimise_counts_suggested_swaps(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "record", lambda commands: calls.append(commands))
    monkeypatch.setattr(metrics, "record", lambda commands: None)
    body = TestClient(main.app).post("/optimise-basket", json={"basket": ["D01", "P01", "C01"]}).json()
    n = len(body["substitutions"])
    suggested = [c for c in calls if c[0][1] == "m:swaps_suggested"]
    assert suggested and suggested[0][0] == ["INCRBY", "m:swaps_suggested", n]


def test_optimise_records_telemetry_from_its_worker_thread(monkeypatch):
    """Regression: /optimise-basket is sync, so FastAPI runs it in a worker
    thread with no event loop; recording telemetry there must not 500."""
    sent = []

    async def fake_pipeline(commands):
        sent.append(commands)

    monkeypatch.setattr(metrics, "_pipeline", fake_pipeline)
    with TestClient(main.app) as client:
        r = client.post("/optimise-basket", json={"basket": ["D01", "P01", "C01"]})
    assert r.status_code == 200
    assert any(c[0][1] == "m:swaps_suggested" for c in sent)


def test_record_outside_any_loop_logs_and_does_not_raise(caplog):
    assert metrics.record([["INCR", "m:test"]]) is None
    assert "telemetry not recorded" in caplog.text
