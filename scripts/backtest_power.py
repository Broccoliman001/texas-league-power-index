"""Chronological research backtest; never changes live model configuration.

2024 -> 2025, 2024+2025 -> 2026, plus 2026 first -> second half.
Historical seasons must reconcile with official final split standings.
"""
import hashlib
import json
import math
import random
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean

import replay_season as replay
import model_2026 as model

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research" / "phase3"
CURRENT = (0.50, 0.25, 0.25)
DEFAULT_WINDOW = (18, 30)
WEIGHTS = {
    "current": CURRENT,
    "reduced_owp": (0.60, 0.25, 0.15),
    "no_owp": (0.65, 0.35, 0.0),
    "rd_heavy": (0.70, 0.20, 0.10),
    "balanced": (0.40, 0.40, 0.20),
}
CANDIDATES = {"home_only": {"view": "home"},
              "overall_win_pct": {"view": "overall", "stat": "win"},
              "overall_run_diff": {"view": "overall", "stat": "diff"},
              "overall_pythag": {"view": "overall", "stat": "pythag"},
              "recent_win_pct": {"view": "recent", "stat": "win"},
              "recent_run_diff": {"view": "recent", "stat": "diff"}}
for view in ("overall", "recent"):
    for name, weights in WEIGHTS.items():
        CANDIDATES[f"{view}_{name}"] = {"view": view, "weights": weights}
for previous in (0.25, 0.50, 0.75, 0.90):
    CANDIDATES[f"overall_smooth_{int(previous*100)}"] = {"view": "overall", "weights": CURRENT, "smooth": previous}
for view in ("overall", "recent"):
    for lo, hi in ((0.40, 0.60), (0.475, 0.525)):
        CANDIDATES[f"{view}_owp_{lo:g}_{hi:g}"] = {"view": view, "weights": CURRENT, "bounds": (lo, hi)}
    CANDIDATES[f"{view}_z_components"] = {"view": view, "weights": CURRENT, "normalization": "z"}
for full, maximum in ((12, 24), (24, 24), (24, 42), (6, 18), (30, 30)):
    CANDIDATES[f"recent_window_{full}_{maximum}"] = {"view": "recent", "weights": CURRENT, "window": (full, maximum)}
for prior in (0, 30):
    CANDIDATES[f"overall_prior_{prior}"] = {"view": "overall", "weights": CURRENT, "prior": prior}
for half in (0.0, 0.35, 0.70):
    # The remainder is divided equally between Overall and Recent.
    CANDIDATES[f"blend_half_{int(100*half)}"] = {"view": "blend", "weights": CURRENT, "half_weight": half}
CANDIDATES["active_half_current"] = {"view": "active", "weights": CURRENT}
CANDIDATES["live_matchup_extended"] = {"view": "blend", "weights": CURRENT, "half_weight": .70, "prior": 0, "fixed": True}
# Follow-up ablations motivated by the initial results. Hold the 2:1 run
# differential to winning percentage ratio constant, varying only OWP's share.
# These are exploratory and excluded from the original 2025 model selection.
for view in ("overall", "recent"):
    for weight in (0.0, .10, .15):
        CANDIDATES[f"{view}_owp_ablation_{int(100*weight)}"] = {
            "view": view, "weights": ((1-weight)*2/3, (1-weight)/3, weight), "followup": True
        }


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def archive_2026():
    root = ROOT / "data/replay/2026"
    manifest = read(root / "manifest.json")
    check(manifest["status"] == "verified", "2026 replay is not verified")
    for filename, meta in manifest["files"].items():
        raw = (root / filename).read_bytes()
        check(len(raw) == meta["bytes"] and hashlib.sha256(raw).hexdigest() == meta["sha256"], f"Replay checksum mismatch: {filename}")
    for key in replay.VIEWS:
        check(manifest["model_signatures"][key] == json.loads(json.dumps(model.power_model_signature(key))),
              f"2026 archived model changed: {key}")
    ledger, hist = read(root / "games.json"), read(root / "history.json")
    games = [dict(zip(ledger["fields"], row)) for row in ledger["games"]]
    teams = {row["team_id"]: row for row in hist["teams"]}
    check(len(games) == manifest["game_count"] and len({g["game_pk"] for g in games}) == len(games), "2026 game count mismatch")
    return games, teams, {"source": manifest["source_url"], "validation": "verified replay checksums and archived model signatures", "game_count": len(games)}, hist


