# Texas League Power Index

An independent, automated analytics dashboard for the ten clubs in the Double-A Texas League. It looks beyond wins and losses to measure team performance, track changes in form, and estimate the race for each division's split-season playoff berths.

**[Open the live dashboard](https://broccoliman001.github.io/texas-league-power-index/)** · [Explore the 2026 Season Review](https://broccoliman001.github.io/texas-league-power-index/history.html?season=2026) · [View final 2026 rankings](https://broccoliman001.github.io/texas-league-power-index/?season=2026)

## The analytical problem

A standings table tells us who has won; it does not necessarily tell us who is playing the best baseball right now. Run differential, quality of opposition, and recent form add useful context. In a developmental league, roster changes make it especially important to distinguish long-term results from current performance and to communicate uncertainty in forecasts.

The project turns official baseball data into a transparent, repeatable analytical process: ingest and reconcile results, calculate four rating views, estimate future matchups, and present the results in a responsive dashboard. The full season lifecycle is automated, from opening-day neutral ratings through archival and historical review.

## Explore a season

The interactive review reconstructs the 2026 regular season using **686 completed games across 140 game days**. It preserves the published archive and replays the historical model consistently rather than mixing different formula versions.

[![2026 Season Review: league-wide Recent Power chart, date selector and coverage](docs/images/season-review-desktop.jpg)](https://broccoliman001.github.io/texas-league-power-index/history.html?season=2026)

*The 2026 Season Review, captured from automated browser validation of the historical dataset. [Mobile preview](docs/images/season-review-mobile.jpg).*

For example, Frisco reached a Recent Power score of **86.0 on June 26**, ranked first in the league, and finished at **39.4** (seventh). The historical view makes that change in form visible and lets the reader inspect the weighted inputs on any observed game day. This is a retrospective descriptive result, not a pregame probability.

## What the dashboard provides

- **Power rankings:** Overall, First Half, Second Half, and Recent views, with normalized rating components, expected records, and weekly changes.
- **Current form:** An 18-game full-weight core followed by a 12-game linear fade, reducing the influence of older results without an abrupt cutoff.
- **Playoff races:** Schedule-based, 100,000-trial Monte Carlo simulations using calibrated matchup probabilities and official split-season qualification rules.
- **Season Review:** Interactive league, division, and team trends, peak-form snapshots, and archived model provenance.
- **Data integrity:** Reconciliation with official game and standings totals, stable team identifiers, deterministic forecast reuse, and safeguards against incomplete or contradictory feeds.

## Model performance

The 2027 game probability model was calibrated with 2,060 regular-season games from 2024–2026. Historical tests fit coefficients using earlier seasons and calculate inputs from completed earlier game dates; they do not use the games being predicted.

| Held-out season | Test games | Home-only log loss | Legacy model log loss | Revised model log loss | Revised accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025 | 688 | 0.69213 | 0.69703 | **0.68806** | 52.91% |
| 2026 | 686 | 0.69326 | 0.69213 | **0.68675** | 53.06% |

Lower log loss is better; predicting 50% for every game scores approximately 0.69315. The revised model improves log loss over both baselines in both held-out seasons, but does not have the highest raw accuracy in every season. This is evidence of a modest historical advantage, not a guarantee of future performance.

The candidate was selected before the calibration test; other candidate comparisons are exploratory. The final deployment fit uses all three historical seasons, so **prospective 2027 validation and berth-level calibration remain outstanding**.

[Model methodology and validation](docs/model-and-validation.md) · [Historical research](research/phase3/README.md) · [Machine-readable calibration report](research/phase3/calibration-2027.json)

## Architecture

```mermaid
flowchart TD
    A["Official MLB StatsAPI: standings, schedule, results"] --> B["Python: ingest, reconcile, rate, forecast"]
    B --> C["Daily JSON snapshot"]
    C --> D["GitHub Pages: responsive HTML / CSS / JavaScript"]
    C --> E["Immutable completed-season archive: model source + provenance"]
    E --> F["Verified historical replay: daily rating trends"]
    F --> D
    G["GitHub Actions: scheduled execution + tests"] --> B
    G --> E
    G --> F
```

The Python pipeline publishes static JSON; the browser reads those files without a dedicated application server or database. GitHub Actions refreshes the dashboard daily, and completed seasons receive a verified historical review automatically when the archive and game ledger reconcile.

## Run or inspect the project

Clone the repository, install the Python dependency, and serve the checked-in data locally:

```bash
git clone https://github.com/Broccoliman001/texas-league-power-index.git
cd texas-league-power-index
python -m pip install -r requirements.txt
python -m http.server 8000
```

Open `http://localhost:8000/` or `http://localhost:8000/history.html?season=2026`. This is read-only and does not call the data provider.

| Location | Purpose |
| --- | --- |
| [`scripts/update_standings.py`](scripts/update_standings.py) | Official data ingestion, ratings, forecast and snapshot publication |
| [`scripts/archive_completed_season.py`](scripts/archive_completed_season.py) | Lossless archival and model-source preservation |
| [`scripts/replay_season.py`](scripts/replay_season.py) | Verified year-by-year historical reconstruction |
| [`scripts/backtest_power.py`](scripts/backtest_power.py), [`scripts/calibrate_2027.py`](scripts/calibrate_2027.py) | Chronological evaluation and forecast probability calibration |
| [`index.html`](index.html), [`history.html`](history.html), [`history.js`](history.js) | Dashboard and interactive historical review |
| [`data/`](data/) | Published JSON, archived standings and replay files |
| [`.github/workflows/`](.github/workflows/) | Scheduled data publication and automated validation |

See the [operations and reproducibility guide](docs/operations.md) for test commands, dataset fields, the annual archive process, and failure recovery.

## Scope

This is an independent personal data analytics project, not affiliated with MLB, MiLB, the Texas League, or its clubs. The model uses team-level regular-season data, not player, lineup or starting-pitcher projections. Forecasts are estimates, and no historical playoff odds or postseason championship results are fabricated. The site distinguishes descriptive Power ratings from estimated probabilities.

Official data: [MLB StatsAPI](https://statsapi.mlb.com/) and [MiLB playoff procedures](https://www.mlb.com/milb/events/playoffs/procedures).
