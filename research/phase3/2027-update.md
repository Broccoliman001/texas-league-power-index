# 2027 season update — implementation

- Recent Power: 60% run differential/game, 30% winning percentage, 10% OWP.
  The other views retain 50/25/25 and their original per-view model signatures.
- Keep the 18-full + 12-fading Recent window and existing display smoothing.
- Matchups use 50% Overall raw Power + 50% Recent raw Power, standardized per
  view and shrunk by games/(games+15). The calibrated intercept is
  0.06305018673436173 and slope is 0.1783012232700975. See
  research/phase3/calibration-2027.json for chronological test results.
- Opening Day may publish neutral ratings with zero completed games if all ten
  official team standings and the scheduled half are available. Before Opening
  Day, preserve the previous season. Incomplete data must not become false 0%
  or completed forecasts.
- The first-half simulator uses only remaining first-half games, not the full
  season, and includes all five clubs per division until the berth is secured.
  The second-half race excludes the already-qualified first-half champion.
  First-half odds are first-berth odds, not ultimate playoff qualification.
- The published 2027 Texas League schedule lists April 2 opening day,
  June 20 first-half end, and September 12 regular-season end. The second half
  begins June 22. Source: https://www.mlb.com/milb/tulsa/news/drillers-announce-2027-schedule
  Future years request league-specific calendar metadata; missing boundaries
  disable first-half simulation rather than guessing.
- Tiebreakers use head-to-head in the active half and then overall last 20,
  last 21 and so on, per the 2026 MiLB rules. Confirm any 2027 rule revisions:
  https://www.mlb.com/milb/events/playoffs/procedures
- The frozen scripts/model_2026.py retains original historical math; replay
  and backtesting no longer depend on mutable live production weights.
- Game-level calibration is supported by historical tests; berth-level
  calibration is still provisional. The data feed may change, especially
  for makeup games crossing the half boundary. Live Opening Day behavior
  requires confirmation. Historical interactive visualizations remain Phase 5.
