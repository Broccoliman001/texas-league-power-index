# Model methodology and validation

[Dashboard](https://broccoliman001.github.io/texas-league-power-index/) · [Repository overview](../README.md) · [Operations guide](operations.md)

## Two distinct models

The Power Index is a descriptive, relative measure of observed team performance. Forecast strength converts selected raw rating signals into a comparative strength for estimating future game probabilities. A Power score of 70 is **not** a 70% win probability. Forecast estimates do not feed back into Power scores.

## Power ratings — 2027 production model

Four views use the same scoring structure, but different game sets and (for Recent) different weights. Each view is normalized independently across all ten clubs.

| Component | Overall / First Half / Second Half | Recent |
| --- | ---: | ---: |
| Run differential per game | 50% | 60% |
| Actual win percentage | 25% | 30% |
| Opponent winning percentage (OWP) | 25% | 10% |

Run differential and winning percentage are min–max normalized to 0–100 within the view. Identical values map to 50. OWP uses the fixed .450–.550 bounds (clamped), so .500 maps to 50. It excludes an opponent's head-to-head games against the evaluated club before calculating that opponent's win percentage. Opponents are weighted by the frequency (or Recent game weight) with which they were faced. If there is no independent record for an opponent, use .500.

Recent weights a team's games in reverse chronological order, from newest rank 1:

- Ranks 1–18: weight 1.
- Ranks 19–30: weight `(31 - rank) / 13`.
- Rank 31 onward: weight 0.

The weight enters the component inputs, not just the rating: wins, runs for and against, run differential per game, and OWP. The displayed literal win–loss record is not a weighted fractional game count.

### Display stability

The weighted components form a raw score. On a changed input fingerprint, the season and half views blend 75% previous uncompressed smoothed state and 25% new raw score; a new/incompatible view begins at its raw score. Recent uses raw scores without extra smoothing.

Display compression is applied once: `50 + 0.75 × (smoothed score - 50)`. The uncompressed state is retained so compression is not recursively reapplied. If underlying inputs have not changed, ratings do not drift on an off day or rerun. Weekly trends compare like-for-like model versions against Monday's snapshot, or the first available snapshot of that week.

The archived 2026 Season Review uses its own original 50/25/25 Recent model. It is intentionally not recalculated using 2027 weights.

## Matchup probabilities — 2027 calibrated v1

1. Independently standardize the raw Overall and Recent scores across the league into z-scores, treating a view with no variance as neutral.
2. Blend them equally.
3. Multiply the blended z-score by `n / (n + 15)`, where `n` is the club's completed overall games. This avoids overconfidence early in the season.
4. Convert the difference in the two shrunk z-scores to a home-win probability using a logistic model:

   ```text
   p(home win) = 1 / (1 + exp(-(0.0630501867 + 0.1783012233 × (z_home - z_away))))
   p(away win) = 1 - p(home win)
   ```

   Probabilities are bounded to .001–.999. The displayed forecast strength is `50 + 15 × shrunk_z` and is not itself a probability.

On Opening Day, no current-season games exist. Every team's forecast strength is 50; the historically fitted home intercept implies 51.58% home win and 48.42% away win. The current-season empirical home-win rate is reported for context but does not replace that fitted intercept.

| Completed games | Share of observed strength retained |
| ---: | ---: |
| 1 | 6.25% |
| 6 | 28.57% |
| 15 | 50.00% |
| 30 | 66.67% |
| 60 | 80.00% |

### From game odds to playoff odds

The simulator samples the remaining **active-half** schedule, 100,000 times when games remain. Each simulation determines the eligible division representative using official records, qualification status and implemented tiebreak procedures. It uses a seed derived from a fingerprint of the relevant inputs, so unchanged inputs reuse the same result.

First-half odds concern the first-half berth, not the chance of eventually qualifying in either half. In the second half the first-half champion is already qualified; the simulator estimates the other eligible berth rather than awarding the same club a second berth. Official clinch markers override rank-based assumptions. Unverified schedules or qualification states can cause odds to be withheld.

## Historical predictive evaluation

Primary endpoint: log loss, which rewards assigning higher probability to the observed outcome and penalizes overconfident incorrect forecasts. Secondary endpoints: Brier score (mean squared probability error), binary winner accuracy, calibration bins, and approximate weekly matchup-block results.

For a home-win outcome `y` (0 or 1) and forecast `p`:

- Log loss: mean of `-[y ln(p) + (1-y) ln(1-p)]`.
- Brier score: mean of `(p-y)^2`.
- Accuracy: share of games in which the forecast favorite wins.

The fixed 50/50 baseline has log loss `ln(2) ≈ 0.693147` and Brier score .25; independently guessing winners has expected 50% accuracy. The home-only baseline fits home advantage on the earlier training seasons. Results below are from the [committed calibration report](../research/phase3/calibration-2027.json).

| Held-out season | Candidate | Log loss ↓ | Brier ↓ | Winner accuracy ↑ |
| --- | --- | ---: | ---: | ---: |
| 2025 (688 games) | Home-only baseline | 0.692133 | 0.249493 | 52.33% |
| 2025 | Legacy blend | 0.697035 | 0.251789 | 53.71% |
| 2025 | Revised blend | **0.688059** | **0.247482** | 52.91% |
| 2026 (686 games) | Home-only baseline | 0.693264 | 0.250058 | 50.87% |
| 2026 | Legacy blend | 0.692133 | 0.249386 | 52.19% |
| 2026 | Revised blend | **0.686747** | **0.246818** | **53.06%** |

Train on 2024 for the 2025 test and 2024–2025 for the 2026 test. Games from the prediction date are withheld together (including doubleheaders); the final deployment coefficients are refit on 2,060 games across 2024–2026. The selected 15-game shrinkage blend was specified before the calibration tests; sensitivity tests do not establish superiority across future seasons.

The revised 2026 test log loss is about 0.92% lower than the theoretical coin-flip log loss. This is a **relative reduction in the probability scoring metric**, not a 0.92-percentage-point change in winner accuracy. A reasonable aspirational 2027 target is at least 55% winner accuracy and log loss below .685, with calibration and comparison to the home-only baseline tracked as separate metrics. These are project goals, not published Double-A standards or guaranteed results.

## Limits and responsible interpretation

- Minor league rosters and player assignments change rapidly. The model does not include probable pitchers, lineups, injuries, individual talent, or player movement.
- Power is measured relative to a particular view; ranks and scores may change because the other teams change. Component values are descriptive inputs rather than causal attribution.
- Historical replay uses a final official schedule, not an as-of-time feed. Unrecorded delays, suspended games, scoring corrections, and intraday timing cannot all be reconstructed. Training/test separation reduces leakage but does not make historical data equivalent to a genuinely prospective evaluation.
- Historical game-level probability validation does not validate simulated berth probabilities or prove that one candidate is universally best. A 2027 out-of-sample season is still needed.
- Prior snapshots and season-specific model signatures are preserved; the retrospective review is not a claim to reproduce every rating originally published during the season.

### Further evidence

- [Historical predictive validation and candidate tables](../research/phase3/README.md)
- [2027 model release notes](../research/phase3/2027-update.md)
- [Calibration coefficients and held-out metrics](../research/phase3/calibration-2027.json)
- [2026 replay manifest and endpoint checks](../data/replay/2026/manifest.json)
- [Production implementation](../scripts/update_standings.py)
