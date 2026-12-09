# Changelog

All notable changes to AgriESG. Format based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow the
API version reported at `/`.

## [Unreleased] (planned as 0.3.7)

Changes from the external technical review. Items marked *(open)* are in pull
requests awaiting merge; this list is finalised when v0.3.7 is tagged.

### Added
- CI on every pull request: ruff lint and pytest (#1, #25); frozen backtest
  reproduction check (#17, #42 *(open)*).
- `docs/decisions/` with an ADR template (#2, #26).
- Response models for every endpoint, so Swagger shows complete schemas
  (#5, #30 *(open)*); 400, 404 and 422 responses documented (#6, #31 *(open)*).
- `/ready` readiness check with data freshness, separate from `/health`
  (#12, #37 *(open)*).
- Structured request logs with request id and latency (#11, #36 *(open)*).
- Uptime monitoring guide and `scripts/latency_report.py` for p95 latency
  (#13, #38 *(open)*).
- Test suite: data loading from every workbook and scoring snapshots
  (#16, #40 *(open)*).
- Pinned analysis environment, `requirements-analysis.txt` (#17, #42 *(open)*).
- Permanent log of each live pork feed signal (#18, #43 *(open)*).
- `scripts/feedback_summary.py` and an anonymous suggested-swaps counter
  (#19, #44 *(open)*).

### Changed
- Food names are resolved conservatively: exact IDs and high-confidence names
  only; ambiguous or unknown inputs return "did you mean" suggestions instead
  of scoring a different food ("whole milk" no longer matches yoghurt)
  (#3, #27).
- Missing retailer prices are `null` with `price_available: false`, never
  treated as free; nine foods with a 0 at Aldi now fall back to their ASDA
  price, which changes those nine cost scores (approved) (#4, #29).
- CORS: wildcard replaced by an allowlist from `CORS_ALLOWED_ORIGINS`, empty by
  default (#8, #34 *(open)*).
- `scripts/refresh_feed.sh` opens a PR instead of pushing to `main`
  (#15, #39 *(open)*).

### Fixed
- Telemetry counts 5xx responses and crashes, and logs its own failures
  (#10, #35 *(open)*).

### Security
- Request size limits: basket items, string lengths, feedback payload, body
  size (#7, #32 *(open)*); telemetry IDs restricted to the food ID format
  (#9, #33 *(open)*).

## [0.3.6] - 2026-11-10

Baseline before the external review: three-stage optimiser (behavioural
realism filter, Supply Pressure Index, Pareto ranking), feed-cost signal for
pork with stale-data flag, app copy and layout fixes, privacy policy.
