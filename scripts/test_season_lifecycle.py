"""Run the real updater through an isolated synthetic split season.

No real future scores, network requests or production data writes. The fixture
provides StatsAPI-shaped responses, a frozen clock and independent game totals.
Monte Carlo iterations are reduced only in this test to exercise all game days.
"""
import contextlib
import copy
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import archive_completed_season as archive
import replay_season as replay
import update_standings as live

ROOT = Path(__file__).resolve().parents[1]
IDS = tuple(sorted(live.TEAM_DIVISIONS_BY_ID))
DIVS = {d: tuple(i for i in IDS if live.TEAM_DIVISIONS_BY_ID[i] == d) for d in ("North", "South")}
NAMES = {237: "RockHounds", 260: "Drillers", 440: "Cardinals", 482: "Hooks",
         510: "Missions", 540: "RoughRiders", 574: "Travelers", 1350: "Naturals",
         3898: "Wind Surge", 5368: "Sod Poodles"}
# 2028 is deliberately a fabricated, unregistered calendar to test the dynamic
# season endpoint. No fixture schedules or results are actual predictions.
CAL = {2027: ("2027-04-02", "2027-06-22", "2027-09-12", "2027-06-20"),
       2028: ("2028-04-01", "2028-06-20", "2028-09-10", "2028-06-18")}
STATS = ("wins", "losses", "rs", "ra")


def as_date(value):
    return date.fromisoformat(value)


def data_bytes(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in path.rglob("*") if p.is_file()}


def read(path):
    return json.loads(path.read_bytes())


def by_id(view):
    return {row["team_id"]: row for row in view["teams"]}


def date_range(start, end):
    while start <= end:
        yield start
        start += timedelta(days=1)


def matches():
    # Circle schedule: every club appears once per round, 9 rounds per cycle.
    participants = list(IDS)
    rounds = []
    for _ in range(9):
        rounds.append(list(zip(participants[:5], reversed(participants[5:]))))
        participants = participants[:1] + participants[-1:] + participants[1:-1]
    return rounds


