"""
Pork feed signal log (issue #18): one row per reading date, evidence only.
"""

import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("log_feed_signal", ROOT / "scripts" / "log_feed_signal.py")
logger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(logger)


def _run(monkeypatch, log_path, *argv):
    monkeypatch.setattr(logger, "LOG", log_path)
    monkeypatch.setattr("sys.argv", ["log_feed_signal.py", *argv])
    return logger.main()


def test_logs_one_row_per_reading_date(tmp_path, monkeypatch):
    log = tmp_path / "log.csv"
    assert _run(monkeypatch, log, "--source", "test") == 0
    assert _run(monkeypatch, log, "--source", "test") == 0  # same as_of: no new row
    rows = list(csv.DictReader(log.open()))
    assert len(rows) == 1
    row = rows[0]
    assert row["category"] == "pork"
    assert set(row) == set(logger.FIELDS)
    assert 0 <= float(row["pressure"]) <= 1
    assert len(row["input_file_sha256"]) == 64


def test_committed_log_is_well_formed():
    rows = list(csv.DictReader(logger.LOG.open()))
    dates = [r["as_of"] for r in rows]
    assert dates == sorted(dates) and len(dates) == len(set(dates))
    assert {"2026-09-19", "2026-10-31", "2026-11-07"} <= set(dates)


def test_app_and_api_never_read_the_log():
    for folder in (ROOT / "backend" / "api", ROOT / "backend" / "engines",
                   ROOT / "backend" / "services", ROOT / "frontend" / "lib"):
        for f in folder.rglob("*"):
            if f.suffix in {".py", ".dart"}:
                assert "pork_feed_signal_log" not in f.read_text(), f