def earlier_season(year):
    cache = OUT / f"games-{year}.json"
    if cache.exists():
        value = read(cache)
        check(value["year"] == year and value["validation"]["status"] == "verified", "Invalid cached season")
        check(hashlib.sha256(json.dumps(value["games"], separators=(",", ":")).encode()).hexdigest() == value["validation"]["ledger_sha256"], "Historical cache checksum mismatch")
        return [dict(zip(value["fields"], row)) for row in value["games"]], {t["team_id"]: t for t in value["teams"]}, value["validation"]
    official = {key: model.build_standings_lookup(model.fetch_standings(year, kind, required=True))
                for key, kind in (("overall", "regularSeason"), ("first_half", "firstHalf"), ("second_half", "secondHalf"))}
    teams = {tid: {k: row[k] for k in ("team_id", "team", "division", "division_name")}
             for tid, row in official["overall"].items()}
    check(len(teams) == 10 and all(set(v) == set(teams) for v in official.values()), f"{year}: incomplete standings")
    for rows in official.values():
        check(all("runsScored" in v["raw"] and "runsAllowed" in v["raw"] for v in rows.values()), f"{year}: missing official run totals")
    games, source = replay.fetch_schedule(year, set(teams))
    replay.assign_halves(games, set(teams), {tid: row["games"] for tid, row in official["first_half"].items()})
    views = replay.select_views(games, set(teams))
    for key, rows in official.items():
        warnings = model.validate_game_selection_against_official(key, views[key], rows)
        check(not warnings, f"{year}: " + "; ".join(warnings))
    check(all(t["games"] >= 120 for t in official["overall"].values()), f"{year}: incomplete regular season")
    ledger = [[g.get(k) for k in replay.GAME_FIELDS] for g in games]
    meta = {"status": "verified", "source": source, "game_count": len(games),
            "validation": "all ten teams' W/L/RS/RA reconcile with official overall and both half standings",
            "ledger_sha256": hashlib.sha256(json.dumps(ledger, separators=(",", ":")).encode()).hexdigest(),
            "standings_urls": [model.build_standings_url(year, k) for k in ("regularSeason", "firstHalf", "secondHalf")]}
    dump(cache, {"year": year, "teams": list(teams.values()), "fields": replay.GAME_FIELDS, "games": ledger, "validation": meta})
    return games, teams, meta


def z(values):
    return model.standardize_team_values(values)


def normalized_scores(rows, cfg):
    diff = {r["team_id"]: model.get_power_diff_per_game(r) for r in rows}
    win = {r["team_id"]: model.get_power_win_pct_num(r) for r in rows}
    owp = {r["team_id"]: r["owp_num"] for r in rows}
    stat = cfg.get("stat")
    if stat == "win":
        return win
    if stat == "diff":
        return diff
    if stat == "pythag":
        return {r["team_id"]: (r["rs"]**1.83 / (r["rs"]**1.83 + r["ra"]**1.83)
                if r["rs"] or r["ra"] else .5) for r in rows}
    if cfg.get("normalization") == "z":
        a, b, c = z(diff), z(win), z(owp)
    else:
        lo, hi = cfg.get("bounds", (.45, .55))
        a = {k: model.normalize(v, list(diff.values())) for k, v in diff.items()}
        b = {k: model.normalize(v, list(win.values())) for k, v in win.items()}
        c = {k: model.normalize_bounded(v, lo, hi) for k, v in owp.items()}
    w = cfg.get("weights", CURRENT)
    return {k: w[0]*a[k]+w[1]*b[k]+w[2]*c[k] for k in diff}


def window_rows(history, teams, window):
    old = model.RECENT_FULL_WEIGHT_GAMES, model.RECENT_MAX_GAMES
    try:
        model.RECENT_FULL_WEIGHT_GAMES, model.RECENT_MAX_GAMES = window
        return model.build_base_view_teams("recent", teams, {}, model.select_recent_games(history, window[1]))
    finally:
        model.RECENT_FULL_WEIGHT_GAMES, model.RECENT_MAX_GAMES = old


