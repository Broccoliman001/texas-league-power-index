"""2027 update regression tests; --quick excludes full ledger parity."""
import json
import math
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import update_standings as live
import model_2026 as old
import backtest_power as bt
import replay_season as replay

ROOT = Path(__file__).resolve().parents[1]
QUICK = "--quick" in sys.argv
if QUICK:
    sys.argv.remove("--quick")
TEAMS = {tid: {"team_id": tid, "team": f"Team {tid}",
               "division": "North" if tid <= 5 else "South",
               "division_name": "North" if tid <= 5 else "South"}
         for tid in range(1, 11)}


def records(games=0):
    return {tid: {**team, "wins": games//2, "losses": games-games//2,
                  "games": games, "pct_num": .5 if games else 0.0,
                  "pct": ".500" if games else ".000",
                  "record": f"{games//2}-{games-games//2}", "runs_scored": 0,
                  "runs_allowed": 0, "division_rank_num": tid,
                  "officially_clinched": False, "raw": {}}
            for tid, team in TEAMS.items()}


def fixture_games(day, rounds=69):
    return [{"game_pk": 1000*r+i, "game_date": day, "game_number": 1,
             "away_team_id": i+1 if r%2 else i+6,
             "home_team_id": i+6 if r%2 else i+1, "status": "Scheduled"}
            for r in range(rounds) for i in range(5)]


def build_views(prefix, teams):
    history = replay.select_views(prefix, set(teams))
    result = {}
    for key, games in history.items():
        rows = live.build_base_view_teams(key, teams, {}, games)
        fp = live.build_game_fingerprint(key, games)
        input_fp = live.build_input_fingerprint(key, rows, fp)
        ranked, _ = live.apply_power_index(key, rows, input_fp, {}, {})
        result[key] = {"teams": ranked, "game_fingerprint": fp}
    return history, result


