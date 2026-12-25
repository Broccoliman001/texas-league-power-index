# Operations, data and reproducibility

[Repository overview](../README.md) · [Model methodology and validation](model-and-validation.md)

## Automated lifecycle

The [daily workflow](../.github/workflows/update-standings.yml) is scheduled for 05:30 UTC (11:30 p.m. CST or 12:30 a.m. CDT in the league's time zone) and can also run on demand. Workflow concurrency prevents multiple scheduled jobs from modifying data at the same time.

1. Check out the repository, install Python dependencies, and run archive and quick model safeguards.
2. Archive any verified completed season before a rollover can overwrite its live state.
3. Fetch official Texas League standings/results/schedule via MLB StatsAPI (sportId=12, leagueId=109), reconcile records, scores, game identities and split-season calendar, and build the four Power views.
4. Publish standings, a daily snapshot, exact rating model source and source SHA-256. Calculate active-half playoff odds only when their inputs validate.
5. Commit those outputs first. A separate replay step then verifies existing reviews and reconstructs any archived year that is missing its review. Commit newly verified review files and the catalog.

During the offseason, the completed season remains available in Archive and Season Review. The current dashboard uses a read-only next-season preview after archival: neutral 50.0 ratings, 0–0 records, unassigned ranks and percentages, and no forecasts or previous results. Confirmed 2027 team names and Opening Day are reflected in the preview; for later seasons without confirmed setup, the latest club list is explicitly provisional. No generated data is changed. The real season starts only once its official opening-day data is valid and published; the browser then replaces placeholders with the official data, including valid opening-day forecasts. Old ratings, smoothing and trend state do not carry forward. The first-half view freezes at the official split boundary. Stable franchise IDs preserve team identity through name changes while archived views retain historical labels.

### Archived versus reconstructed data

| Location | Meaning |
| --- | --- |
| `data/standings.json` | Latest published dashboard snapshot, with season and model metadata |
| `data/history/YYYY-MM-DD.json` | Original daily publications while a season is active |
| `data/model_source.py` | Exact source associated with new live snapshots (2027 onward) |
| `data/archive/index.json` | Completed-season catalog used by the dashboard |
| `data/archive/<year>/manifest.json` | Source commit, snapshot references, completeness and provenance |
| `data/archive/<year>/standings.json` | Immutable archived final dashboard snapshot |
| `data/archive/<year>/model.py` | Exact archived model source for future archived seasons; the 2026 legacy model is in scripts/model_2026.py |
| `data/replay/index.json` | Verified season-review catalog |
| `data/replay/<year>/games.json` | Deduplicated completed regular-season game ledger |
| `data/replay/<year>/history.json` | Reconstructed date-by-date Power views and inputs |
| `data/replay/<year>/manifest.json` | Replay model signatures, SHA-256 checksums, endpoint reconciliation and limitations |

For 2026, 219 original daily snapshots dated May 19 through December 24 are preserved by the Git-native archive rather than duplicated in the active working tree. The separate verified replay spans April 2 through September 13 (686 completed games, 140 game days). For newer seasons, exact rating model source bytes are frozen at archival. See [historical reconstruction details](../data/replay/README.md).

## Key live JSON fields

The browser renders the published dataset rather than calculating its own forecast. These are useful entry points for inspecting the data; the full schema is defined by the updater and can differ in older archives.

| Field | Interpretation |
| --- | --- |
| `season`, `last_updated`, `model_version` | Dataset identity and update time |
| `season_state` | Active half and completion state |
| `views.<view>.teams` | Team IDs, records, run totals, OWP, component scores, power and rank |
| `views.<view>.game_fingerprint`, `views.<view>.input_fingerprint` | Deterministic identifiers for the input game set and rating inputs |
| `power_formula`, `power_smoothing`, `power_compression`, `recent_window` | Rating rules used by this dataset, including season-specific Recent weights |
| `playoff_races`, `first_half_winners` | Eligible/clinched clubs and official qualification state |
| `playoff_forecast` | Model/version and status, simulations, per-team estimates, remaining game probabilities, calibration metadata |
| `validation` | Consistency checks and warnings; these should not be ignored |

A missing or unavailable forecast is not a 0% chance. A 0% forecast for an already-clinched first-half champion to take the *other* berth is likewise not a 0% chance of being in the playoffs.

## Local checks (no live-data publication)

Use a clean Git checkout and Python 3.12; Node.js 22 is used by CI. Install requirements from the repository root.

```bash
python -m pip install -r requirements.txt
python scripts/test_archive_completed_season.py
python scripts/test_replay_season.py
python scripts/test_backtest_power.py
python scripts/test_2027_update.py
python scripts/test_annual_reviews.py
python scripts/test_season_lifecycle.py
node --test scripts/test_history_review.js scripts/test_dashboard_state.js
```

The lifecycle suite runs the real updater against an isolated synthetic StatsAPI feed and a test clock, covering a full 690-game, two-half regular season, rainouts, schedule changes and doubleheaders, score corrections, API failures, clinches/ties, no-op updates, archive/replay integrity and neutral rollover. It is not a replay of actual future 2027 scores.

For desktop and mobile browser integration tests:

```bash
python -m pip install playwright
python -m playwright install chromium
python scripts/test_history_browser.py
```

Browser test screenshots are placed under review-screenshots/. The committed documentation screenshots are cropped from the verified desktop and mobile browser artifacts of the 2026 Season Review, not fabricated charts.

### Reproduce research

The [Phase 3 report](../research/phase3/README.md) summarizes the candidate tests, and the [calibration JSON](../research/phase3/calibration-2027.json) records the final numerical evaluation. The research scripts may request historical official schedule and standings data and rewrite their research output, so run in a separate working copy when a reproducibility comparison is desired:

```bash
python scripts/backtest_power.py
python scripts/calibrate_2027.py
```

Compare the resulting metrics, candidate definitions and source metadata to the committed reports. The sports data provider can retrospectively correct its feed, so an exact historical rerun is not guaranteed to use identical input bytes.

## Maintenance and troubleshooting

| Symptom | Action |
| --- | --- |
| Latest timestamp stops advancing in season | Inspect the most recent [Update standings data workflow](https://github.com/Broccoliman001/texas-league-power-index/actions/workflows/update-standings.yml) run and data validation warnings. Fix the cause before manually dispatching another run. |
| Forecast unavailable, but rankings still visible | Check official division/half standings, calendar, schedule completeness and clinch markers. Do not replace missing estimates with arbitrary zero or 50% values. |
| Missing historical review after season end | Confirm archive manifest and standings are complete, then check the Generate verified season reviews step; the daily workflow retries. |
| Season does not roll over | Confirm official opening day, ten distinct clubs and the complete scheduled half; the prior season must be archived. |
| Suspected data inconsistency | Check game/result fingerprints, official totals, and validation warnings. Preserve the last valid committed dataset rather than editing generated data by hand. |

Routine operation uses the scheduled GitHub Action, not manual script uploads. Manual production updater/archival/replay commands can write repository data; use only on a clean checkout after reviewing the current season state. Existing completed archives and reviews are immutable. For an incompatible future schema, revise and validate the pipeline rather than bypassing checksum or completeness checks.

## Prospective validation plan

- Track actual pregame probabilities from the published schedule forecasts before outcomes are known. Preserve the model version, game ID, forecast date and home/away assignment.
- Match one pregame prediction per completed game; avoid same-day result leakage. Define eligibility and missing forecasts before scoring.
- Compare log loss, Brier score, accuracy and calibration to a 50/50 baseline and home-only baseline. Inspect confidence ranges and sample sizes; use temporal/series-aware uncertainty where possible.
- Evaluate berth forecasts separately at fixed dates before official clinches and across seasons. Do not treat a good game-level log loss as proof of calibrated berth odds.

This is the next live-season evaluation objective. It does not imply that a separate prospective scoring pipeline is already implemented.
