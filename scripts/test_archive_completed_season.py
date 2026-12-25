import importlib.util
import hashlib
import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path

spec = importlib.util.spec_from_file_location("archive", Path(__file__).with_name("archive_completed_season.py"))
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)


MODEL_SOURCE = b"# example frozen rating model\n"
MODEL_HASH = hashlib.sha256(MODEL_SOURCE).hexdigest()


def fixture():
    teams = [{"team_id": i, "games": 138} for i in range(10)]
    return {"season": 2027, "rating_model_source_sha256": MODEL_HASH, "views": {view: {"teams": teams} for view in archive.VIEWS},
            "playoff_forecast": {"status": "season_complete", "remaining_regular_season_games": 0},
            "season_state": {"first_half_complete": True, "active_half": 2},
            "validation": {"playoff_state_valid": True, "warnings": []}}


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.live = self.root / "data/standings.json"
        self.history = self.root / "data/history/2027-09-19.json"
        self.history.parent.mkdir(parents=True)
        (self.live.parent / "model_source.py").write_bytes(MODEL_SOURCE)
        self.live.write_text(json.dumps(fixture(), indent=2))
        self.history.write_bytes(self.live.read_bytes())
        for args in [("init", "-q"), ("add", "."), ("-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-qm", "source")]:
            subprocess.run(["git", *args], cwd=self.root, check=True)

    def test_complete_archive_and_idempotence(self):
        raw = self.history.read_bytes()
        self.assertTrue(archive.archive_completed(self.root, date(2027, 10, 1)))
        dest = self.root / "data/archive/2027"
        manifest = archive.load(dest / "manifest.json")
        self.assertEqual(archive.load(dest / "standings.json"), fixture())
        self.assertEqual(manifest["snapshot_count"], 1)
        self.assertEqual((dest / "model.py").read_bytes(), MODEL_SOURCE)
        self.assertEqual(manifest["rating_model_source"]["sha256"], MODEL_HASH)
        self.assertFalse(self.history.exists())
        self.assertEqual(subprocess.check_output(["git", "show", manifest["source_commit"] + ":data/history/2027-09-19.json"], cwd=self.root), raw)
        self.assertFalse(archive.archive_completed(self.root, date(2027, 10, 2)))
        archive.write_catalog(self.root)
        self.assertEqual(archive.load(dest.parent / "index.json")["seasons"][0]["season"], 2027)

    def test_premature_or_invalid_archive(self):
        self.assertFalse(archive.archive_completed(self.root, date(2027, 9, 1)))
        data = fixture()
        data["views"]["overall"]["teams"][0]["games"] = 80
        self.live.write_text(json.dumps(data))
        self.assertFalse(archive.archive_completed(self.root, date(2027, 10, 1)))
        self.assertTrue(self.history.exists())

    def test_uncommitted_source_refused(self):
        self.history.write_text(json.dumps(fixture()))
        with self.assertRaises(ValueError):
            archive.archive_completed(self.root, date(2027, 10, 1))
        self.assertTrue(self.history.exists())
        self.assertFalse((self.root / "data/archive/2027").exists())

    def test_changed_model_source_refused(self):
        (self.live.parent / "model_source.py").write_bytes(b"other model")
        with self.assertRaises(ValueError):
            archive.archive_completed(self.root, date(2027, 10, 1))
        self.assertTrue(self.history.exists())
        self.assertFalse((self.root / "data/archive/2027").exists())

    def test_untracked_snapshot_refused(self):
        self.history.with_name("2027-09-20.json").write_bytes(self.history.read_bytes())
        with self.assertRaises(ValueError):
            archive.archive_completed(self.root, date(2027, 10, 1))
        self.assertTrue(self.history.exists())


if __name__ == "__main__":
    unittest.main()