def day_signals(prefix, teams, states):
    views = replay.select_views(prefix, set(teams))
    base = {key: model.build_base_view_teams(key, teams, {}, history) for key, history in views.items()}
    windows = {DEFAULT_WINDOW: base["recent"]}
    for cfg in CANDIDATES.values():
        w = cfg.get("window", DEFAULT_WINDOW)
        if w not in windows:
            windows[w] = window_rows(views["overall"], teams, w)
    n = {r["team_id"]: r["games"] for r in base["overall"]}
    strengths = {}
    for name, cfg in CANDIDATES.items():
        view = cfg["view"]
        if view == "home":
            strengths[name] = {tid: 0.0 for tid in teams}
            continue
        if view in ("blend", "active"):
            raw = {v: z(normalized_scores(base[v], {**cfg, 'weights': cfg.get('recent_weights', cfg.get('weights', CURRENT))} if v == 'recent' else cfg)) for v in replay.VIEWS}
            for half in (1, 2):
                active = "first_half" if half == 1 else "second_half"
                if view == "active":
                    values = raw[active]
                else:
                    h = cfg["half_weight"]
                    values = {tid: h*raw[active][tid]+(1-h)/2*(raw["recent"][tid]+raw["overall"][tid]) for tid in teams}
                prior = cfg.get("prior", 15)
                strengths[f"{name}:{half}"] = {tid: values[tid]*shrink(n[tid], prior) for tid in teams}
            continue
        rows = windows[cfg.get("window", DEFAULT_WINDOW)] if view == "recent" else base[view]
        values = normalized_scores(rows, cfg)
        if cfg.get("smooth"):
            old = states.get(name)
            w = cfg["smooth"]
            if old is not None:
                values = {tid: w*old[tid]+(1-w)*values[tid] for tid in teams}
            states[name] = values
        values = z(values)
        prior = cfg.get("prior", 15)
        strengths[name] = {tid: values[tid]*shrink(n[tid], prior) for tid in teams}
    # Expose raw reference values to verify parity with the Phase 2 dataset.
    reference = {v: normalized_scores(base[v], {"weights": CURRENT}) for v in replay.VIEWS}
    return strengths, model.estimate_home_field_advantage(prefix)["home_logit"], reference


def shrink(n, prior):
    return n/(n+prior) if n+prior > 0 else 0.0


def observations(games, teams, verify_history=None):
    # Scores become available only after their availability date. A delayed
    # game is predicted at its original start date and never feeds itself.
    ordered = sorted(games, key=lambda g: (g["available_date"], model.game_sort_key(g)))
    start = defaultdict(list)
    for game in games:
        if game["home_score"] != game["away_score"]:
            start[game["game_date"]].append(game)
    history_index = {d[0]: d for d in verify_history["days"]} if verify_history else {}
    row_index = {k:i for i,k in enumerate(verify_history["row_fields"])} if verify_history else {}
    dates = sorted(set(start) | {g["available_date"] for g in games})
    cursor, prefix, state, features, home_logit, result = 0, [], {}, {}, 0.0, []
    checked = 0
    for day in dates:
        for g in sorted(start[day], key=model.game_sort_key):
            x = {}
            for name, cfg in CANDIDATES.items():
                key = f"{name}:{g['half']}" if cfg["view"] in ("active", "blend") else name
                values = features.get(key, {})
                x[name] = values.get(g["home_team_id"], 0.0) - values.get(g["away_team_id"], 0.0)
            result.append({"game": g, "y": int(g["home_score"] > g["away_score"]), "x": x, "home_logit": home_logit})
        before = cursor
        while cursor < len(ordered) and ordered[cursor]["available_date"] == day:
            prefix.append(ordered[cursor])
            cursor += 1
        if cursor != before:
            features, home_logit, reference = day_signals(prefix, teams, state)
            if day in history_index:
                snapshot = history_index[day]
                for vi, v in enumerate(verify_history["view_order"], 2):
                    if snapshot[vi] is not None:
                        for row in snapshot[vi]:
                            check(abs(reference[v][row[0]] - row[row_index["raw_power_state"]]) < 1e-8, f"Phase 2 raw Power parity failed: {day}/{v}/{row[0]}")
                            checked += 1
    if verify_history:
        expected = sum(len(rows) for day in verify_history["days"] for rows in day[2:] if rows)
        check(checked == expected, "Not all Phase 2 rating rows reconciled")
    return result, checked


def sigmoid(x):
    return model.logistic(x)