def schedule(year):
    opening, second, ending, first_end = map(as_date, CAL[year])
    rng = random.Random(year)
    games = []
    for half, start, end in ((1, opening, first_end), (2, second, ending)):
        rounds = matches()
        favorite = {260, 540} if half == 1 else {3898, 482}
        for number in range(69):
            day = start + timedelta(days=number * (end - start).days // 68)
            for i, (a, h) in enumerate(rounds[number % 9]):
                if (number // 9) % 2:
                    a, h = h, a
                if a in favorite and h not in favorite:
                    winner = a
                elif h in favorite and a not in favorite:
                    winner = h
                else:
                    winner = rng.choice((a, h))
                losing_score = rng.randrange(0, 8)
                winning_score = losing_score + rng.randrange(1, 6)
                games.append(dict(pk=year * 10000 + half * 1000 + 5 * number + i,
                                  half=half, day=day, original_day=day, a=a, h=h,
                                  a_score=winning_score if winner == a else losing_score,
                                  h_score=winning_score if winner == h else losing_score, number=1))
    # Move one opening matchup to the next identical-host meeting (round 18).
    # A rainout followed by a makeup doubleheader retains exactly 69 games.
    rain = games[0]
    partner = next(g for g in games[1:] if g["half"] == 1 and g["a"] == rain["a"] and g["h"] == rain["h"])
    rain["day"] = partner["day"]
    rain["number"], partner["number"] = 1, 2
    return games, rain["pk"]


class Feed:
    def __init__(self):
        self.schedules = {}
        self.rain = {}
        for year in CAL:
            self.schedules[year], self.rain[year] = schedule(year)
        self.day = as_date(CAL[2027][0])
        self.mode = None
        self.calls = 0
        self.previous = read(ROOT / "data/archive/2026/standings.json")
        self.correction_day = next(d + timedelta(days=1) for d in date_range(date(2027, 5, 1), date(2027, 5, 31))
                                   if all(g["day"] != d for g in self.schedules[2027]))
        self.correction_pk = self.schedules[2027][6]["pk"]

    def actual(self, year):
        return [self.scored(g) for g in self.schedules[year] if g["day"] < self.day]

    def scored(self, g):
        a = dict(g)
        if g["pk"] == self.correction_pk and self.day >= self.correction_day:
            field = "a_score" if g["a_score"] > g["h_score"] else "h_score"
            a[field] += 2
        return a

    def stats(self, year, half=None, recent=False):
        games = [g for g in self.actual(year) if half is None or g["half"] == half]
        games.sort(key=lambda g: (g["day"], g["number"], g["pk"]))
        result = {}
        for tid in IDS:
            team_games = [g for g in games if tid in (g["a"], g["h"])]
            if recent:
                team_games = team_games[-30:]
            counts = dict.fromkeys(STATS, 0)
            for g in team_games:
                rs, ra = (g["a_score"], g["h_score"]) if g["a"] == tid else (g["h_score"], g["a_score"])
                counts["rs"] += rs
                counts["ra"] += ra
                counts["wins" if rs > ra else "losses"] += 1
            result[tid] = counts
        return result

    def leaders(self, year, half, exclude=None):
        records = self.stats(year, half)
        winners = {}
        for division, ids in DIVS.items():
            eligible = [i for i in ids if not exclude or i != exclude.get(division)]
            ranked = sorted(eligible, key=lambda i: (-records[i]["wins"], i))
            best, other = ranked[:2]
            # Fixture scheduled games all total 69, so wins clinch when no
            # competing team can catch up. Final winners have distinct wins.
            maximum_other = max(records[i]["wins"] + 69 - records[i]["wins"] - records[i]["losses"] for i in ranked[1:])
            if records[best]["wins"] > maximum_other:
                winners[division] = best
        return winners

    def standings(self, year, kind):
        if year == 2026:
            rows = self.previous["views"]["overall"]["teams"]
            source = {t["team_id"]: {k: t[k] for k in STATS} for t in rows}
            first, second = {}, {}
        else:
            half = {"firstHalf": 1, "secondHalf": 2,
                    "currentHalf": 2 if self.day >= as_date(CAL[year][1]) else 1}.get(kind)
            if (self.mode == "stale_current" and kind == "currentHalf") or (self.mode == "premature_second" and kind == "secondHalf"):
                half = 1
            source = self.stats(year, half)
            first = self.leaders(year, 1)
            second = self.leaders(year, 2, first) if len(first) == 2 else {}
        if self.mode == "timeout_standings" and year == 2027 and kind == "regularSeason":
            raise live.requests.Timeout("synthetic standings outage")
        if self.mode == "missing_current" and kind == "currentHalf":
            return {"records": []}
        if self.mode == "missing_second" and kind == "secondHalf":
            return {"records": []}
        divisions = []
        for d, ids in DIVS.items():
            ranked = sorted(ids, key=lambda i: (-(source[i]["wins"] / max(1, source[i]["wins"] + source[i]["losses"])), i))
            records = []
            for rank, i in enumerate(ranked, 1):
                stats = source[i]
                row = {"team": {"id": i, "name": NAMES[i]}, "wins": stats["wins"], "losses": stats["losses"],
                       "runsScored": stats["rs"], "runsAllowed": stats["ra"], "divisionRank": str(rank)}
                # The first-half winner's marker persists on the second-half
                # standings (as in the 2026 feed), but is not a second berth.
                if kind == "firstHalf" and first.get(d) == i:
                    row["clinchIndicator"] = "*"
                if kind == "secondHalf":
                    if first.get(d) == i:
                        row["clinchIndicator"] = "*"
                    elif second.get(d) == i and self.mode != "missing_final_clinch":
                        row["clinchIndicator"] = "#"
                if self.mode == "missing_runs" and kind == "regularSeason" and i == IDS[0]:
                    row.pop("runsScored")
                    row.pop("runsAllowed")
                if self.mode == "zero_reset" and year == 2027 and kind == "regularSeason":
                    row.update(wins=0, losses=0, runsScored=0, runsAllowed=0)
                if self.mode == "duplicate_team" and year == 2027 and kind == "regularSeason" and rank == 5:
                    row["team"] = dict(records[0]["team"])
                records.append(row)
            divisions.append({"division": {"id": 241 if d == "North" else 242, "name": "Texas League " + d},
                              "teamRecords": records})
        return {"records": divisions}

    def game_row(self, g, detail=None):
        status = "Final" if g["day"] < self.day and detail is None else "Preview"
        raw = {"gamePk": g["pk"], "gameType": "R",
               "gameDate": str(g["day"]) + ("T22:00:00Z" if g["number"] == 2 else "T19:00:00Z"),
               "gameNumber": g["number"], "status": {"abstractGameState": status, "detailedState": detail or ("Final" if status == "Final" else "Scheduled")},
               "teams": {side: {"team": {"id": g[key], "name": NAMES[g[key]]}} for side, key in (("away", "a"), ("home", "h"))}}
        if status == "Final":
            for side, key in (("away", "a_score"), ("home", "h_score")):
                raw["teams"][side]["score"] = g[key]
        return raw

    def schedule_payload(self, year, start, end):
        if self.mode == "timeout_schedule":
            raise live.requests.Timeout("synthetic schedule outage")
        games = self.schedules[year]
        grouped = {}
        for g in games:
            rain = g["pk"] == self.rain[year]
            # On the original day the club has not yet announced a makeup.
            if rain and self.day <= g["original_day"] + timedelta(days=1):
                if start <= g["original_day"] <= end:
                    detail = "Postponed" if self.day > g["original_day"] else None
                    grouped.setdefault(g["original_day"], []).append(self.game_row({**g, "day": g["original_day"], "number": 1}, detail))
                continue
            if not start <= g["day"] <= end:
                continue
            if self.mode == "missing_completed" and g["day"] < self.day and g["pk"] == games[6]["pk"]:
                continue
            if self.mode == "missing_future" and g["day"] >= self.day and g["half"] == 1 and g["pk"] == games[1]["pk"]:
                continue
            if self.mode == "truncated_future" and g["day"] >= self.day and g["half"] == 1 and g["pk"] % 2 == 0:
                continue
            grouped.setdefault(g["day"], []).append(self.game_row(self.scored(g)))
        # Duplicate a legitimate game, insert a canceled non-game, a playoff
        # game and an invalid final without a score: none may inflate totals.
        if grouped:
            day = min(grouped)
            raw = grouped[day][0]
            duplicate = copy.deepcopy(raw)
            if self.mode == "conflicting_duplicate" and duplicate["status"]["abstractGameState"] == "Final":
                duplicate["teams"]["away"]["score"] += 1
            grouped[day].append(duplicate)
            extra = copy.deepcopy(raw)
            extra["gamePk"] += 9_000_000
            extra["gameType"] = "P"
            grouped[day].append(extra)
            cancel = copy.deepcopy(raw)
            cancel["gamePk"] += 8_000_000
            cancel["status"] = {"abstractGameState": "Preview", "detailedState": "Cancelled"}
            grouped[day].append(cancel)
            malformed = copy.deepcopy(raw)
            malformed["gamePk"] += 7_000_000
            malformed["status"] = {"abstractGameState": "Final", "detailedState": "Final"}
            malformed["teams"]["home"].pop("score", None)
            grouped[day].append(malformed)
        return {"dates": [{"date": str(d), "games": rows} for d, rows in sorted(grouped.items())]}

    def get(self, url, timeout=None):
        self.calls += 1
        parsed = urlparse(url)
        assert parsed.hostname == "statsapi.mlb.com", url
        q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path.endswith("/standings"):
            year = int(q["season"])
            payload = self.standings(year, q["standingsTypes"]) if year in (*CAL, 2026) else {"records": []}
        elif parsed.path.endswith("/schedule"):
            start, end = as_date(q["startDate"]), as_date(q["endDate"])
            payload = self.schedule_payload(start.year, start, end)
        elif "/seasons/" in parsed.path:
            year = int(parsed.path.rsplit("/", 1)[-1])
            if year not in CAL or self.mode == "missing_calendar":
                payload = {"seasons": []}
            else:
                start, second, end, _ = CAL[year]
                payload = {"seasons": [{"seasonId": str(year), "regularSeasonStartDate": start,
                                         "firstDate2ndHalf": second, "regularSeasonEndDate": end}]}
        else:
            raise AssertionError("Unexpected API call: " + url)
        class Response:
            def raise_for_status(self): pass
            def json(self): return payload
        return Response()


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "data/standings.json"
        self.history = self.root / "data/history"
        for name in ("archive", "replay"):
            shutil.copytree(ROOT / "data" / name, self.root / "data" / name)
            # Keep this fixture isolated even after later real reviews exist.
            for path in (self.root / "data" / name).iterdir():
                if path.is_dir() and path.name.isdigit() and path.name != "2026":
                    shutil.rmtree(path)
            p = self.root / "data" / name / "index.json"
            doc = read(p)
            doc["seasons"] = [x for x in doc["seasons"] if (x if isinstance(x, int) else x["season"]) == 2026]
            p.write_bytes(archive.compact(doc))
        shutil.copyfile(ROOT / "data/archive/2026/standings.json", self.output)
        self.baseline = {name: data_bytes(self.root / "data" / name / "2026") for name in ("archive", "replay")}
        self.feed = Feed()
        old_cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old_cwd)
        self.enterContext(patch.object(live, "OUTPUT_PATH", self.output))
        self.enterContext(patch.object(live, "HISTORY_DIR", self.history))
        self.enterContext(patch.object(live, "PLAYOFF_FORECAST_SIMULATIONS", 64))
        self.enterContext(patch.object(live.requests, "get", side_effect=self.feed.get))
        self.updates = 0

    def update(self, day, mode=None, skip=False, error=None):
        self.feed.day, self.feed.mode = day, mode
        # A scheduled 05:30 UTC job occurs on the same Central calendar date
        # during the season (00:30 CDT); winter uses 07:30 UTC for this fixture.
        now = datetime.combine(day, time(5 if 4 <= day.month <= 9 else 7, 30), tzinfo=timezone.utc)
        trace = io.StringIO()
        # Invalid inputs must leave the last committed good live data intact.
        before = self.output.read_bytes()
        baseline_path = live.find_comparison_snapshot(day)
        baseline = read(baseline_path) if baseline_path else None
        prior_history = data_bytes(self.history) if skip or error else None
        try:
            with contextlib.redirect_stdout(trace):
                if skip:
                    with self.assertRaises(SystemExit) as stop:
                        live.main(now)
                    self.assertEqual(stop.exception.code, 0)
                elif error:
                    with self.assertRaisesRegex(RuntimeError, error):
                        live.main(now)
                else:
                    live.main(now)
                    self.updates += 1
        except Exception as exc:
            print(f"Failed lifecycle step {day} / {mode}\n{trace.getvalue()}")
            raise
        if skip or error:
            self.assertEqual(self.output.read_bytes(), before)
            self.assertEqual(data_bytes(self.history), prior_history)
        else:
            output = read(self.output)
            self.assertEqual(read(self.history / (str(day) + ".json")), output)
            if baseline and baseline["season"] == output["season"]:
                self.assertEqual(output["comparison_snapshot"], str(baseline_path))
                for key, view in output["views"].items():
                    reference = by_id(baseline["views"][key])
                    for tid, row in by_id(view).items():
                        old = reference[tid]
                        expected = "↑" if row["rank"] < old["rank"] else "↓" if row["rank"] > old["rank"] else "→"
                        self.assertEqual(row["trend"], expected)
                        self.assertAlmostEqual(row["power_delta"], row["power_score"] - old["power_score"], delta=.100001)
            else:
                self.assertIsNone(output["comparison_snapshot"])
        return read(self.output)

    def assert_views(self, output, previous=None):
        year = output["season"]
        for view, options in (("overall", {}), ("first_half", {"half": 1}),
                              ("second_half", {"half": 2}), ("recent", {"recent": True})):
            result = output["views"][view]
            actual = by_id(result)
            expected = self.feed.stats(year, **options)
            self.assertEqual(set(actual), set(IDS))
            self.assertEqual(sorted(t["rank"] for t in actual.values()), list(range(1, 11)))
            for tid, row in actual.items():
                stats = expected[tid]
                self.assertEqual({k: row[k] for k in STATS}, stats, (self.feed.day, view, tid))
                games = stats["wins"] + stats["losses"]
                self.assertEqual(row["games"], games)
                self.assertTrue(math.isfinite(row["raw_power_state"]) and 0 <= row["raw_power_state"] <= 100)
                self.assertAlmostEqual(row["power_score"], round(50 + .75 * (row["smoothed_power_state"] - 50), 1))
                self.assertTrue(12.5 <= row["power_score"] <= 87.5)
                if view == "recent":
                    self.assertAlmostEqual(row["smoothed_power_state"], row["raw_power_state"])
                    effective = sum(1 if rank <= 18 else (31-rank)/13 for rank in range(1, games+1))
                    self.assertAlmostEqual(row["effective_games"], effective, places=6)
                elif previous and previous["season"] == year:
                    old = by_id(previous["views"][view])[tid]
                    if previous["views"][view]["input_fingerprint"] == result["input_fingerprint"]:
                        self.assertEqual(row["smoothed_power_state"], old["smoothed_power_state"])
                        self.assertEqual(row["power_score"], old["power_score"])
                    else:
                        self.assertAlmostEqual(row["smoothed_power_state"], .75 * old["smoothed_power_state"] + .25 * row["raw_power_state"], places=9)
            if view != "recent":
                self.assertEqual(sum(t["wins"] for t in actual.values()), sum(t["losses"] for t in actual.values()))
                self.assertEqual(sum(t["rs"] for t in actual.values()), sum(t["ra"] for t in actual.values()))
                self.assertEqual(result["unique_games_selected"], sum(t["games"] for t in actual.values()) // 2)

    def assert_forecast(self, output):
        forecast = output["playoff_forecast"]
        self.assertIn(forecast["status"], ("active", "first_half_complete", "season_complete"))
        half = output["season_state"]["active_half"]
        self.assertEqual(forecast["probability_scope"], "first_half_berth" if half == 1 else "remaining_second_half_berth")
        for race in output["playoff_races"].values():
            eligible = race["eligible_teams"]
            if not eligible:
                self.assertEqual(race["race_status"], "FIRST_HALF_CLINCHED")
                continue
            self.assertEqual(len(eligible), 5 if half == 1 else 4)
            values = [forecast["team_probabilities"][str(row["team_id"])]["open_berth_probability"] for row in eligible]
            self.assertTrue(all(0 <= p <= 1 for p in values))
            self.assertAlmostEqual(sum(values), 1)
        remaining = forecast["remaining_schedule"]
        self.assertEqual(len({g["game_pk"] for g in remaining}), len(remaining))
        self.assertTrue(all(.001 <= g["home_win_probability"] <= .999 for g in remaining))
        self.assertTrue(all(g["game_date"] >= str(self.feed.day) for g in remaining))
        self.assertFalse(output["validation"]["warnings"], output["validation"]["warnings"])

    def test_official_tied_berth_and_cache(self):
        # All records tied; the official marker, not our deterministic sort,
        # determines the second berth. Marker movement must invalidate cache.
        def lookup():
            items = {}
            for division, members in DIVS.items():
                for rank, tid in enumerate(members, 1):
                    items[tid] = {"team_id":tid, "team":NAMES[tid], "division":division,
                                  "division_name":division, "division_rank_num":rank,
                                  "wins":35, "losses":34, "pct_num":35/69, "games":69,
                                  "officially_clinched":False}
            return items
        records = lookup()
        first = {d: records[members[0]] for d, members in DIVS.items()}
        strengths = {tid: {"forecast_strength":50, "forecast_z":0} for tid in IDS}
        histories = {tid:[] for tid in IDS}
        for d, members in DIVS.items():
            records[members[0]]["officially_clinched"] = True  # persistent first berth
            records[members[2]]["officially_clinched"] = True  # not listed first
        races = live.build_playoff_races(records, records, records, records, first, 2)
        for d, members in DIVS.items():
            self.assertEqual(races[d]["open_berth_leader"]["team_id"], members[1])
            self.assertEqual(races[d]["confirmed_open_berth_team_id"], members[2])
        state = live.build_team_playoff_state(races)
        forecast = live.simulate_playoff_forecast(races, records, [], strengths, [], histories, "all", "half", {})
        for d, members in DIVS.items():
            self.assertTrue(state[members[2]]["playoff_clinched"])
            self.assertFalse(state[members[1]]["playoff_clinched"])
            self.assertEqual(forecast["team_probabilities"][str(members[2])]["open_berth_probability"], 1)
        north = DIVS["North"]
        records[north[2]]["officially_clinched"] = False
        records[north[1]]["officially_clinched"] = True
        corrected = live.build_playoff_races(records, records, records, records, first, 2)
        next_forecast = live.simulate_playoff_forecast(corrected, records, [], strengths, [], histories, "all", "half",
                                                      {"playoff_forecast":forecast})
        self.assertFalse(next_forecast["reused_previous_result"])
        self.assertEqual(next_forecast["team_probabilities"][str(north[1])]["open_berth_probability"], 1)
        records[north[2]]["officially_clinched"] = True
        with self.assertRaisesRegex(RuntimeError, "Multiple second-half clinch markers"):
            live.build_playoff_races(records, records, records, records, first, 2)

    def test_full_season_lifecycle(self):
        self.update(date(2027, 3, 15), skip=True)
        opening = as_date(CAL[2027][0])
        # Opening morning still has its original schedule; the next report
        # shows the rainout, and the later report shows the makeup game.
        bad = self.update(opening, "missing_future")
        self.assertEqual(bad["playoff_forecast"]["status"], "unavailable")
        self.assertFalse(bad["playoff_forecast"]["team_probabilities"])
        # Exercise actual production simulation volume once; use reduced
        # trials for the remaining exhaustive day-by-day lifecycle checks.
        with patch.object(live, "PLAYOFF_FORECAST_SIMULATIONS", 100_000):
            start = self.update(opening)
        self.assertEqual(start["playoff_forecast"]["simulations"], 100_000)
        self.assertEqual(start["season"], 2027)
        self.assertTrue(start["season_state"]["no_completed_games"])
        self.assertEqual(start["playoff_forecast"]["remaining_active_half_games"], 345)
        self.assertTrue(all(t["power_score"] == 50 and t["trend"] == "→" and t["power_delta"] == 0 for v in start["views"].values() for t in v["teams"]))
        self.assertEqual(by_id(start["views"]["overall"])[440]["team"], "Ozarks Springbirds")
        self.assertEqual(by_id(start["views"]["overall"])[3898]["team"], "Wichita Turbo Tubs")
        self.assert_forecast(start)
        previous = start
        first_frozen = None
        early_first, early_second, unchanged, correction = False, False, 0, False
        half_start, last = as_date(CAL[2027][1]), as_date(CAL[2027][2])
        for day in date_range(opening + timedelta(days=1), last + timedelta(days=1)):
            # Run fault injections after some completed games and verify
            # recovery on the same synthetic day.
            if day == opening + timedelta(days=7):
                self.update(day, "timeout_schedule", error="Could not fetch Texas League schedule")
                self.update(day, "timeout_standings", skip=True)
                self.update(day, "premature_second", error="before the verified calendar boundary")
                self.update(day, "conflicting_duplicate", error="Conflicting completed scores or teams")
                self.update(day, "zero_reset", error="unexpectedly reset to zero")
                self.update(day, "duplicate_team", error="valid Texas League standings")
                self.update(day, "missing_completed", error="do not match official standings")
            if day == opening + timedelta(days=8):
                incomplete = self.update(day, "truncated_future")
                self.assertEqual(incomplete["playoff_forecast"]["status"], "unavailable")
                self.assert_views(incomplete, previous)
                previous = incomplete
            if day == half_start + timedelta(days=5):
                self.update(day, "missing_second", error="secondHalf standings")
            mode = "missing_current" if day == half_start + timedelta(days=3) else None
            if day == half_start + timedelta(days=4):
                mode = "stale_current"
            if day == opening + timedelta(days=15):
                mode = "missing_runs"
            output = self.update(day, mode)
            self.assert_views(output, previous)
            self.assert_forecast(output)
            if output["views"]["overall"]["input_fingerprint"] == previous["views"]["overall"]["input_fingerprint"]:
                unchanged += 1
            if day == self.feed.correction_day:
                self.assertEqual(output["views"]["overall"]["unique_games_selected"], previous["views"]["overall"]["unique_games_selected"])
                self.assertNotEqual(output["views"]["overall"]["game_fingerprint"], previous["views"]["overall"]["game_fingerprint"])
                correction = True
            if day < half_start:
                self.assertEqual(output["season_state"]["active_half"], 1)
                if day < as_date(CAL[2027][3]) and output["first_half_winners"]:
                    early_first = True
            else:
                self.assertEqual(output["season_state"]["active_half"], 2)
                first_view = output["views"]["first_half"]
                if first_frozen is None:
                    first_frozen = (first_view["input_fingerprint"], [t["power_score"] for t in first_view["teams"]])
                    self.assertEqual(output["views"]["second_half"]["unique_games_selected"], 0)
                    self.assertEqual(output["playoff_forecast"]["remaining_active_half_games"], 345)
                self.assertEqual((first_view["input_fingerprint"], [t["power_score"] for t in first_view["teams"]]), first_frozen)
                self.assertEqual(len(output["first_half_winners"]), 2)
                for race in output["playoff_races"].values():
                    tid = race["clinched_team"]["team_id"]
                    self.assertNotIn(tid, [t["team_id"] for t in race["eligible_teams"]])
                    self.assertEqual(output["playoff_forecast"]["team_probabilities"][str(tid)]["open_berth_probability"], 0)
                    if day < last and race["race_status"] == "SECOND_HALF_CLINCHED":
                        early_second = True
            if day == opening + timedelta(days=18):
                repeated = self.update(day)
                self.assertTrue(repeated["playoff_forecast"]["reused_previous_result"])
                self.assertEqual(repeated["playoff_forecast"]["team_probabilities"], output["playoff_forecast"]["team_probabilities"])
                self.assert_views(repeated, output)
                output = repeated
            previous = output
        self.assertTrue(early_first and early_second and correction and unchanged > 0)
        self.assertEqual(previous["playoff_forecast"]["status"], "season_complete")
        self.assertEqual(previous["views"]["overall"]["unique_games_selected"], 690)
        self.assertTrue(all(t["games"] == 138 for t in previous["views"]["overall"]["teams"]))
        self.assertEqual(sum(t["playoff_clinched"] for t in previous["views"]["overall"]["teams"]), 4)
        # A final API response missing one or both official second-half
        # markers must not yield a "complete" but unverified archive.
        final = self.update(last + timedelta(days=1), "missing_final_clinch")
        self.assertEqual(final["playoff_forecast"]["status"], "unavailable")
        self.assertFalse(archive.complete(final, date(2027, 10, 1)))
        previous = self.update(last + timedelta(days=1))
        self.assertTrue(archive.complete(previous, date(2027, 10, 1)))
        self.assertFalse(archive.complete(previous, date(2027, 9, 30)))
        self.update(as_date(CAL[2028][0]), error="must be archived before rollover")
        # Commit only synthetic inputs and run the same archive + replay path
        # used by the real daily workflow.
        for args in [("init", "-q"), ("add", "."), ("-c", "user.email=test@example.com",
                     "-c", "user.name=Test", "commit", "-qm", "synthetic season")]:
            subprocess.run(["git", *args], cwd=self.root, check=True)
        archived = self.root / "data/archive/2027"
        self.assertTrue(archive.archive_completed(self.root, date(2027, 10, 1)))
        archive.write_catalog(self.root)
        self.assertEqual(read(archived / "standings.json"), previous)
        self.assertFalse(list(self.history.glob("*.json")))
        self.feed.day, self.feed.mode = date(2027, 10, 1), None
        with contextlib.redirect_stdout(io.StringIO()):
            replay.publish_pending(self.root)
        self.assertEqual(read(self.root / "data/replay/index.json")["seasons"], [2027, 2026])
        self.assertEqual(read(self.root / "data/replay/2027/manifest.json")["game_count"], 690)
        archived_bytes = data_bytes(archived)
        replay_bytes = data_bytes(self.root / "data/replay/2027")
        self.update(date(2027, 12, 24), skip=True)
        self.update(date(2028, 3, 1), skip=True)
        self.update(as_date(CAL[2028][0]), "missing_calendar", skip=True)
        opening_2028 = self.update(as_date(CAL[2028][0]))
        self.assertEqual(opening_2028["season"], 2028)
        self.assertEqual(opening_2028["playoff_forecast"]["remaining_active_half_games"], 345)
        self.assertEqual(opening_2028["season_state"]["active_half"], 1)
        self.assertTrue(all(t["games"] == 0 and t["power_score"] == 50 and t["power_delta"] == 0
                            and t["trend"] == "→" and not t["playoff_clinched"] for v in opening_2028["views"].values() for t in v["teams"]))
        self.assertFalse(opening_2028["first_half_winners"])
        self.assertEqual(archived_bytes, data_bytes(archived))
        self.assertEqual(replay_bytes, data_bytes(self.root / "data/replay/2027"))
        for name in ("archive", "replay"):
            self.assertEqual(self.baseline[name], data_bytes(self.root / "data" / name / "2026"))
        print(f"Verified full lifecycle: {self.updates} updates, 690 completed fixture games, {self.feed.calls} mocked API calls; "
              f"{unchanged} unchanged game-data days, both early clinches, verified archive/review and neutral 2028 rollover.")


if __name__ == "__main__":
    unittest.main()
