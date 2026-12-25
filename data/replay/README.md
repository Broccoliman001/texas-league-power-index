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

## Season Review (Phase 5)

The dashboard links to `history.html?season=2026`. The review reads the
verified replay directly, using its own season's model signature rather than
the current production formula. `index.json` lists verified seasons available
to the frontend. No replay data or original archive snapshot is rewritten by
the review.

- The league/North/South controls filter a single league-normalized Recent
  chart (no division-specific recalculation).
- The peak is the highest displayed rating on observed game days with at
  least the model's full-weight game threshold (18 for 2026); ties use the
  earliest day. Early observations are dashed and zero-game values omitted.
- Team analysis compares independently normalized Overall and Recent trends
  and shows the selected day's weighted Recent statistics and model component
  scores, not a causal decomposition of the change.
- Calendar spacing uses recorded game-day dates; no off-day values or past
  playoff probabilities are fabricated.

Run `node --test scripts/test_history_review.js` for checksum, archive binding,
game-day and peak tests. The **Validate historical season review** workflow
also checks desktop/mobile behavior using Playwright and uploads screenshots.

For future seasons, generate and verify a season-versioned replay with the
appropriate frozen model, then add its year to `index.json`. The review page
does not assume that the 2026 formula applies to subsequent seasons.
