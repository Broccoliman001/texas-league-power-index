"""Freeze completed regular seasons before the live updater overwrites them.
Only committed source files are removed; their exact bytes remain in Git.
Run from the repository root with a clean checkout.
"""
import hashlib
import json
import re
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

VIEWS = ("overall", "first_half", "second_half", "recent")


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def load(path):
    return json.loads(path.read_bytes())


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def complete(data, today):
    season = data.get("season")
    if type(season) is not int or not 2000 <= season <= today.year:
        return False
    # Texas League regular seasons finish in September. Fail closed if the
    # forecast has no remaining games because of an incomplete API response.
    if today < date(season, 10, 1):
        return False
    forecast = data.get("playoff_forecast", {})
    state = data.get("season_state", {})
    validation = data.get("validation", {})
    views = data.get("views", {})
    if not (forecast.get("status") == "season_complete"
            and forecast.get("remaining_regular_season_games") == 0
            and state.get("first_half_complete") is True
            and state.get("active_half") == 2
            and validation.get("playoff_state_valid") is True
            and not validation.get("warnings")):
        return False
    if any(len(views.get(key, {}).get("teams", [])) != 10 for key in VIEWS):
        return False
    teams = views["overall"]["teams"]
    # Conservative completeness guard; shortened seasons require review.
    return len({team.get("team_id") for team in teams}) == 10 and all(
        isinstance(team.get("games"), int) and team["games"] >= 120 for team in teams
    )


def write_catalog(root):
    archive = root / "data/archive"
    archive.mkdir(parents=True, exist_ok=True)
    entries = []
    for path in sorted(archive.glob("*/manifest.json")):
        item = load(path)
        year = item.get("season")
        if (type(year) is not int or str(year) != path.parent.name
                or item.get("status") != "complete"
                or not path.with_name("standings.json").is_file()
                or not re.fullmatch(r"[0-9a-f]{40}", item.get("source_commit", ""))):
            raise ValueError(f"Invalid archive manifest: {path}")
        if load(path.with_name("standings.json")).get("season") != year:
            raise ValueError(f"Archive season mismatch: {path}")
        entries.append({"season": year, "source_commit": item["source_commit"]})
    target = archive / "index.json"
    content = compact({"schema_version": 1, "seasons": sorted(entries, key=lambda item: item["season"], reverse=True)})
    if not target.exists() or target.read_bytes() != content:
        target.write_bytes(content)


def archive_completed(root, today):
    root = root.resolve()
    live = root / "data/standings.json"
    if not live.is_file():
        return False
    final = load(live)
    season = final.get("season")
    if not complete(final, today):
        return False
    dest = root / "data/archive" / str(season)
    if dest.exists():
        # Existing archives are immutable. Never delete residual files here.
        return False
    commit = git(root, "rev-parse", "HEAD")
    tracked = {}
    listing = git(root, "ls-tree", "-r", "-l", commit, "--", "data/history", "data/standings.json", "data/model_source.py")
    for line in listing.splitlines():
        meta, name = line.split("\t", 1)
        _, kind, sha, size = meta.split()
        if kind != "blob":
            raise ValueError(f"Unexpected tree entry: {line}")
        tracked[name] = (sha, int(size))
    history = sorted((root / "data/history").glob("*.json"))
    local_paths = {p.relative_to(root).as_posix() for p in history}
    if local_paths != {name for name in tracked if name.startswith("data/history/")}:
        raise ValueError("History does not match committed source; refusing to archive")
    if not history:
        raise ValueError("No historical snapshots to archive")
    snapshots = []
    for path in [live, *history]:
        name = path.relative_to(root).as_posix()
        sha, size = tracked[name]
        if path.stat().st_size != size or git(root, "hash-object", "--", name) != sha:
            raise ValueError(f"Uncommitted changes in {name}")
        if path != live:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", path.name) or load(path).get("season") != season:
                raise ValueError(f"Unrecognized season snapshot: {name}")
            snapshots.append([path.name, sha, size])
    # Capture the updater that actually wrote the final snapshot, not a
    # potentially revised updater checked out later in the offseason.
    source_bytes = None
    source_meta = None
    if season >= 2027:
        model_path = root / "data/model_source.py"
        digest = final.get("rating_model_source_sha256")
        source = tracked.get("data/model_source.py")
        if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or not model_path.is_file() or source is None):
            raise ValueError("Final snapshot has no committed rating model source")
        source_bytes = model_path.read_bytes()
        if (len(source_bytes) != source[1]
                or git(root, "hash-object", "--", "data/model_source.py") != source[0]
                or hashlib.sha256(source_bytes).hexdigest() != digest):
            raise ValueError("Final snapshot rating model source does not match committed bytes")
        source_meta = {"path": "model.py", "sha256": digest, "git_blob_sha": source[0]}
    manifest = {"schema_version": 1, "season": season, "status": "complete",
                "scope": "regular-season standings and qualification; championship results not included",
                "storage": "git-native lossless archive; source commit is retained in main history",
                "source_commit": commit, "first_snapshot": history[0].stem, "last_snapshot": history[-1].stem,
                "snapshot_count": len(snapshots), "original_snapshot_bytes": sum(s[2] for s in snapshots),
                "final_source": "data/standings.json", "final_source_blob": tracked["data/standings.json"][0],
                "final_last_updated": final.get("last_updated"), "snapshot_fields": ["filename", "git_blob_sha", "bytes"],
                "snapshots": snapshots, "model_note": "Original published model versions retained; no consistent-model replay."}
    if source_meta is not None:
        manifest["rating_model_source"] = source_meta
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        stage = Path(temp) / str(season)
        stage.mkdir()
        (stage / "standings.json").write_bytes(compact(final))
        (stage / "manifest.json").write_bytes(compact(manifest))
        if source_bytes is not None:
            (stage / "model.py").write_bytes(source_bytes)
            if (stage / "model.py").read_bytes() != source_bytes:
                raise ValueError("Archived model verification failed")
        if load(stage / "standings.json") != final or load(stage / "manifest.json") != manifest:
            raise ValueError("Archive verification failed")
        stage.rename(dest)
    # Data is already committed and the compact archive verified. The workflow
    # commits the archive and removals together; a failed job commits neither.
    for path in history:
        path.unlink()
    print(f"Archived {season}: {len(snapshots)} source snapshots at {commit}")
    return True


if __name__ == "__main__":
    root = Path.cwd()
    archive_completed(root, datetime.now(ZoneInfo("America/Chicago")).date())
    write_catalog(root)