def fit(rows, name):
    # Ridge logistic calibration on training games ONLY. Non-negative slope
    # prevents a strong team being penalized merely for its rating.
    if CANDIDATES[name].get("fixed"):
        return {"fixed": True, "slope": model.PLAYOFF_FORECAST_LOGIT_PER_Z}
    a = b = 0.0
    ridge = .5
    for _ in range(60):
        ga, gb, aa, bb, ab = -ridge*a, -ridge*b, ridge, ridge, 0.0
        for row in rows:
            x, y = row["x"][name], row["y"]
            p = sigmoid(a+b*x)
            v = p*(1-p)
            ga += y-p
            gb += (y-p)*x
            aa += v
            bb += v*x*x
            ab += v*x
        det = aa*bb-ab*ab
        da, db = (bb*ga-ab*gb)/det, (aa*gb-ab*ga)/det
        a_new, b_new = a+da, max(0.0, b+db)
        if b_new == 0.0:
            # Optimize intercept conditional on boundary slope = 0.
            a_new = a + ga/aa
        if abs(a_new-a)+abs(b_new-b) < 1e-10:
            a,b = a_new,b_new
            break
        a,b = a_new,b_new
    return {"intercept": a, "slope": b}


def predict(row, name, coeff):
    if coeff.get("fixed"):
        p = sigmoid(row["home_logit"] + coeff["slope"]*row["x"][name])
        return min(.8, max(.2,p))
    return min(.999,max(.001,sigmoid(coeff["intercept"] + coeff["slope"]*row["x"][name])))


def loss(p,y):
    return -(y*math.log(p)+(1-y)*math.log(1-p))


def pearson(x,y):
    if not x or len(x) != len(y):
        return None
    mx,my = mean(x),mean(y)
    dx,dy = [v-mx for v in x],[v-my for v in y]
    denom = math.sqrt(sum(v*v for v in dx)*sum(v*v for v in dy))
    return sum(a*b for a,b in zip(dx,dy))/denom if denom else None


def metrics(rows, name, coeff):
    ps = [predict(row,name,coeff) for row in rows]
    ys = [row["y"] for row in rows]
    buckets=[]
    for low,high in ((0,.4),(.4,.45),(.45,.5),(.5,.55),(.55,.6),(.6,1.00001)):
        sample=[(p,y) for p,y in zip(ps,ys) if low<=p<high]
        if sample:
            buckets.append({"n":len(sample),"mean_probability":mean(p for p,y in sample),"home_win_rate":mean(y for p,y in sample)})
    return {"n":len(rows),"log_loss":mean(loss(p,y) for p,y in zip(ps,ys)),
            "brier":mean((p-y)**2 for p,y in zip(ps,ys)),
            "accuracy":mean(.5 if p==.5 else int((p>.5)==bool(y)) for p,y in zip(ps,ys)),
            "mean_probability":mean(ps),"home_win_rate":mean(ys),
            "run_margin_correlation":pearson([row["x"][name] for row in rows],
                [row["game"]["home_score"]-row["game"]["away_score"] for row in rows]),
            "calibration":buckets}


def block_metrics(rows,name,coeff):
    # Approximate series: same home/away matchup and ISO week, >=3 games.
    # Predict at first game, hold its information set fixed throughout block.
    groups=defaultdict(list)
    for r in rows:
        g=r["game"]
        d=date.fromisoformat(g["game_date"]).isocalendar()
        groups[(d.year,d.week,g["home_team_id"],g["away_team_id"],g["half"])].append(r)
    values, xs, margins=[],[],[]
    for group in groups.values():
        if len(group)<3:
            continue
        first=min(group,key=lambda r:model.game_sort_key(r["game"]))
        p=predict(first,name,coeff)
        n=len(group)
        probs=[0.0,0.0,0.0]
        for wins in range(n+1):
            probs[0 if wins*2<n else 1 if wins*2==n else 2]+=math.comb(n,wins)*p**wins*(1-p)**(n-wins)
        actual=sum(r["y"] for r in group)
        outcome=0 if 2*actual<n else 1 if 2*actual==n else 2
        values.append(-math.log(max(probs[outcome],1e-12)))
        xs.append(first["x"][name])
        margins.append(mean(r["game"]["home_score"]-r["game"]["away_score"] for r in group))
    return {"n_blocks":len(values),"three_way_log_loss":mean(values) if values else None,
            "future_block_run_margin_correlation":pearson(xs,margins)}


def evaluate(train,test):
    check(bool(train) and bool(test), "Empty training/test set")
    results={}
    for name in CANDIDATES:
        coeff=fit(train,name)
        results[name]={"coefficients":coeff,"train_log_loss":metrics(train,name,coeff)["log_loss"],
                       "test":metrics(test,name,coeff),"weekly_matchup_blocks":block_metrics(test,name,coeff)}
    return results