class UpdateTests(unittest.TestCase):
    def test_season_specific_team_names_and_ids(self):
        expected = {
            2026: {440: "Springfield Cardinals", 3898: "Wichita Wind Surge"},
            2027: {440: "Ozarks Springbirds", 3898: "Wichita Turbo Tubs"},
        }
        for season, names in expected.items():
            for team_id, name in names.items():
                # Both stale and new API labels must resolve by season/ID.
                for label in ("Cardinals", "Springbirds", "Wind Surge", "Turbo Tubs", name, "Unknown"):
                    self.assertEqual(live.normalize_team_name(label, team_id, season), name)
                self.assertEqual(live.get_division_key(team_id=team_id), "North")
            standings = {"records": [{"division": {"id": 241}, "teamRecords": [
                {"team": {"id": 440, "name": "Cardinals"}, "wins": 0, "losses": 0},
                {"team": {"id": 3898, "name": "Wind Surge"}, "wins": 0, "losses": 0},
            ]}]}
            lookup = live.build_standings_lookup(standings, season)
            self.assertEqual({tid: row["team"] for tid, row in lookup.items()}, names)
            # The schedule and standings must use identical display identities.
            game = {"gamePk": 100, "gameType": "R", "gameDate": f"{season}-04-02T19:00:00Z",
                    "status": {"abstractGameState": "Final", "detailedState": "Final"},
                    "teams": {
                        "away": {"team": {"id": 440, "name": "Cardinals"}, "score": 2},
                        "home": {"team": {"id": 3898, "name": "Wind Surge"}, "score": 1},
                    }}
            payload = {"dates": [{"date": f"{season}-04-02", "games": [game]}]}
            with patch.object(live.requests, "get") as get:
                get.return_value.json.return_value = payload
                completed = live.get_completed_games(set(names), f"{season}-01-01", f"{season}-04-02")
                self.assertEqual((completed[0]["away_team"], completed[0]["home_team"]), (names[440], names[3898]))
                game["status"] = {"abstractGameState": "Preview", "detailedState": "Scheduled"}
                future = live.fetch_remaining_regular_season_games(set(names), f"{season}-04-02", season)
                self.assertEqual((future[0]["away_team"], future[0]["home_team"]), (names[440], names[3898]))
        self.assertEqual(live.normalize_team_name("Springbirds"), "Ozarks Springbirds")
        self.assertEqual(live.normalize_team_name("Turbo Tubs"), "Wichita Turbo Tubs")
        self.assertEqual(live.normalize_team_name("RoughRiders", 540, 2027), "Frisco RoughRiders")
        # No season-specific override is applied to unrelated IDs or future years.
        self.assertEqual(live.normalize_team_name("Other Club", 999, 2027), "Other Club")
        self.assertEqual(live.normalize_team_name("New Club", 440, 2028), "New Club")

    def test_renaming_does_not_reset_smoothing_or_weekly_trends(self):
        teams = {440: {"team_id": 440, "team": "Springfield Cardinals", "division": "North"},
                 3898: {"team_id": 3898, "team": "Wichita Wind Surge", "division": "North"}}
        history = {tid: [] for tid in teams}
        baseline = live.build_base_view_teams("overall", teams, {}, history)
        game_fp = live.build_game_fingerprint("overall", history)
        fp = live.build_input_fingerprint("overall", baseline, game_fp)
        ranked, _ = live.apply_power_index("overall", baseline, fp, {}, {})
        ranked[0].update({"smoothed_power_state": 70.0, "power_score": 65.0, "rank": 2})
        ranked[1].update({"smoothed_power_state": 30.0, "power_score": 35.0, "rank": 1})
        previous = {"model_version": live.POWER_MODEL_VERSION, "views": {
            "overall": {"input_fingerprint": fp, "teams": ranked}}}
        renamed = {tid: {**team, "team": live.normalize_team_name(team["team"], tid, 2027)}
                   for tid, team in teams.items()}
        current = live.build_base_view_teams("overall", renamed, {}, history)
        new_fp = live.build_input_fingerprint("overall", current, game_fp)
        self.assertEqual(fp, new_fp)
        result, changed = live.apply_power_index("overall", current, new_fp, previous, previous)
        self.assertFalse(changed)
        self.assertEqual([(r["team_id"], r["team"], r["power_score"], r["trend"], r["power_delta"])
                          for r in result],
                         [(440, "Ozarks Springbirds", 65.0, "↑", 0.0),
                          (3898, "Wichita Turbo Tubs", 35.0, "↓", 0.0)])
        self.assertEqual(ranked[0]["team"], "Springfield Cardinals")
        self.assertEqual(ranked[1]["team"], "Wichita Wind Surge")
        # A name alone cannot accidentally retrieve a different franchise.
        self.assertNotIn("Springfield Cardinals", live.get_snapshot_team_map(previous, "overall"))
        self.assertNotIn(999, live.get_snapshot_team_map(previous, "overall"))

    def test_formula_version_and_archive(self):
        self.assertEqual(live.power_weights_for_view("recent"), {"diff": .60,"win_pct": .30,"owp": .10})
        for view in ("overall","first_half","second_half"):
            self.assertEqual(live.power_model_signature_hash(view),old.power_model_signature_hash(view))
        self.assertNotEqual(live.power_model_signature_hash("recent"),old.power_model_signature_hash("recent"))
        archived = json.loads((ROOT/"data/replay/2026/manifest.json").read_bytes())
        for view in replay.VIEWS:
            self.assertEqual(archived["model_signatures"][view],old.power_model_signature(view))

    def test_opening_day_and_half_boundary(self):
        cal=live.season_calendar(2027)
        self.assertEqual(cal["first_half_end"],"2027-06-20")
        self.assertEqual(live.resolve_active_half(date(2027,4,2),cal,records(),{}, {}, {})[0],1)
        self.assertEqual(live.resolve_active_half(date(2027,6,22),cal,records(68),records(68),records(),records())[0],2)
        raw={"records":[{"teamRecords":[{"wins":0,"losses":0} for _ in range(10)]}]}
        prior={"records":[{"teamRecords":[{"wins":69,"losses":69} for _ in range(10)]}]}
        with patch.object(live,"fetch_standings",side_effect=lambda year,*a,**k:raw if year==2027 else prior), patch.object(live,"load_json_file",return_value={}):
            self.assertEqual(live.resolve_season(date(2027,3,15))[0],2026)
            self.assertEqual(live.resolve_season(date(2027,4,2))[0],2027)

    def test_schedule_partition_and_integrity(self):
        cal=live.season_calendar(2027)
        games=fixture_games("2027-04-02")
        second=[{**g,"game_pk":g["game_pk"]+100000,"game_date":"2027-06-22"} for g in games]
        first=live.active_half_schedule(games+second,[],1,cal)
        self.assertEqual(len(first),345)
        self.assertEqual(len(live.active_half_schedule(games+second,[],2,cal)),345)
        self.assertEqual(len(live.active_half_schedule(games+second,[games[0]],1,cal)),344)
        races=live.build_playoff_races(records(),records(),{}, {}, {},1)
        self.assertIsNone(live.validate_half_schedule(records(),first,1,cal,date(2027,4,2),races))
        self.assertIsNotNone(live.validate_half_schedule(records(),first[:-1],1,cal,date(2027,4,2),races))
        self.assertIsNotNone(live.validate_half_schedule(records(),first+[first[0]],1,cal,date(2027,4,2),races))
        self.assertRaises(ValueError,live.active_half_schedule,games,[],1,None)

    def test_neutral_predictions_and_scope(self):
        history,views=build_views([],TEAMS)
        strengths=live.build_playoff_forecast_strengths(views)
        self.assertTrue(all(r["forecast_z"]==0 and r["forecast_strength"]==50 for r in strengths.values()))
        lookup=records()
        games=fixture_games("2027-04-02",3)
        races=live.build_playoff_races(lookup,lookup,{}, {},{},1)
        with patch.object(live,"PLAYOFF_FORECAST_SIMULATIONS",500):
            f=live.simulate_playoff_forecast(races,lookup,games,strengths,[],history["first_half"],"overall","half1",{})
            again=live.simulate_playoff_forecast(races,lookup,games,strengths,[],history["first_half"],"overall","half1",{"playoff_forecast":f})
        self.assertEqual(f["active_half"],1)
        self.assertEqual(f["probability_scope"],"first_half_berth")
        self.assertEqual(f["remaining_active_half_games"],15)
        self.assertTrue(again["reused_previous_result"])
        lookup[1]["team"] = "Renamed Club"
        with patch.object(live,"PLAYOFF_FORECAST_SIMULATIONS",500):
            relabeled=live.simulate_playoff_forecast(races,lookup,games,strengths,[],history["first_half"],"overall","half1",{"playoff_forecast":f})
        self.assertTrue(relabeled["reused_previous_result"])
        self.assertEqual(relabeled["team_probabilities"]["1"]["team"], "Renamed Club")
        self.assertEqual(relabeled["team_probabilities"]["1"]["open_berth_probability"], f["team_probabilities"]["1"]["open_berth_probability"])
        self.assertEqual(f["team_probabilities"]["1"]["team"], "Team 1")
        for race in races.values():
            self.assertAlmostEqual(sum(f["team_probabilities"][str(t["team_id"])]["open_berth_probability"] for t in race["eligible_teams"]),1)
        self.assertAlmostEqual(f["remaining_schedule"][0]["home_win_probability"],live.logistic(live.PLAYOFF_FORECAST_HOME_LOGIT))
        live.attach_playoff_forecast_to_data(races,views,{},f)
        self.assertTrue(all(t["playoff_berth_probability"] is None for t in views["overall"]["teams"]))
        self.assertTrue(all(t["active_half_berth_probability"] is not None for t in views["overall"]["teams"]))
        self.assertTrue(all(t["expected_final_active_half_record"] is not None for t in views["overall"]["teams"]))

    def test_second_half_excludes_winners(self):
        half=records(68)
        for division,champ in (("North",1),("South",6)):
            half[champ]["wins"]=60; half[champ]["losses"]=8;half[champ]["pct_num"]=60/68
        champions={"North":half[1],"South":half[6]}
        races=live.build_playoff_races(half,half,half,half,champions,2)
        histories,views=build_views([],TEAMS)
        for t in views["overall"]["teams"]:
            t["games"]=68
        strengths=live.build_playoff_forecast_strengths(views)
        with patch.object(live,"PLAYOFF_FORECAST_SIMULATIONS",300):
            f=live.simulate_playoff_forecast(races,half,fixture_games("2027-09-12",1),strengths,[],histories["second_half"],"overall","half2",{})
        for champion in (1,6):
            self.assertEqual(f["team_probabilities"][str(champion)]["open_berth_probability"],0)
        for race in races.values():
            self.assertEqual(len(race["eligible_teams"]),4)
            self.assertAlmostEqual(sum(f["team_probabilities"][str(t["team_id"])]["open_berth_probability"] for t in race["eligible_teams"]),1)
        live.attach_playoff_forecast_to_data(races,views,champions,f)
        self.assertEqual(next(t for t in views["overall"]["teams"] if t["team_id"]==1)["playoff_berth_probability"],1)

    @unittest.skipIf(QUICK,"Full historical parity is CI-only")
    def test_production_matches_calibrated_research(self):
        cal=json.loads((ROOT/"research/phase3/calibration-2027.json").read_bytes())
        self.assertEqual(cal["deployment_coefficients"]["intercept"],live.PLAYOFF_FORECAST_HOME_LOGIT)
        self.assertEqual(cal["deployment_coefficients"]["slope"],live.PLAYOFF_FORECAST_LOGIT_PER_Z)
        self.assertEqual(cal["definition"]["prior"],live.PLAYOFF_FORECAST_PRIOR_GAMES)
        name=cal["selected"]
        games,teams,meta,hist=bt.archive_2026()
        with patch.object(bt,"CANDIDATES",{name:cal["definition"]}):
            obs,_=bt.observations(games,teams,hist)
        by_day={}
        for row in obs:
            by_day.setdefault(row["game"]["game_date"],[]).append(row)
        checked=0
        for day,rows in sorted(by_day.items()):
            prefix=[g for g in games if g["available_date"]<day]
            history,views=build_views(prefix,teams)
            strengths=live.build_playoff_forecast_strengths(views)
            home=live.estimate_home_field_advantage(prefix)
            for row in rows:
                g=row["game"]
                x=strengths[g["home_team_id"]]["forecast_z"]-strengths[g["away_team_id"]]["forecast_z"]
                self.assertAlmostEqual(x,row["x"][name],places=10)
                p=live.calculate_matchup_probabilities([g],strengths,home)[0]["home_win_probability"]
                self.assertAlmostEqual(p,bt.predict(row,name,cal["deployment_coefficients"]),places=12)
                checked+=1
        self.assertEqual(checked,686)
        print(f"Production/research parity confirmed for {checked} historical matchups")


if __name__=="__main__":
    unittest.main()
