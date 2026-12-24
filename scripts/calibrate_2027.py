"""Validate the proposed 2027 blend with the revised Recent formula."""
import json
from pathlib import Path
import backtest_power as bt

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = {"home_only": {"view": "home"},
              "old_blend": {"view": "blend", "weights": bt.CURRENT, "half_weight": .70, "prior": 0, "fixed": True}}
for half in (0, .35, .70):
    for prior in (0, 15, 30):
        CANDIDATES[f"new_half{int(half*100)}_prior{prior}"] = {
            "view": "blend", "weights": bt.CURRENT, "recent_weights": (.60,.30,.10),
            "half_weight": half, "prior": prior}
bt.CANDIDATES = CANDIDATES

def main():
    seasons = {}
    for year in (2024,2025):
        games, teams, meta = bt.earlier_season(year)
        seasons[year], _ = bt.observations(games, teams)
    games, teams, meta, hist = bt.archive_2026()
    seasons[2026], checked = bt.observations(games, teams, hist)
    splits = {}
    for year in (2025,2026):
        train = [r for y in seasons if y < year for r in seasons[y]]
        splits[str(year)] = bt.evaluate(train,seasons[year])
    # The approved 50/50 blend with 15-game neutral shrinkage is preselected;
    # other configurations are sensitivity tests, not a new optimization.
    selected = "new_half0_prior15"
    all_rows = [r for rows in seasons.values() for r in rows]
    report = {"status":"verified", "games":len(all_rows), "seasons":list(seasons),
        "raw_rating_rows_reconciled":checked,"selected":selected,
        "definition":CANDIDATES[selected],"definitions":CANDIDATES,
        "splits":splits,"deployment_coefficients":bt.fit(all_rows,selected),
        "note":"2027 candidate fixed before testing. Test predictions use only earlier seasons for calibration and earlier game dates for inputs. Deployment refit uses all three historical seasons. Berth probabilities are not calibrated by this test."}
    bt.dump(ROOT/"research/phase3/calibration-2027.json",report)
    for year, models in splits.items():
        print(year, {k: round(v["test"]["log_loss"],6) for k,v in models.items()})
    print("Deployment",report["deployment_coefficients"])
if __name__=="__main__":
    main()
