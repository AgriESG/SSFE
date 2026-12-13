# Contributing to AgriESG

## Ground rules

- **Do not change** scoring logic, engine weights (supply stability: 0.15 base;
  0.1765 at default preferences; 0.12 to 0.27 across preferences), the frozen backtest workbooks, or
  anything in `backend/data/validation` without explicit approval from the
  maintainer. If a fix seems to need one of these, stop and ask on the issue.
- Every change starts from an issue and lands through a pull request. `main` is
  protected: a PR and a passing `backend-lint-and-test` check are required.
- Commit messages and PR descriptions carry no AI attribution lines
  (no `Co-Authored-By` or "Generated with" trailers).

## Workflow

1. **Issue first.** Describe the problem and what "done" means.
2. **Branch** from `main`: `fix/<issue>-short-name`, `feat/...`, `docs/...`,
   `test/...`, `chore/...`, or `data/feed-prices-<date>` for data refreshes.
3. **Small, focused commits** with a clear subject line and a body explaining
   why. Reference the issue (`Refs #N`).
4. **Pull request** whose description starts with `Fixes #N`, says what changed,
   what did not, and how it was tested.
5. **CI must pass.** `backend-lint-and-test` (ruff + pytest, Python 3.11) is
   required. `analysis-backtest-reproduces` confirms the frozen backtest.
6. **Review and approval** by the maintainer, then merge with a merge commit
   and delete the branch.

**Stacked PRs** (a branch built on another open branch): before merging the
lower PR and deleting its branch, retarget the PR above it to `main`
(`gh pr edit <n> --base main`). GitHub closes a PR whose base branch is deleted.

## Local setup

Keep the repository **outside iCloud-synced folders** (Desktop, Documents).
iCloud locks and evicts files that git is writing, which corrupts operations.
`~/Developer/SSFE` works well.

```bash
git clone https://github.com/AgriESG/SSFE.git ~/Developer/SSFE
cd ~/Developer/SSFE/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/pytest
```

Run the API locally: `.venv/bin/uvicorn api.main:app --reload`, then open
`http://127.0.0.1:8000/docs`.

## Tests

- `backend/tests/` runs in a few seconds.
- **Scoring snapshots** (`tests/test_scoring_snapshots.py`) fail on any change
  in food scores, supply pressure, the feed-cost calculation or chosen swaps.
  If a change is intended and approved, regenerate and review the diff:
  `UPDATE_SNAPSHOTS=1 .venv/bin/pytest tests/test_scoring_snapshots.py`
- **Cost scores** are also pinned in `tests/fixtures/cost_scores_v036.json`.
- **Frozen backtest**: `scripts/check_backtest.py` with the environment in
  `backend/requirements-analysis.txt` (Python ≥ 3.12). It must reproduce
  r = 0.381, p = 0.012, n = 43 at 20 weeks.

## Weekly feed price refresh

AHDB publishes on Mondays. Export the file from the feed ingredient prices
dashboard, then:

```bash
scripts/refresh_feed.sh ~/Downloads/<file>.xlsx
```

It validates the file with the API's own loader, logs the signal to
`backend/data/signals/pork_feed_signal_log.csv`, and opens a PR. Merging it
deploys. Automated download is not permitted by AHDB's terms without written
permission (see issue #14).

## App releases (iOS)

1. Bump the build number in `frontend/pubspec.yaml` (`version: x.y.z+N`).
2. `cd frontend && flutter build ipa --release`
3. Upload `build/ios/ipa/*.ipa` with Transporter, then add the build to the
   TestFlight external group.

## Releases

Record changes under **Unreleased** in `CHANGELOG.md` as PRs merge. To release,
move them under a new version heading, update the API `version` in
`backend/api/main.py`, merge, then tag `main`: `git tag -a vX.Y.Z -m "..." && git push origin vX.Y.Z`.
