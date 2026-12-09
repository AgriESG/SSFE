#!/usr/bin/env python3
"""
Append the current live pork feed-cost signal to a permanent log (issue #18).

The log, backend/data/signals/pork_feed_signal_log.csv, records each weekly
reading (date, value, inputs) so it can later be compared with what UK
farm-gate pig prices actually did 20-26 weeks on. It is evidence only: the app
and API never read it.

One row per AHDB reading date (as_of); re-running for the same date is a no-op.
Called by scripts/refresh_feed.sh, so each refresh PR carries its log row.

    backend/.venv/bin/python scripts/log_feed_signal.py [--file X.xlsx] [--source TEXT]
"""

import argparse
import csv
import datetime as dt
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from engines.feed_cost_pressure import current_feed_pressure, load_feed_series  # noqa: E402

LIVE = ROOT / "backend" / "data" / "live" / "UK_feed_ingredient_prices.xlsx"
LOG = ROOT / "backend" / "data" / "signals" / "pork_feed_signal_log.csv"
FIELDS = ["as_of", "category", "pressure", "stability", "pct_change_13w",
          "price_now_gbp_per_t", "price_13w_ago_gbp_per_t", "lead_horizon_weeks",
          "logged_at", "source", "input_file_sha256"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path, default=LIVE, help="feed price workbook (default: live file)")
    ap.add_argument("--source", default="manual", help="what produced this reading")
    ap.add_argument("--logged-at", help="ISO timestamp (default: now, UTC)")
    args = ap.parse_args()

    series = load_feed_series(str(args.file))
    signal = current_feed_pressure(series, "pork") if series is not None else None
    if signal is None:
        print(f"✗ No pork feed signal could be computed from {args.file}", file=sys.stderr)
        return 1

    existing = set()
    if LOG.exists():
        with LOG.open(newline="") as f:
            existing = {row["as_of"] for row in csv.DictReader(f)}
    if signal["as_of"] in existing:
        print(f"= {signal['as_of']} already logged; nothing added.")
        return 0

    lo, hi = signal["lead_horizon_weeks"]
    row = {
        "as_of": signal["as_of"],
        "category": "pork",
        "pressure": signal["pressure"],
        "stability": signal["stability"],
        "pct_change_13w": signal["pct_change_13w"],
        "price_now_gbp_per_t": signal["price_now"],
        "price_13w_ago_gbp_per_t": signal["price_13w_ago"],
        "lead_horizon_weeks": f"{lo}-{hi}",
        "logged_at": args.logged_at or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": args.source,
        "input_file_sha256": hashlib.sha256(args.file.read_bytes()).hexdigest(),
    }
    new_file = not LOG.exists()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        if new_file:
            w.writeheader()
        w.writerow(row)
    print(f"+ logged {row['as_of']}: pressure {row['pressure']}, {row['pct_change_13w']:+}% over 13 weeks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
