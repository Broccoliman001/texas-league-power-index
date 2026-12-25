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
The manually dispatched **Reconstruct 2026 regular season** GitHub Action also runs the tests,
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

## Automated yearly publication (Phase 7)

The daily updater saves the exact Python source responsible for the live
standings in `data/model_source.py` and binds its SHA-256 to the snapshot.
At regular-season archival (October 1 or later), the existing archive
safeguards freeze those committed bytes as `data/archive/<year>/model.py`
and bind them to the final standings and archive manifest. This is independent
of the currently checked-out live model.

After committing the daily standings/archive, the Update standings data
workflow runs `python scripts/replay_season.py --pending`. It verifies all
existing replay files and their archived standings, then reconstructs any
missing reviews listed in the archive catalog from the archived model and
official completed game ledger. No review is generated before the season is
archived. A year enters the review catalog only after every game/input
fingerprint, final record/run total, raw rating and unsmoothed Recent display
rating reconciles. The workflow commits only the verified review files and
updated catalog. Existing replay directories are never rewritten.

The website automatically lists new verified years, including the team names
recorded in each season. No HTML edit or manual publication is necessary.
Temporary API or validation failures leave the published standings and
existing reviews intact; the next daily run retries pending review generation.
For errors, inspect the failed workflow log or manually dispatch the daily
workflow. Incompatible future model schemas or mismatched archive/model
provenance intentionally fail closed and require review.

The frozen 2026 artifacts retain their original model and bytes. Future replays
use the final season model consistently across all dates, not an exact
reproduction of every intraday published rating. The actual snapshot archive
remains separate. No historical playoff probabilities are reconstructed.
