"""Full archival/replay/catalog integration with an isolated, synthetic 2027 season.

The fixture transposes the verified 2026 game ledger to 2027 to exercise the
real 2027 model and 10-team/140-day scale; nothing is published as 2027 data.
"""
import copy
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import archive_completed_season as archive
import replay_season as replay
import update_standings as live

ROOT = Path(__file__).resolve().parents[1]


def ledger():
    item = replay.read_json(ROOT / "data/replay/2026/games.json")
    return [dict(zip(item["fields"], row)) for row in item["games"]]


def fixture(root):
    # Retain known 2026 scores and original chronology but change every date
    # to the 2027 fixture year, including availability and UTC timestamps.
    games = ledger()
    for g in games:
        for field in ("game_date", "available_date", "game_datetime"):
            if g[field]:
                g[field] = "2027" + g[field][4:]
    old = replay.read_json(ROOT / "data/archive/2026/standings.json")
    teams = {t["team_id"]: {k: t[k] for k in ("team_id", "team", "division", "division_name")}
             for t in old["views"]["overall"]["teams"]}
    for tid, t in teams.items():
        t["team"] = live.normalize_team_name(t["team"], tid, 2027)
    all_games = live.build_team_game_history(games, set(teams))
    half_counts = [{tid: {"games": sum(g["half"] == half for g in rows)}
                    for tid, rows in all_games.items()} for half in (1, 2)]
    # Construct the final archive endpoint through production view selection,
    # not the replay's own half partition or rating functions.
    selected = live.build_view_game_sets(all_games, *half_counts, 2)
    views = {}
    for key, chosen in selected.items():
        rows = live.build_base_view_teams(key, teams, {}, chosen)
        game_fp = live.build_game_fingerprint(key, chosen)
        input_fp = live.build_input_fingerprint(key, rows, game_fp)
        rows, _ = live.apply_power_index(key, rows, input_fp, {}, {})
        views[key] = {"teams": rows, "game_fingerprint": game_fp,
                      "input_fingerprint": input_fp, "model_signature_hash": live.power_model_signature_hash(key),
                      "unique_games_selected": live.unique_game_count(chosen)}
    output = root / "data/standings.json"
    source_hash = live.preserve_rating_model_source(output)
    final = {"season": 2027, "model_version": live.POWER_MODEL_VERSION, "views": views,
             "rating_model_source_sha256": source_hash,
             "playoff_forecast": {"status": "season_complete", "remaining_regular_season_games": 0},
             "season_state": {"first_half_complete": True, "active_half": 2},
             "validation": {"playoff_state_valid": True, "warnings": []}}
    history = root / "data/history/2027-09-19.json"
    history.parent.mkdir(parents=True)
    output.write_bytes(archive.compact(final))
    history.write_bytes(output.read_bytes())
    by_day = {}
    for g in games:
        raw = {"gamePk": g["game_pk"], "gameType": "R", "gameDate": g["game_datetime"],
               "gameNumber": g["game_number"], "status": {"abstractGameState": "Final"},
               "teams": {side: {"team": {"id": g[side + "_team_id"]}, "score": g[side + "_score"]}
                         for side in ("away", "home")}}
        if g["available_date"] > g["game_date"]:
            raw["resumeDate"] = g["available_date"]
        by_day.setdefault(g["game_date"], []).append(raw)
    payload = {"dates": [{"date": d, "games": rows} for d, rows in sorted(by_day.items())]}
    return final, payload


def tree_bytes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


