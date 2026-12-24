import copy
import unittest

import replay_season as replay
import update_standings as model


def game(pk, day, away, home, a, h, half=1, available=None):
    return {"game_pk": pk, "game_date": day, "available_date": available or day,
            "game_datetime": day + "T19:00:00Z", "game_number": 1, "away_team_id": away,
            "home_team_id": home, "away_score": a, "home_score": h, "half": half}


TEAMS = {i: {"team_id": i, "team": str(i), "division": "North", "division_name": "North"}
         for i in range(1, 5)}
GAMES = [game(1, "2026-04-03", 1, 2, 5, 2), game(2, "2026-04-03", 3, 4, 4, 3),
         game(3, "2026-04-04", 1, 3, 0, 8), game(4, "2026-04-04", 2, 4, 9, 3),
         game(5, "2026-06-23", 1, 4, 4, 2, 2), game(6, "2026-06-23", 2, 3, 6, 1, 2)]


class ReplayTests(unittest.TestCase):
    def test_no_future_results(self):
        days, _ = replay.reconstruct(GAMES, TEAMS)
        changed = copy.deepcopy(GAMES)
        changed[-1]["home_score"] = 20
        later, _ = replay.reconstruct(changed, TEAMS)
        self.assertEqual(days[:-1], later[:-1])
        self.assertNotEqual(days[-1], later[-1])
        short, _ = replay.reconstruct(GAMES[:4], TEAMS)
        self.assertEqual(days[:2], short)
        self.assertIsNone(days[0][4])
        self.assertIsNone(days[1][4])

    def test_first_half_freezes_and_second_half_starts(self):
        days, _ = replay.reconstruct(GAMES, TEAMS)
        self.assertEqual(days[1][3], days[2][3])
        self.assertIsNotNone(days[2][4])
        self.assertEqual([row[5] for row in days[2][4]], [1, 1, 1, 1])

    def test_delayed_game(self):
        games = [game(1, "2026-04-03", 1, 2, 5, 2, available="2026-04-04"),
                 game(2, "2026-04-03", 3, 4, 4, 3)]
        days, _ = replay.reconstruct(games, TEAMS)
        self.assertEqual(days[0][1], 1)
        self.assertEqual(days[1][1], 2)
        self.assertEqual(days[0][2][0][5], 0)

    def test_half_membership(self):
        games = copy.deepcopy(GAMES)
        replay.assign_halves(games, set(TEAMS), {i: 2 for i in TEAMS})
        self.assertEqual([g["half"] for g in games], [1, 1, 1, 1, 2, 2])
        with self.assertRaises(ValueError):
            replay.assign_halves(games, set(TEAMS), {1: 1, 2: 2, 3: 2, 4: 2})

    def test_recent_weights(self):
        self.assertEqual(model.recent_game_weight(18), 1)
        self.assertAlmostEqual(model.recent_game_weight(19), 12 / 13)
        self.assertAlmostEqual(model.recent_game_weight(30), 1 / 13)
        self.assertEqual(model.recent_game_weight(31), 0)
        self.assertAlmostEqual(sum(model.recent_game_weight(i) for i in range(1, 31)), 24)

    def test_normalize_schedule_and_duplicates(self):
        raw = {"gamePk": 1, "gameType": "R", "status": {"abstractGameState": "Final"},
               "gameDate": "2026-04-03T23:00:00Z", "resumeDate": "2026-04-04",
               "teams": {"away": {"team": {"id": 1}, "score": 5},
                         "home": {"team": {"id": 2}, "score": 2}}}
        payload = {"dates": [{"date": "2026-04-03", "games": [raw, copy.deepcopy(raw),
                    {**raw, "gamePk": 2, "gameType": "P"}]}]}
        missing = copy.deepcopy(raw)
        missing["gamePk"] = 3
        missing["teams"]["home"].pop("score")
        payload["dates"][0]["games"].append(missing)
        result = replay.normalize_schedule(payload, set(TEAMS), 2026)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["available_date"], "2026-04-04")
        payload["dates"].append({"date": "2026-04-05", "games": [copy.deepcopy(raw)]})
        result = replay.normalize_schedule(payload, set(TEAMS), 2026)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["game_date"], "2026-04-03")
        self.assertEqual(result[0]["available_date"], "2026-04-05")
        payload["dates"][0]["games"][1]["teams"]["away"]["score"] = 6
        with self.assertRaises(ValueError):
            replay.normalize_schedule(payload, set(TEAMS), 2026)


if __name__ == "__main__":
    unittest.main()
