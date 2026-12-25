"""Reconstruct end-of-game-day ratings with each archived season's model.

Original published snapshots are never overwritten. Only write verified replay
files. Run from the repository root: python scripts/replay_season.py --pending
"""
import argparse
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import tempfile
import types

import requests
import model_2026 as model

VIEWS = tuple(model.VIEW_CONFIG)
STATS = ("wins", "losses", "rs", "ra")
FIELDS = ("team_id", "rank", "power_score", "raw_power_state", "smoothed_power_state",
          "games", "wins", "losses", "rs", "ra", "power_win_pct_num",
          "power_diff_per_game", "owp_num", "diff_score", "actual_win_score",
          "opponent_strength_score", "effective_games", "weighted_rs", "weighted_ra")
GAME_FIELDS = ("game_pk", "game_date", "available_date", "game_datetime", "game_number",
               "away_team_id", "home_team_id", "away_score", "home_score", "half")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def date_string(value, model=model):
    """Date-only strings are league dates; timestamps convert to Central time."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"Invalid date: {value!r}")
    if len(value) == 10:
        return date.fromisoformat(value).isoformat()
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.date().isoformat()
    return dt.astimezone(model.LEAGUE_TIMEZONE).date().isoformat()


def normalize_schedule(payload, ids, season, model=model):
    games = {}
    for block in payload.get("dates", []):
        for raw in block.get("games", []):
            if raw.get("gameType") != "R" or raw.get("status", {}).get("abstractGameState") != "Final":
                continue
            away, home = (raw.get("teams", {}).get(side, {}) for side in ("away", "home"))
            a, h = away.get("team", {}).get("id"), home.get("team", {}).get("id")
            if a not in ids or h not in ids:
                continue
            pk, a_score, h_score = raw.get("gamePk"), away.get("score"), home.get("score")
            require(type(pk) is int and a != h, "Invalid game identity")
            # The live updater excludes final-labelled records lacking a
            # complete score, but retains scored ties. Reconcile exact game
            # and input fingerprints below so no game can silently disappear.
            if a_score is None or h_score is None:
                print(f"Skipping final without complete score: gamePk={pk}; status={raw.get('status', {}).get('detailedState')}")
                continue
            require(type(a_score) is int and type(h_score) is int and min(a_score, h_score) >= 0,
                    f"Invalid score for {pk}: {a_score!r}, {h_score!r}")
            if a_score == h_score:
                print(f"Retaining scored tie: gamePk={pk}; score={a_score}-{h_score}")
            game_date = date_string(block["date"], model)
            available = [game_date]
            for key in ("officialDate", "gameDate", "resumeDate", "resumeGameDate", "resumptionDate", "rescheduleDate"):
                if raw.get(key):
                    available.append(date_string(raw[key], model))
            # The final schedule is retrospective. Honor any explicit resume
            # dates; never treat resumedFromDate/rescheduledFromDate as a finish.
            for key in ("resumedFromDate", "rescheduledFromDate"):
                if raw.get(key):
                    require(date_string(raw[key], model) <= max(available), f"Unresolved date for {pk}")
            require(game_date.startswith(str(season) + "-") and max(available).startswith(str(season) + "-"),
                    f"Out-of-season date for {pk}")
            game = {"game_pk": pk, "game_date": game_date, "available_date": max(available),
                    "game_datetime": raw.get("gameDate"), "game_number": raw.get("gameNumber", 1),
                    "away_team_id": a, "home_team_id": h, "away_score": a_score, "home_score": h_score}
            if pk in games:
                # The live updater takes the first scored final occurrence.
                # A resumption may repeat the same result on a later date.
                # Preserve original identity/order for fingerprint parity,
                # but release the score only at the latest known date.
                first = games[pk]
                identity = ("away_team_id", "home_team_id", "away_score", "home_score")
                require(all(first[k] == game[k] for k in identity),
                        f"Conflicting duplicate score/team for game {pk}: {first!r} versus {game!r}")
                if first != game:
                    print(f"Duplicate game {pk}: original={first['game_date']}, repeat={game['game_date']}, availability={max(first['available_date'], game['available_date'])}")
                first["available_date"] = max(first["available_date"], game["available_date"])
                continue
            games[pk] = game
    return sorted(games.values(), key=model.game_sort_key)


def fetch_schedule(season, ids, model=model):
    url = model.SCHEDULE_RANGE_URL.format(sport_id=model.SPORT_ID, league_id=model.LEAGUE_ID,
                                         start_date=f"{season}-01-01", end_date=f"{season}-12-31")
    response = requests.get(url, timeout=90)
    response.raise_for_status()
    return normalize_schedule(response.json(), ids, season, model), url


def archived_teams(archive, model=model):
    require(tuple(model.VIEW_CONFIG) == VIEWS, "Unsupported model views; replay schema requires review")
    require(set(archive.get("views", {})) == set(VIEWS), "Archive views do not match model")
    require(not model.power_model_signature("recent")["smoothing"]["enabled"],
            "Smoothed Recent requires a new review validation contract")
    teams = {t["team_id"]: {k: t[k] for k in ("team_id", "team", "division", "division_name")}
             for t in archive["views"]["overall"]["teams"]}
    require(len(teams) == 10 and all(type(tid) is int for tid in teams)
            and sum(t["division"] == "North" for t in teams.values()) == 5
            and sum(t["division"] == "South" for t in teams.values()) == 5,
            "Expected ten archived teams in two five-team divisions")
    signature = model.power_model_signature("recent")
    weighting = signature.get("recent_weighting", {})
    full, maximum = weighting.get("full_weight_games"), weighting.get("max_games")
    weights = signature.get("weights", {})
    require(type(full) is int and type(maximum) is int and 0 < full <= maximum
            and set(weights) == {"diff", "win_pct", "owp"}
            and all(isinstance(w, (int, float)) and math.isfinite(w) and w >= 0 for w in weights.values())
            and abs(sum(weights.values()) - 1) < 1e-6
            and signature.get("model_version") == model.POWER_MODEL_VERSION,
            "Recent model is incompatible with the review schema")
    for key in VIEWS:
        view = archive["views"][key]
        require({t["team_id"] for t in view["teams"]} == set(teams), f"Missing teams in {key}")
        require(view.get("model_signature_hash") == model.power_model_signature_hash(key),
                f"Model signature mismatch for {key}; replay must use archived model")
    return teams


def assign_halves(games, ids, first_counts, model=model):
    # Match the live updater's official per-team first-half game counts,
    # without using end-of-season wins/runs or ratings as historical inputs.
    histories = model.build_team_game_history(games, ids)
    first = {tid: {g["game_pk"] for g in histories[tid][:first_counts[tid]]} for tid in ids}
    for game in games:
        pk = game["game_pk"]
        a, h = game["away_team_id"], game["home_team_id"]
        require((pk in first[a]) == (pk in first[h]), f"Half membership conflicts for game {pk}")
        game["half"] = 1 if pk in first[a] else 2


def select_views(games, ids, model=model):
    overall = model.build_team_game_history(games, ids)
    return {"overall": overall,
            "first_half": model.build_team_game_history([g for g in games if g["half"] == 1], ids),
            "second_half": model.build_team_game_history([g for g in games if g["half"] == 2], ids),
            "recent": model.select_recent_games(overall)}


def rate_views(games, teams, previous, model=model):
    selected = select_views(games, set(teams), model)
    views = {}
    for key, history in selected.items():
        # A view which has not started is absent rather than fictitious 50s.
        if not any(history.values()):
            continue
        rows = model.build_base_view_teams(key, teams, {}, history)
        game_fp = model.build_game_fingerprint(key, history)
        input_fp = model.build_input_fingerprint(key, rows, game_fp)
        rows, _ = model.apply_power_index(key, rows, input_fp, previous, {})
        views[key] = {"game_fingerprint": game_fp, "input_fingerprint": input_fp,
                      "model_signature_hash": model.power_model_signature_hash(key), "teams": rows}
    return {"model_version": model.POWER_MODEL_VERSION, "views": views}


def verify_endpoint(final, archive, games, model=model):
    require(len(games) == archive["views"]["overall"]["unique_games_selected"], "Game count differs from archive")
    checks = {}
    for key in VIEWS:
        expected, actual = archive["views"][key], final["views"][key]
        require(expected["game_fingerprint"] == actual["game_fingerprint"], f"Game fingerprint mismatch: {key}")
        require(expected["input_fingerprint"] == actual["input_fingerprint"], f"Model input fingerprint mismatch: {key}")
        published = {row["team_id"]: row for row in expected["teams"]}
        deltas = []
        for row in actual["teams"]:
            old = published[row["team_id"]]
            require(all(row[k] == old[k] for k in STATS), f"Final totals differ: {key}/{row['team_id']}")
            require(abs(row["raw_power_state"] - old["raw_power_state"]) < 1e-8,
                    f"Final raw Power differs: {key}/{row['team_id']}")
            if key == "recent":
                fields = ("power_score", "games", "rank", "owp_num", "power_diff_per_game", "power_win_pct_num")
                require(all(row[k] == old[k] for k in fields), "Final Recent rating/input mismatch")
            deltas.append(abs(row["power_score"] - old["power_score"]))
        checks[key] = {"game_fingerprint": actual["game_fingerprint"],
                       "input_fingerprint": actual["input_fingerprint"], "team_totals_match": True,
                       "raw_power_matches": True, "max_abs_display_power_difference": round(max(deltas), 3)}
    return checks


def reconstruct(games, teams, model=model):
    """Recalculate once per available game day. Never consume future scores."""
    ordered = sorted(games, key=lambda g: (g["available_date"], model.game_sort_key(g)))
    dates = sorted({g["available_date"] for g in ordered})
    previous, prefix, timeline, cursor = {}, [], [], 0
    for day in dates:
        while cursor < len(ordered) and ordered[cursor]["available_date"] <= day:
            prefix.append(ordered[cursor])
            cursor += 1
        current = rate_views(prefix, teams, previous, model)
        timeline.append([day, len(prefix), *[
            [ [row.get(f) for f in FIELDS] for row in sorted(current["views"][key]["teams"], key=lambda r: r["team_id"])]
            if key in current["views"] else None for key in VIEWS
        ]])
        previous = current
    return timeline, previous


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def write_verified(dest, history, ledger, manifest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    payloads = {"history.json": compact(history), "games.json": compact(ledger)}
    manifest["files"] = {name: {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
                         for name, content in payloads.items()}
    payloads["manifest.json"] = compact(manifest)
    if dest.exists():
        require(set(p.name for p in dest.iterdir()) == set(payloads), f"Unexpected existing replay files in {dest}")
        require(all((dest / name).read_bytes() == content for name, content in payloads.items()),
                "Existing replay differs; review rather than overwrite")
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / dest.name
        stage.mkdir()
        for name, content in payloads.items():
            path = stage / name
            path.write_bytes(content)
            require(path.read_bytes() == content, "Write verification failed")
        stage.rename(dest)


def frozen_model(root, season, archive, archive_manifest):
    """Load only the model bytes bound to the archived final standings."""
    if season == 2026:
        return model, None
    metadata = archive_manifest.get("rating_model_source", {})
    digest = archive.get("rating_model_source_sha256")
    require(metadata.get("path") == "model.py" and isinstance(digest, str)
            and metadata.get("sha256") == digest, "Archived model provenance is missing")
    source = root / "data/archive" / str(season) / "model.py"
    raw = source.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, "Archived rating model checksum mismatch")
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    require(metadata.get("git_blob_sha") == blob, "Archived rating model Git blob mismatch")
    frozen = types.ModuleType(f"archived_rating_model_{season}")
    frozen.__file__ = str(source)
    # The code is a first-party, committed updater with a guarded main program.
    # Executing in a separate namespace cannot reuse the current model's globals.
    exec(compile(raw, str(source), "exec"), frozen.__dict__)
    return frozen, {"path": f"data/archive/{season}/model.py", "sha256": digest,
                    "source_commit": archive_manifest["source_commit"]}


def read_json(path):
    return json.loads(path.read_bytes())


def generate(root, season):
    archive_path = root / "data/archive" / str(season) / "standings.json"
    archive_bytes = archive_path.read_bytes()
    archive = json.loads(archive_bytes)
    archive_manifest = read_json(archive_path.with_name("manifest.json"))
    require(archive["season"] == season and archive_manifest.get("season") == season
            and archive_manifest.get("status") == "complete", "Archive year/status mismatch")
    require(archive["playoff_forecast"]["status"] == "season_complete", "Season not complete")
    rating_model, provenance = frozen_model(root, season, archive, archive_manifest)
    teams = archived_teams(archive, rating_model)
    games, source = fetch_schedule(season, set(teams), rating_model)
    require(len(games) == archive["views"]["overall"]["unique_games_selected"], "Incomplete schedule")
    first_counts = {row["team_id"]: row["games"] for row in archive["views"]["first_half"]["teams"]}
    assign_halves(games, set(teams), first_counts, rating_model)
    timeline, final = reconstruct(games, teams, rating_model)
    checks = verify_endpoint(final, archive, games, rating_model)
    require(len(timeline) > 1, "Review requires multiple completed game days")
    # The renderer expects these literal and weighted results for all
    # nonempty Recent rows. Reject incompatible future model schemas before
    # publishing rather than adding a broken review link.
    field = {key: i for i, key in enumerate(FIELDS)}
    for day in timeline:
        recent = day[2 + VIEWS.index("recent")]
        require(isinstance(recent, list) and len(recent) == 10, "Incomplete Recent review rows")
        for row in recent:
            if row[field["games"]] > 0:
                numeric = ("power_win_pct_num", "power_diff_per_game", "owp_num",
                           "diff_score", "actual_win_score", "opponent_strength_score",
                           "effective_games", "weighted_rs", "weighted_ra")
                require(all(isinstance(row[field[k]], (float, int)) and math.isfinite(row[field[k]])
                            for k in numeric) and row[field["effective_games"]] > 0,
                        "Recent review inputs are missing or invalid")
    history = {"schema_version": 1, "season": season, "model_version": rating_model.POWER_MODEL_VERSION,
               "teams": [teams[k] for k in sorted(teams)], "view_order": VIEWS, "row_fields": FIELDS,
               "day_fields": ["date", "completed_games", *VIEWS], "days": timeline}
    ledger = {"schema_version": 1, "season": season, "fields": GAME_FIELDS,
              "games": [[game.get(key) for key in GAME_FIELDS] for game in games]}
    manifest = {"schema_version": 1, "season": season, "status": "verified",
                "source_url": source, "archived_standings_sha256": hashlib.sha256(archive_bytes).hexdigest(),
                "model_signatures": {key: rating_model.power_model_signature(key) for key in VIEWS},
                "game_count": len(games), "game_days": len(timeline), "first_date": timeline[0][0],
                "last_date": timeline[-1][0], "endpoint_validation": checks,
                "method": "Retrospective end-of-day replay; original published snapshots remain separate. "
                          "No future score enters earlier calculations. Half membership follows archived official game counts. "
                          "Smoothing updates once per completed game day and starts with the current raw model. "
                          "Final displayed smoothed values can differ from the original changing-model season.",
                "limitations": "Final schedule is not a vintage feed. Known resume/reschedule dates are respected; "
                               "unrecorded suspension completion times, retrospective corrections and intraday results "
                               "cannot be reconstructed exactly. Future-game backtests must use strictly prior dates. "
                               "This dataset does not reconstruct playoff odds."}
    if provenance is not None:
        manifest["rating_model_source"] = provenance
        manifest["method"] = ("Retrospective end-of-day replay using the final archived season's exact rating model "
                              "for all dates; original published snapshots remain separate. "
                              "No future score enters earlier calculations. Half membership follows archived official game counts. "
                              "Smoothing updates once per completed game day. Final displayed smoothed values may differ "
                              "if the live model evolved or results became available at different times.")
    write_verified(root / "data/replay" / str(season), history, ledger, manifest)
    print(f"Verified {season}: {len(games)} games, {len(timeline)} game days")
    print(json.dumps(checks, indent=2))


def verify_published(root, season):
    """Before advertising a review, bind every published file to its archive."""
    dest = root / "data/replay" / str(season)
    archive_path = root / "data/archive" / str(season) / "standings.json"
    manifest = read_json(dest / "manifest.json")
    archive_bytes = archive_path.read_bytes()
    archive = json.loads(archive_bytes)
    archive_meta = read_json(archive_path.with_name("manifest.json"))
    require(manifest.get("schema_version") == 1 and manifest.get("status") == "verified"
            and manifest.get("season") == archive.get("season") == archive_meta.get("season") == season
            and archive_meta.get("status") == "complete", f"Invalid replay/archive manifest for {season}")
    require(manifest["archived_standings_sha256"] == hashlib.sha256(archive_bytes).hexdigest(),
            f"Replay archive checksum mismatch for {season}")
    require(set(manifest.get("files", {})) == {"history.json", "games.json"}, "Unexpected replay file manifest")
    for name, meta in manifest["files"].items():
        raw = (dest / name).read_bytes()
        require(len(raw) == meta["bytes"] and hashlib.sha256(raw).hexdigest() == meta["sha256"],
                f"Replay checksum mismatch: {season}/{name}")
        item = json.loads(raw)
        require(item.get("schema_version") == 1 and item.get("season") == season,
                "Replay file schema/season mismatch")
    for key in VIEWS:
        sig = manifest["model_signatures"][key]
        digest = hashlib.sha256(json.dumps(sig, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        expected = archive["views"][key]
        endpoint = manifest["endpoint_validation"][key]
        require(digest == expected["model_signature_hash"]
                and endpoint["game_fingerprint"] == expected["game_fingerprint"]
                and endpoint["input_fingerprint"] == expected["input_fingerprint"]
                and endpoint["team_totals_match"] is True and endpoint["raw_power_matches"] is True,
                f"Replay endpoint/model binding mismatch: {season}/{key}")
    if season >= 2027:
        provenance = manifest.get("rating_model_source", {})
        expected = archive_meta.get("rating_model_source", {})
        raw = (archive_path.parent / "model.py").read_bytes()
        require(provenance.get("path") == f"data/archive/{season}/model.py"
                and provenance.get("source_commit") == archive_meta["source_commit"]
                and provenance.get("sha256") == expected.get("sha256") == archive["rating_model_source_sha256"]
                == hashlib.sha256(raw).hexdigest(), f"Archived model binding mismatch: {season}")


def publish_pending(root):
    """Generate each missing completed review; publish catalog only after verification."""
    catalog_path = root / "data/replay/index.json"
    catalog = read_json(catalog_path)
    archive_catalog = read_json(root / "data/archive/index.json")
    require(catalog.get("schema_version") == archive_catalog.get("schema_version") == 1,
            "Unsupported season catalog")
    years = [item["season"] for item in archive_catalog["seasons"]]
    existing = catalog["seasons"]
    require(all(type(y) is int and 2026 <= y <= 2099 for y in years + existing)
            and len(set(years)) == len(years) and len(set(existing)) == len(existing)
            and set(existing) <= set(years), "Invalid archived/replay season list")
    for year in existing:
        verify_published(root, year)
    for year in sorted(set(years) - set(existing)):
        dest = root / "data/replay" / str(year)
        if not dest.exists():
            generate(root, year)
        verify_published(root, year)
    updated_years = sorted(years, reverse=True)
    if existing != updated_years:
        updated = compact({"schema_version": 1, "seasons": updated_years})
        with tempfile.TemporaryDirectory(dir=catalog_path.parent) as tmp:
            staged = Path(tmp) / "index.json"
            staged.write_bytes(updated)
            staged.replace(catalog_path)
    print(f"Available verified season reviews: {sorted(years, reverse=True)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("season", type=int, nargs="?")
    parser.add_argument("--pending", action="store_true", help="Generate all missing reviews of completed archives")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.pending and args.season is None:
        publish_pending(root)
    elif not args.pending and args.season is not None and 2026 <= args.season <= 2099:
        generate(root, args.season)
    else:
        parser.error("Provide a completed season (2026–2099) or --pending")


if __name__ == "__main__":
    main()