class AnnualReviewTest(unittest.TestCase):
    def test_original_2026_replay_reproducible_byte_for_byte(self):
        source = replay.read_json(ROOT / "data/replay/2026/manifest.json")["source_url"]
        before = tree_bytes(ROOT / "data/replay/2026")
        with patch.object(replay, "fetch_schedule", return_value=(ledger(), source)):
            replay.generate(ROOT, 2026)
        self.assertEqual(before, tree_bytes(ROOT / "data/replay/2026"))

    def test_complete_annual_pipeline(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("archive", "replay"):
                shutil.copytree(ROOT / "data" / name, root / "data" / name)
            # Be robust when this test itself runs after future seasons exist.
            for name in ("archive", "replay"):
                directory = root / "data" / name
                for year in directory.iterdir():
                    if year.is_dir() and year.name.isdigit() and year.name != "2026":
                        shutil.rmtree(year)
                catalog = directory / "index.json"
                content = replay.read_json(catalog)
                content["seasons"] = [x for x in content["seasons"] if (x if isinstance(x, int) else x["season"]) == 2026]
                catalog.write_bytes(archive.compact(content))
            baseline = {name: tree_bytes(root / "data" / name / "2026") for name in ("archive", "replay")}
            catalog_path = root / "data/replay/index.json"
            catalog_path.write_bytes(catalog_path.read_bytes() + b"\n")
            original_catalog_bytes = catalog_path.read_bytes()
            final, payload = fixture(root)
            for args in [("init", "-q"), ("add", "."), ("-c", "user.email=test@example.com",
                         "-c", "user.name=Test", "commit", "-qm", "synthetic data")]:
                subprocess.run(["git", *args], cwd=root, check=True)
            with patch.object(replay.requests, "get") as get:
                replay.publish_pending(root)
                get.assert_not_called()  # unarchived season must not be published
            self.assertEqual(catalog_path.read_bytes(), original_catalog_bytes)
            self.assertFalse((root / "data/replay/2027").exists())
            self.assertTrue(archive.archive_completed(root, date(2027, 10, 1)))
            archive.write_catalog(root)
            frozen = root / "data/archive/2027/model.py"
            frozen_bytes = frozen.read_bytes()
            self.assertEqual(hashlib.sha256(frozen_bytes).hexdigest(), final["rating_model_source_sha256"])
            # Simulate later live source/formula edits. The archived model must
            # remain the only source of the replay's rating code.
            (root / "data/model_source.py").write_bytes(b"# next season model")
            frozen.write_bytes(frozen_bytes + b"\n# corrupted")
            with patch.object(replay.requests, "get") as get:
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    replay.publish_pending(root)
                get.assert_not_called()
            frozen.write_bytes(frozen_bytes)
            incomplete = copy.deepcopy(payload)
            incomplete["dates"][0]["games"].pop()
            with patch.object(replay.requests, "get") as get:
                get.return_value.json.return_value = incomplete
                with self.assertRaisesRegex(ValueError, "Incomplete schedule"):
                    replay.publish_pending(root)
            self.assertFalse((root / "data/replay/2027").exists())
            self.assertEqual(replay.read_json(root / "data/replay/index.json")["seasons"], [2026])
            expected_weights = live.power_weights_for_view("recent")
            with patch.object(replay.requests, "get") as get, patch.object(live, "RECENT_POWER_WEIGHTS", {"diff": 1, "win_pct": 0, "owp": 0}):
                get.return_value.json.return_value = payload
                replay.publish_pending(root)
                get.assert_called_once()
            dest = root / "data/replay/2027"
            manifest = replay.read_json(dest / "manifest.json")
            history = replay.read_json(dest / "history.json")
            self.assertEqual(manifest["model_signatures"]["recent"]["weights"], expected_weights)
            self.assertEqual(manifest["game_count"], len(ledger()))
            self.assertEqual(history["model_version"], final["model_version"])
            self.assertEqual(manifest["rating_model_source"]["sha256"], final["rating_model_source_sha256"])
            self.assertEqual(replay.read_json(root / "data/replay/index.json")["seasons"], [2027, 2026])
            self.assertEqual({t["team_id"]: t["team"] for t in history["teams"]}[440], "Ozarks Springbirds")
            self.assertEqual({t["team_id"]: t["team"] for t in history["teams"]}[3898], "Wichita Turbo Tubs")
            published = tree_bytes(root / "data/replay")
            with patch.object(replay.requests, "get") as get:
                replay.publish_pending(root)
                get.assert_not_called()
            self.assertEqual(published, tree_bytes(root / "data/replay"))
            for name in ("archive", "replay"):
                self.assertEqual(baseline[name], tree_bytes(root / "data" / name / "2026"))
            # Exercise the actual review renderer's data model and all existing
            # historical frontend tests against both generated catalog entries.
            if shutil.which("node"):
                subprocess.run(["node", "--test", "scripts/test_history_review.js"], cwd=ROOT,
                               env={**os.environ, "SEASON_REVIEW_TEST_ROOT": str(root)}, check=True)
            # A damaged existing review is not silently replaced or advertised
            # as a newly verified result.
            with (dest / "games.json").open("ab") as f:
                f.write(b" ")
            with patch.object(replay.requests, "get") as get:
                with self.assertRaisesRegex(ValueError, "Replay checksum mismatch"):
                    replay.publish_pending(root)
                get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
