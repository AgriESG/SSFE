#!/usr/bin/env python3
"""
Summarise request latency and errors from AgriESG's structured request logs.

Reads log text on stdin (or files), keeps the JSON lines written by
backend/api/request_logging.py, and prints per-endpoint counts, error rate and
latency percentiles. Other log lines are ignored.

    python3 scripts/latency_report.py render-logs.txt
    pbpaste | python3 scripts/latency_report.py

Standard library only. Read-only.
"""

import fileinput
import json
import math
from collections import defaultdict


def percentile(values, p):
    """Nearest-rank percentile (p in 0-100) of a non-empty list."""
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def main():
    by_endpoint = defaultdict(list)
    for line in fileinput.input():
        start = line.find('{"event": "request"')
        if start < 0:
            continue
        try:
            rec = json.loads(line[start:])
        except json.JSONDecodeError:
            continue
        by_endpoint[rec.get("endpoint") or rec.get("path")].append(rec)
    if not by_endpoint:
        print("No request log lines found.")
        return

    rows = [("ALL", [r for recs in by_endpoint.values() for r in recs])]
    rows += sorted(by_endpoint.items(), key=lambda kv: -len(kv[1]))
    print(f"{'endpoint':32} {'requests':>8} {'5xx %':>6} {'4xx %':>6} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8}")
    for name, recs in rows:
        lat = [r["latency_ms"] for r in recs]
        n = len(recs)
        e5 = sum(r["status"] >= 500 for r in recs) / n * 100
        e4 = sum(400 <= r["status"] < 500 for r in recs) / n * 100
        print(f"{name:32} {n:>8} {e5:>6.1f} {e4:>6.1f} {percentile(lat, 50):>8.1f} "
              f"{percentile(lat, 95):>8.1f} {percentile(lat, 99):>8.1f}")


if __name__ == "__main__":
    main()
