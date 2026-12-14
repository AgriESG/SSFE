# Changelog

All notable changes to AgriESG. Format based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow the
API version reported at `/`.

## [Unreleased]

### Added
- Swaps respect diet type, allergies (UK 14 major allergens) and dislikes.
  Diet and allergen tags for every food in
  `data/reference/food_dietary_tags.csv`; `items_without_suitable_swap` and
  `dietary_restrictions_applied` in `/optimise-basket`; unknown values return
  422 (#64).
- App (build 12): "No swap fits your diet and allergies" for items with no
  suitable swap; a note wherever allergies are set to always check product
  labels; the Beans dislike relabelled "Beans (kidney, baked, etc.)" (#64).

### Changed
### Fixed
- A non-string `budget_preference`, `sustainability_priority` or
  `nutrition_goal` in `user_preferences` returns 422 naming the field, instead
  of a 500 (lists, objects) or a silent default (numbers, booleans, null) (#56).

### Fixed
- Swaps involving a food with no retailer price no longer rank on its
  placeholder cost score (50, about £9.51/kg). Cost is left out of that pair's
  comparison, the other weights are renormalised, the rationale says "Price
  unavailable, so cost was not compared." and the new `cost_compared` field is
  `false`. 21 of 364 checked top swaps change (#58).

### Removed
- App: the Low Carb and High Fibre nutrition goals, which ranked exactly like
  Balanced. Saved values load as Balanced; the API still accepts both from
  older builds. iOS build 12 (#55).

## [0.3.7] - 2026-12-09

Changes from the external technical review.

### Added
- CI on every pull request: ruff lint and pytest (#1, #25), and a check that
  the frozen backtest still reproduces r=0.381, p=0.012, n=43 (#17, #42).
- `docs/decisions/` with an ADR template (#2, #26).
- Response models for every endpoint, so Swagger shows complete schemas
  (#5, #30); 400, 404 and 422 responses documented (#6, #31).
- `/ready` readiness check with data freshness, separate from `/health`
  (#12, #37).
- Structured request logs with request id and latency (#11, #36).
- Uptime monitoring guide and `scripts/latency_report.py` for p95 latency
  (#13, #38).
- Test suite: data loading from every workbook and scoring snapshots
  (#16, #40).
- Pinned analysis environment, `requirements-analysis.txt` (#17, #42).
- Permanent log of each live pork feed signal, backfilled to July 2026
  (#18, #43).
- `scripts/feedback_summary.py` and an anonymous suggested-swaps counter
  (#19, #44).
- CONTRIBUTING.md and this changelog (#20, #45).

### Changed
- Food names are resolved conservatively: exact IDs and high-confidence names
  only; ambiguous or unknown inputs return "did you mean" suggestions instead
  of scoring a different food ("whole milk" no longer matches yoghurt)
  (#3, #27).
- Missing retailer prices are `null` with `price_available: false`, never
  treated as free. Nine foods with a 0 at Aldi now fall back to their ASDA
  price, which changes those nine cost scores (approved) (#4, #29).
- The app's `highProtein` nutrition goal now reaches the optimiser; `lowCarb`
  and `highFibre` deliberately rank as balanced (#41, #47).
- CORS: wildcard replaced by an allowlist from `CORS_ALLOWED_ORIGINS`, empty by
  default (#8, #34).
- `scripts/refresh_feed.sh` opens a PR instead of pushing to `main`, and logs
  the signal (#15, #39).
- `.gitignore` repaired and extended; build output, caches and editor files
  are no longer tracked (#21, #48).

### Fixed
- Telemetry counts 5xx responses and crashes, logs its own failures, and is
  safe to call from sync endpoints (#10, #35, #44).
- `filter_by_realism(threshold=...)` now honours its argument; unused imports
  and variables removed, so all backend files are linted (#24, #46).

### Security
- Request size limits: basket items, string lengths, feedback payload, body
  size (#7, #32); telemetry IDs restricted to the food ID format (#9, #33).
- Audit of all commits found no secrets, keys, tokens or personal data (#21).

### Deferred
- Automated AHDB feed price refresh: AHDB's terms require written permission
  for automated access and republication; postponed until before full launch
  (#14).

## [0.3.6] - 2026-11-10

Baseline before the external review: three-stage optimiser (behavioural
realism filter, Supply Pressure Index, Pareto ranking), feed-cost signal for
pork with stale-data flag, app copy and layout fixes, privacy policy.
