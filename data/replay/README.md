# Historical reconstruction

Phase 2 creates a separate, compact 2026 replay under `data/replay/2026/`.
It does not change the archive or the live Power formula.

- `games.json`: deduplicated final regular-season game ledger, with official
  game date, available date, score, teams, and half.
- `history.json`: daily Overall / First Half / Second Half / Recent rows,
  including full-precision raw and smoothed scores, ranking, record, run
  totals, weighted Recent stats, and normalized rating components.
- `manifest.json`: source, checksums, model signatures, endpoint reconciliation,
  date range, and limitations.

Run `python scripts/test_replay_season.py`, then
`python scripts/replay_season.py 2026` from the repository root.
The **Reconstruct 2026 regular season** GitHub Action also runs the tests,
retrieves the schedule and commits output only if all endpoint checks pass.
It can be manually rerun if necessary.

The replay uses the actual current archived model, not a separate approximate
formula. The final game and input fingerprints, records, runs and raw Power
must match every archived view. Recent displayed Power must match exactly.
Smoothed views can end differently because the original model evolved over
the year. For predictive validation use strictly earlier dates; same-day
doubleheaders are a single information batch. Historical final schedule data
cannot guarantee perfect knowledge of delayed completions or corrections.
No postseason results or historical playoff probabilities are reconstructed.
