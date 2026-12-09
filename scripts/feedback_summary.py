#!/usr/bin/env python3
"""
Summarise swap feedback as aggregates only (issue #19).

Reads the API's anonymous telemetry totals from the token-protected
/metrics-internal endpoint (or a saved copy of its JSON) and prints:
swaps suggested, accepted and dismissed, the acceptance rate, and the date
range covered. The telemetry stores counts only; there are no user or device
identifiers to report, and per-food-pair counts are not printed.

    METRICS_TOKEN=... python3 scripts/feedback_summary.py
    python3 scripts/feedback_summary.py --json metrics.json

Standard library only. Read-only.
"""

import argparse
import json
import os
import re
import sys
import urllib.request

DEFAULT_URL = "https://agriesg-api.onrender.com/metrics-internal"
DAILY = re.compile(r"^m:swaps_(suggested|accepted|dismissed):daily:(\d{4}-\d{2}-\d{2})$")


def fetch(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={"X-Metrics-Token": token})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def summarise(metrics: dict) -> dict:
    totals = metrics.get("totals", {})
    daily = metrics.get("daily", {})
    accepted = int(totals.get("m:swaps_accepted", 0))
    dismissed = int(totals.get("m:swaps_dismissed", 0))
    suggested = int(totals.get("m:swaps_suggested", 0))
    dates = {"suggested": [], "feedback": []}
    for key in daily:
        m = DAILY.match(key)
        if m:
            dates["suggested" if m.group(1) == "suggested" else "feedback"].append(m.group(2))
    decided = accepted + dismissed
    return {
        "suggested": suggested,
        "accepted": accepted,
        "dismissed": dismissed,
        "acceptance_rate_of_decided": round(accepted / decided, 3) if decided else None,
        "decided_share_of_suggested": round(decided / suggested, 3) if suggested else None,
        "feedback_dates": [min(dates["feedback"]), max(dates["feedback"])] if dates["feedback"] else None,
        "suggestions_counted_since": min(dates["suggested"]) if dates["suggested"] else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="saved /metrics-internal response instead of fetching")
    ap.add_argument("--url", default=DEFAULT_URL)
    args = ap.parse_args()

    if args.json:
        with open(args.json) as f:
            metrics = json.load(f)
    else:
        token = os.environ.get("METRICS_TOKEN")
        if not token:
            print("Set METRICS_TOKEN, or pass --json with a saved response.", file=sys.stderr)
            return 1
        metrics = fetch(args.url, token)
    if "error" in metrics:
        print(f"Metrics store unavailable: {metrics['error']}", file=sys.stderr)
        return 1

    s = summarise(metrics)
    pct = lambda v: "n/a" if v is None else f"{v * 100:.1f} %"  # noqa: E731
    print(f"Swaps suggested:   {s['suggested']}"
          + (f"  (counted since {s['suggestions_counted_since']})" if s["suggestions_counted_since"] else ""))
    print(f"Accepted:          {s['accepted']}")
    print(f"Dismissed:         {s['dismissed']}")
    print(f"Acceptance rate:   {pct(s['acceptance_rate_of_decided'])} of swaps the user decided on")
    print(f"Decided:           {pct(s['decided_share_of_suggested'])} of suggested swaps got a decision")
    if s["feedback_dates"]:
        print(f"Feedback dates:    {s['feedback_dates'][0]} to {s['feedback_dates'][1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