def bootstrap(test, results, a, b, draws=1500):
    # Paired ISO-week block bootstrap; negative difference favors candidate a.
    by_week=defaultdict(list)
    for r in test:
        d=date.fromisoformat(r["game"]["game_date"]).isocalendar()
        by_week[(d.year,d.week)].append(loss(predict(r,a,results[a]["coefficients"]),r["y"])-
                                         loss(predict(r,b,results[b]["coefficients"]),r["y"]))
    groups=list(by_week.values())
    if len(groups)<2:
        return None
    rng=random.Random(202603)
    samples=[]
    for _ in range(draws):
        sample=[rng.choice(groups) for _ in groups]
        samples.append(sum(map(sum,sample))/sum(map(len,sample)))
    samples.sort()
    return {"candidate":a,"reference":b,"difference":mean(v for g in groups for v in g),
            "ci95":[samples[int(.025*draws)],samples[int(.975*draws)]],
            "weeks":len(groups),"draws":draws}


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    seasons, validation, failures = {},{},{}
    for year in (2024,2025):
        try:
            games,teams,meta=earlier_season(year)
            seasons[year],_=observations(games,teams)
            validation[year]=meta
            print(f"{year}: verified {len(games)} games",flush=True)
        except Exception as exc:
            failures[year]=str(exc)
            print(f"{year} unavailable: {exc}",flush=True)
    games,teams,meta,hist=archive_2026()
    seasons[2026],checked=observations(games,teams,hist)
    validation[2026]={**meta,"raw_rating_rows_reconciled":checked}
    check(len(seasons[2026])==686,"2026 decided game count mismatch")
    splits={}
    half_train=[r for r in seasons[2026] if r["game"]["half"]==1]
    half_test=[r for r in seasons[2026] if r["game"]["half"]==2]
    # No result available after the start of the test period can enter calibration.
    cutoff=min(r["game"]["game_date"] for r in half_test)
    half_train=[r for r in half_train if r["game"]["available_date"]<cutoff]
    splits["2026_first_to_second_half"]=(half_train,half_test)
    if 2024 in seasons and 2025 in seasons:
        splits["2024_to_2025"]=(seasons[2024],seasons[2025])
    prior=[r for y in (2024,2025) if y in seasons for r in seasons[y]]
    if prior:
        splits["prior_seasons_to_2026"]=(prior,seasons[2026])
    outcomes={}
    for key,(train,test) in splits.items():
        check(max(r["game"]["available_date"] for r in train)<min(r["game"]["game_date"] for r in test), f"Temporal overlap: {key}")
        results=evaluate(train,test)
        outcomes[key]={"train_games":len(train),"test_games":len(test),"models":results}
        print(f"{key}: {len(train)} train, {len(test)} test",flush=True)
    # Choose using 2025 alone, not the 2026 test results. The 2026 within-season
    # split was exploratory before this script, so independent prospective
    # 2027 validation is still necessary.
    if "2024_to_2025" in outcomes:
        select=outcomes["2024_to_2025"]["models"]
        selected=min((k for k in select if not CANDIDATES[k].get("followup")),key=lambda k:select[k]["test"]["log_loss"])
        target="prior_seasons_to_2026"
        test=splits[target][1]
        result=outcomes[target]["models"]
        paired=[bootstrap(test,result,selected,ref) for ref in ("overall_current","overall_win_pct","live_matchup_extended")]
    else:
        selected=None
        target="2026_first_to_second_half"
        result=outcomes[target]["models"]
        test=splits[target][1]
        paired=[bootstrap(test,result,"overall_win_pct","overall_current"),bootstrap(test,result,"recent_current","overall_current")]
    contrasts = [
        ("overall_current", "home_only"),
        ("overall_no_owp", "overall_current"),
        ("recent_no_owp", "recent_current"),
        ("recent_reduced_owp", "recent_current"),
        ("recent_win_pct", "recent_current"),
        ("blend_half_70", "live_matchup_extended"),
        ("blend_half_0", "blend_half_70"),
        ("overall_win_pct", "overall_current"),
    ] + [(f"{view}_owp_ablation_{w}", f"{view}_current") for view in ("overall","recent") for w in (0,10,15)]
    exploratory = {}
    for key, outcome in outcomes.items():
        test = splits[key][1]
        result = outcome["models"]
        exploratory[key] = [bootstrap(test,result,a,b) for a,b in contrasts]
    pooled = {}
    annual = [k for k in ("2024_to_2025","prior_seasons_to_2026") if k in outcomes]
    if len(annual) == 2:
        total = sum(outcomes[k]["test_games"] for k in annual)
        for name in CANDIDATES:
            pooled[name] = {metric: sum(outcomes[k]["test_games"]*outcomes[k]["models"][name]["test"][metric]
                                        for k in annual)/total for metric in ("log_loss","brier","accuracy")}
        # Combine predictions using their own earlier-season calibration;
        # bootstrap by distinct season/ISO-week blocks across both test years.
        groups_by_contrast = {}
        for a,b in contrasts:
            weeks = defaultdict(list)
            for key in annual:
                result = outcomes[key]["models"]
                for row in splits[key][1]:
                    d = date.fromisoformat(row["game"]["game_date"]).isocalendar()
                    weeks[(d.year,d.week)].append(loss(predict(row,a,result[a]["coefficients"]),row["y"]) -
                                                  loss(predict(row,b,result[b]["coefficients"]),row["y"]))
            groups=list(weeks.values())
            rng=random.Random(202603)
            samples=[]
            for _ in range(1500):
                sample=[rng.choice(groups) for _ in groups]
                samples.append(sum(map(sum,sample))/sum(map(len,sample)))
            samples.sort()
            groups_by_contrast[f"{a} vs {b}"]={"difference":mean(v for g in groups for v in g),
                "ci95":[samples[37],samples[1462]],"weeks":len(groups)}
        exploratory["pooled_2025_2026"] = groups_by_contrast
    report={"schema_version":1,"status":"multi_season" if len(seasons)==3 else "limited_seasons",
            "candidate_definitions":CANDIDATES,"validation":validation,"unavailable_seasons":failures,
            "splits":outcomes,"selection":{"selected_on_2025":selected,"confirmation_split":target,"paired_week_bootstrap":paired},
            "pooled_2025_2026":pooled,"exploratory_paired_contrasts":exploratory,
            "method":{"primary":"lower test log loss; Brier, accuracy and calibration secondary",
                      "model":"per-day league z-standardized signals; default 15-game neutral shrinkage by overall games; ridge logistic slope/intercept fit on earlier games; fixed live matchup uses dynamic home logit, .25 slope and .20-.80 bounds",
                      "timing":"strictly earlier availability dates; same-day results withheld; postponed and duplicate games normalized by replay code; season state resets",
                      "blocks":"same ISO week, home/away teams and half, >=3 games; freeze predictions before first game; binomial independence approximation; not official series labels",
                      "limitations":"Final schedules are retrospective; unknown score corrections/late completions remain possible. 2026 was explored before formal multi-season analysis. Multiple comparisons and correlated games limit certainty. No playoff berth probability calibration. No automatic change to live model."}}
    dump(OUT/"results.json",report)
    lines=["# Phase 3 — historical predictive validation","","Current production formula unchanged.","",
           "Primary endpoint: out-of-sample log loss (lower is better). All candidates are research-only.",
           "Calibration fits use earlier seasons or the 2026 first half; games from the prediction date are withheld.",
           ""]
    for key,outcome in outcomes.items():
        lines += [f"## {key}",f"Training games: {outcome['train_games']}; test games: {outcome['test_games']}.","",
                  "| Candidate | Log loss | Brier | Accuracy | Block log loss |","|---|---:|---:|---:|---:|"]
        for name,value in sorted(outcome["models"].items(),key=lambda pair:pair[1]["test"]["log_loss"]):
            t=value["test"]; b=value["weekly_matchup_blocks"]["three_way_log_loss"]
            lines.append(f"| {name} | {t['log_loss']:.5f} | {t['brier']:.5f} | {t['accuracy']:.2%} | {b:.5f} |" if b is not None else f"| {name} | {t['log_loss']:.5f} | {t['brier']:.5f} | {t['accuracy']:.2%} | — |")
        lines.append("")
    lines += [f"Selected using 2025 test only: **{selected or 'not available'}**.",
              "See results.json for paired week-bootstrap intervals, candidate definitions, calibration bins, provenance and missing seasons.",
              "Follow-up OWP ablations hold the 2:1 run differential-to-win% ratio fixed. They and paired contrasts are exploratory and not multiplicity-adjusted.",
              "These historical tests do not establish that a formula change will improve future seasons; validate prospectively in 2027.",
              "Weekly matchup blocks approximate series, not official series records. The live matchup extension is evaluated in the first half for research only."]
    (OUT/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(f"Research results: {len(CANDIDATES)} candidates; {len(seasons)} seasons; selected={selected}; missing={list(failures)}",flush=True)


if __name__=="__main__":
    main()
