#!/usr/bin/env python3
"""
Confirm the frozen backtest still reproduces its published headline result:
soyameal -> GB deadweight pig price at a 20-week lag, r = +0.381, p = 0.012,
n = 43 (backend/data/validation/feed_lead_lag.md).

Uses the analysis code and workbooks in backend/data/validation read-only:
nothing is written there (bytecode caching is disabled for the import).
Exits non-zero if any figure differs at the published precision.
"""

import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True

VALIDATION = Path(__file__).resolve().parents[1] / "backend" / "data" / "validation"
EXPECTED = {"lag_weeks": 20, "r": 0.381, "p": 0.012, "n": 43}


def main() -> int:
    spec = importlib.util.spec_from_file_location("feed_lead_lag", VALIDATION / "feed_lead_lag.py")
    fll = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fll)

    feed = fll.load_feed(VALIDATION / "UK_feed_ingredient_prices.xlsx")
    pig = fll.load_pig(VALIDATION / "All_historic_pig_data.xlsx")
    soy = fll.nearest_delivery(feed, fll.SOYAMEAL)
    res = fll.lead_lag(soy, pig, [EXPECTED["lag_weeks"]])
    row = res.iloc[0]
    got = {"lag_weeks": int(row.lag_weeks), "r": round(float(row.r), 3),
           "p": round(float(row.p), 3), "n": int(row.n)}

    print(f"expected {EXPECTED}\nobserved {got}")
    if got != EXPECTED:
        print("MISMATCH: the frozen backtest no longer reproduces its published result.")
        return 1
    print("OK: frozen backtest reproduces r=0.381, p=0.012, n=43 at 20 weeks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
