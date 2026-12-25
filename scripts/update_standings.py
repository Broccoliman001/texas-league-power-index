import hashlib
import json
import math
import random
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import requests

SPORT_ID = 12
LEAGUE_ID = 109

STANDINGS_URL = (
    "https://statsapi.mlb.com/api/v1/standings"
    "?sportId={sport_id}"
    "&leagueId={league_id}"
    "&season={season}"
    "&standingsTypes={standings_type}"
    "&hydrate=division"
)

SCHEDULE_URL = (
    "https://statsapi.mlb.com/api/v1/schedule"
    "?sportId={sport_id}"
    "&leagueId={league_id}"
    "&startDate={date}"
    "&endDate={date}"
    "&hydrate=team,linescore"
)

SCHEDULE_RANGE_URL = (
    "https://statsapi.mlb.com/api/v1/schedule"
    "?sportId={sport_id}"
    "&leagueId={league_id}"
    "&startDate={start_date}"
    "&endDate={end_date}"
    "&hydrate=team,linescore"
)

OUTPUT_PATH = Path("data/standings.json")
HISTORY_DIR = Path("data/history")

POWER_SMOOTHING_PREVIOUS_WEIGHT = 0.75
POWER_SMOOTHING_RAW_WEIGHT = 0.25

POWER_COMPRESSION_CENTER = 50
POWER_COMPRESSION_FACTOR = 0.75

OWP_LOWER_BOUND = 0.450
OWP_UPPER_BOUND = 0.550

POWER_DIFF_WEIGHT = 0.50
POWER_WIN_PCT_WEIGHT = 0.25
POWER_OWP_WEIGHT = 0.25

RECENT_FULL_WEIGHT_GAMES = 18
RECENT_MAX_GAMES = 30
RECENT_WEIGHTING_VERSION = "2026-08-recent-linear-fade-v1"
POWER_MODEL_VERSION = "2027-multiview-v3"
UNCHANGED_VIEW_MODEL_VERSION = "2026-08-multiview-v2"
RECENT_POWER_WEIGHTS = {"diff": .60, "win_pct": .30, "owp": .10}
OWP_EXCLUDE_HEAD_TO_HEAD = True
RECENT_POWER_SMOOTHING_ENABLED = False

# Playoff forecast settings. The forecast is intentionally downstream from the
# Power Index: it never changes a Power score. It combines the current raw
# signals from three views, translates comparative strength into game-level
# win probabilities, then simulates the remaining regular-season schedule.
PLAYOFF_FORECAST_ENABLED = True
PLAYOFF_FORECAST_MODEL_VERSION = "2027-calibrated-v1"
PLAYOFF_FORECAST_SIMULATIONS = 100_000

PLAYOFF_FORECAST_VIEW_WEIGHTS = {
    "recent": 0.50,
    "overall": 0.50,
}
PLAYOFF_FORECAST_PRIOR_GAMES = 15
PLAYOFF_FORECAST_HOME_LOGIT = 0.06305018673436173
PLAYOFF_FORECAST_TRAINING_GAMES = 2060
PLAYOFF_FORECAST_TRAINING_SEASONS = (2024, 2025, 2026)

# Forecast strength is stored on a readable 0-100-ish scale centered on 50.
# The actual matchup model uses the underlying standardized z-score.
PLAYOFF_FORECAST_POINTS_PER_Z = 15.0

# Chronological validation with revised Recent weights, then refit on
# 2024-2026. See research/phase3/calibration-2027.json.
PLAYOFF_FORECAST_LOGIT_PER_Z = 0.1783012232700975

# Prevent a current-form rating from producing implausibly certain single-game
# probabilities in a developmental league with substantial roster movement.
PLAYOFF_FORECAST_MIN_GAME_WIN_PROB = 0.001
PLAYOFF_FORECAST_MAX_GAME_WIN_PROB = 0.999

# Home-field advantage is estimated from the current season's completed Texas
# League games and shrunk toward .500 with this neutral prior.
HOME_FIELD_PRIOR_GAMES = 100
HOME_FIELD_PRIOR_WIN_PCT = 0.500

# All Texas League clubs play in the Central Time Zone. Using league-local time
# avoids a Sunday-night update being treated as Monday merely because UTC has
# crossed midnight.
LEAGUE_TIMEZONE_NAME = "America/Chicago"
LEAGUE_TIMEZONE = ZoneInfo(LEAGUE_TIMEZONE_NAME)

VIEW_CONFIG = {
    "overall": {
        "label": "Overall",
        "description": "All completed regular-season games.",
        "standings_type": "regularSeason",
    },
    "first_half": {
        "label": "First Half",
        "description": "Games assigned to the official first half.",
        "standings_type": "firstHalf",
    },
    "second_half": {
        "label": "Second Half",
        "description": "Games assigned to the official second half.",
        "standings_type": "secondHalf",
    },
    "recent": {
        "label": "Recent",
        "description": (
            "Each team's most recent up to 30 completed games: the newest "
            "18 count at full weight and games 19-30 fade linearly."
        ),
        "standings_type": None,
    },
}

TEAM_NAMES = {
    "Travelers": "Arkansas Travelers",
    "RoughRiders": "Frisco RoughRiders",
    "Drillers": "Tulsa Drillers",
    "RockHounds": "Midland RockHounds",
    "Wind Surge": "Wichita Wind Surge",
    "Turbo Tubs": "Wichita Turbo Tubs",
    "Hooks": "Corpus Christi Hooks",
    "Naturals": "Northwest Arkansas Naturals",
    "Sod Poodles": "Amarillo Sod Poodles",
    "Cardinals": "Springfield Cardinals",
    "Springbirds": "Ozarks Springbirds",
    "Missions": "San Antonio Missions",
}

# Official rebrands for the 2027 season. Use the stable StatsAPI team ID
# with the requested season, rather than trusting possibly stale labels
# returned by different endpoints. Do not apply new names retrospectively.
# https://www.mlb.com/milb/springfield/news/springfield-cardinals-rebrand-to-ozarks-springbirds
# https://www.mlb.com/milb/wichita/news/the-wind-surge-to-officially-rebrand-as-the-turbo-tubs
TEAM_NAMES_BY_SEASON = {
    2026: {440: "Springfield Cardinals", 3898: "Wichita Wind Surge"},
    2027: {440: "Ozarks Springbirds", 3898: "Wichita Turbo Tubs"},
}


# The standings endpoint normally returns hydrated division names because the
# request includes hydrate=division. These IDs and team assignments are
# defensive fallbacks for API responses that contain only division IDs or omit
# division metadata, as occurred in the August 2026 response.
DIVISION_ID_KEYS = {
    241: "North",
    242: "South",
}

TEAM_DIVISIONS_BY_ID = {
    574: "North",   # Arkansas Travelers
    1350: "North",  # Northwest Arkansas Naturals
    440: "North",   # Springfield Cardinals / Ozarks Springbirds
    260: "North",   # Tulsa Drillers
    3898: "North",  # Wichita Wind Surge / Wichita Turbo Tubs
    5368: "South",  # Amarillo Sod Poodles
    482: "South",   # Corpus Christi Hooks
    540: "South",   # Frisco RoughRiders
    237: "South",   # Midland RockHounds
    510: "South",   # San Antonio Missions
}

EXPECTED_DIVISIONS = {"North", "South"}


# ---------------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------------


def normalize_team_name(name, team_id=None, season=None):
    return TEAM_NAMES_BY_SEASON.get(season, {}).get(
        team_id, TEAM_NAMES.get(name, name)
    )


def format_record(record):
    if not record:
        return "0-0"

    return f"{record.get('wins', 0)}-{record.get('losses', 0)}"


def format_pct(value):
    return f"{value:.3f}".replace("0.", ".")


def safe_int(value, default=999):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def get_division_key(
    division_name=None,
    division_id=None,
    team_id=None,
):
    normalized_name = (division_name or "").strip().lower()

    if "north" in normalized_name:
        return "North"

    if "south" in normalized_name:
        return "South"

    if division_id in DIVISION_ID_KEYS:
        return DIVISION_ID_KEYS[division_id]

    if team_id in TEAM_DIVISIONS_BY_ID:
        return TEAM_DIVISIONS_BY_ID[team_id]

    return "Unknown"


def get_division_display_name(division_key, division_name=None):
    if division_name:
        return division_name

    if division_key in EXPECTED_DIVISIONS:
        return f"Texas League {division_key}"

    return ""


def get_record_values(team_data):
    if not team_data:
        return {
            "wins": 0,
            "losses": 0,
            "games": 0,
            "pct_num": 0.0,
            "pct": ".000",
            "record": "0-0",
        }

    wins = team_data.get("wins", 0)
    losses = team_data.get("losses", 0)
    games = wins + losses
    pct_num = wins / games if games else 0.0

    pct = team_data.get("winningPercentage")

    if pct is None:
        pct = format_pct(pct_num)

    return {
        "wins": wins,
        "losses": losses,
        "games": games,
        "pct_num": pct_num,
        "pct": pct,
        "record": f"{wins}-{losses}",
    }


def format_games_back(value):
    if value is None or abs(value) < 0.0001:
        return "-"

    return f"{value:.1f}"


def has_official_clinch_marker(team_data):
    if not team_data:
        return False

    clinched_value = team_data.get("clinched")

    if clinched_value is True:
        return True

    if isinstance(clinched_value, str):
        if clinched_value.strip().lower() == "true":
            return True

    indicator = team_data.get("clinchIndicator")

    return indicator not in (None, "", "-")


def find_split_record(team_data, record_type):
    records = team_data.get("records", {})
    split_records = records.get("splitRecords", [])

    for record in split_records:
        if record.get("type") == record_type:
            return record

    return None


def find_expected_record(team_data):
    records = team_data.get("records", {})
    expected_records = records.get("expectedRecords", [])

    if expected_records:
        return expected_records[0]

    return None


# ---------------------------------------------------------------------------
# Standings collection and split-season state
# ---------------------------------------------------------------------------


def build_standings_url(season, standings_type):
    return STANDINGS_URL.format(
        sport_id=SPORT_ID,
        league_id=LEAGUE_ID,
        season=season,
        standings_type=standings_type,
    )


def fetch_standings(season, standings_type, required=False):
    url = build_standings_url(season, standings_type)

    print(f"\nFetching {standings_type} standings:")
    print(url)

    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        return response.json()

    except Exception as e:
        message = (
            f"Could not fetch {standings_type} standings "
            f"for {season}: {e}"
        )

        if required:
            raise RuntimeError(message) from e

        print(message)
        return {"records": []}


def count_standings_teams(data):
    return sum(
        len(record.get("teamRecords", []))
        for record in data.get("records", [])
    )


# Published club schedule, including the official half boundary.
# Future years use the league-specific StatsAPI calendar when available.
VERIFIED_CALENDARS = {
    2026: {"opening_day": "2026-04-02", "second_half_start": "2026-06-23",
           "regular_season_end": "2026-09-13", "first_half_end": "2026-06-21",
           "source": "https://www.mlb.com/milb/events/playoffs/procedures"},
    2027: {"opening_day": "2027-04-02", "second_half_start": "2027-06-22",
           "regular_season_end": "2027-09-12", "first_half_end": "2027-06-20",
           "source": "https://www.mlb.com/milb/tulsa/news/drillers-announce-2027-schedule"},
}


def season_calendar(season):
    if season in VERIFIED_CALENDARS:
        return dict(VERIFIED_CALENDARS[season])
    url = f"https://statsapi.mlb.com/api/v1/seasons/{season}?sportId={SPORT_ID}&leagueId={LEAGUE_ID}"
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        rows = response.json().get("seasons", [])
        candidates = set()
        for row in rows:
            if str(row.get("seasonId", row.get("season", ""))) != str(season):
                continue
            values = tuple(date.fromisoformat(row[k]).isoformat() for k in
                           ("regularSeasonStartDate", "firstDate2ndHalf", "regularSeasonEndDate"))
            if values[0] < values[1] < values[2] and all(v.startswith(str(season)) for v in values):
                candidates.add(values)
        if len(candidates) == 1:
            opening, second, ending = candidates.pop()
            return {"opening_day": opening, "second_half_start": second,
                    "regular_season_end": ending,
                    "first_half_end": (date.fromisoformat(second)-timedelta(days=1)).isoformat(),
                    "source": url}
    except Exception as exc:
        print(f"Calendar unavailable for {season}: {exc}")
    return None


def resolve_season(today):
    candidate_seasons = [today.year, today.year - 1]
    for season in candidate_seasons:
        data = fetch_standings(season, "regularSeason", required=False)
        if count_standings_teams(data) != 10:
            continue
        if any(int(team.get("wins", 0) or 0) + int(team.get("losses", 0) or 0) > 0
               for division in data.get("records", [])
               for team in division.get("teamRecords", [])):
            return season, data
        # Publish neutral forecasts on Opening Day, but do not roll over
        # during the preceding winter or accept a zeroed midseason feed.
        calendar = season_calendar(season) if season == today.year else None
        if calendar and calendar["opening_day"] <= today.isoformat() <= calendar["first_half_end"]:
            previous = load_json_file(OUTPUT_PATH)
            if previous.get("season") == season and any(t.get("games",0) > 0 for t in previous.get("teams",[])):
                raise RuntimeError("Current standings unexpectedly reset to zero")
            return season, data
    raise RuntimeError(f"Could not locate valid Texas League standings for {candidate_seasons}")


def resolve_active_half(today, calendar, regular, first, second, current):
    active, method = detect_active_half(current, first, second)
    if not calendar:
        return active, method
    day = today.isoformat()
    if calendar["opening_day"] <= day < calendar["second_half_start"]:
        if total_team_games(second):
            raise RuntimeError("Second-half results appeared before the verified calendar boundary")
        if not total_team_games(regular):
            return 1, "Opening Day calendar; no completed games"
        return 1, "Verified first-half calendar and current regular-season standings"
    if (day >= calendar["second_half_start"] and set(regular) == set(first) == set(second)
            and total_team_games(first) > 0
            and all(regular[tid][stat] == first[tid][stat] + second[tid][stat]
                    for tid in regular for stat in ("wins", "losses"))):
        # Reconciled official split records and a verified boundary outweigh
        # a stale currentHalf response, including on the zero-game transition.
        return 2, ("Second-half calendar boundary; official second-half standings at zero"
                   if not total_team_games(second) else "Verified second-half calendar and reconciled split standings")
    return active, method


def build_standings_lookup(data, season=None):
    lookup = {}

    for division_record in data.get("records", []):
        division_data = division_record.get("division", {})
        division_name = division_data.get("name", "")
        division_id = division_data.get("id")

        for team_data in division_record.get("teamRecords", []):
            team_id = team_data.get("team", {}).get("id")

            if team_id is None:
                continue

            division_key = get_division_key(
                division_name=division_name,
                division_id=division_id,
                team_id=team_id,
            )

            resolved_division_name = get_division_display_name(
                division_key,
                division_name,
            )

            values = get_record_values(team_data)

            lookup[team_id] = {
                "team_id": team_id,
                "team": normalize_team_name(
                    team_data.get("team", {}).get("name", "Unknown"),
                    team_id, season,
                ),
                "division": division_key,
                "division_name": resolved_division_name,
                "division_id": division_id,
                "wins": values["wins"],
                "losses": values["losses"],
                "games": values["games"],
                "pct_num": values["pct_num"],
                "pct": values["pct"],
                "record": values["record"],
                "runs_scored": team_data.get("runsScored", 0),
                "runs_allowed": team_data.get("runsAllowed", 0),
                "games_back": team_data.get("gamesBack", "-"),
                "division_rank": team_data.get("divisionRank"),
                "division_rank_num": safe_int(
                    team_data.get("divisionRank")
                ),
                "league_rank": team_data.get("leagueRank"),
                "clinch_indicator": team_data.get("clinchIndicator"),
                "officially_clinched": has_official_clinch_marker(
                    team_data
                ),
                "raw": team_data,
            }

    return lookup


def total_team_games(lookup):
    return sum(team["games"] for team in lookup.values())


def records_match(first_lookup, second_lookup):
    if not first_lookup or not second_lookup:
        return False

    common_team_ids = set(first_lookup) & set(second_lookup)

    if len(common_team_ids) < 8:
        return False

    return all(
        first_lookup[team_id]["wins"]
        == second_lookup[team_id]["wins"]
        and first_lookup[team_id]["losses"]
        == second_lookup[team_id]["losses"]
        for team_id in common_team_ids
    )


def detect_active_half(
    current_half_lookup,
    first_half_lookup,
    second_half_lookup,
):
    second_half_has_games = total_team_games(second_half_lookup) > 0
    first_half_has_games = total_team_games(first_half_lookup) > 0

    if (
        second_half_has_games
        and records_match(current_half_lookup, second_half_lookup)
    ):
        return 2, "currentHalf matches secondHalf"

    if (
        first_half_has_games
        and records_match(current_half_lookup, first_half_lookup)
    ):
        return 1, "currentHalf matches firstHalf"

    # Fallback if the currentHalf request is delayed or unavailable.
    if second_half_has_games:
        return 2, "secondHalf contains completed games"

    if first_half_has_games:
        return 1, "firstHalf contains completed games"

    return None, "No completed half-season games were found"


def sort_standings_rows(rows):
    return sorted(
        rows,
        key=lambda team: (
            -team["pct_num"],
            team["division_rank_num"],
            -team["wins"],
            team["team"],
        ),
    )


def find_first_half_winners(first_half_lookup, active_half):
    winners = {}
    rows_by_division = {}

    for team in first_half_lookup.values():
        division_key = team.get("division", "Unknown")

        row = {
            "team_id": team["team_id"],
            "team": team["team"],
            "division": division_key,
            "division_name": team.get("division_name", ""),
            "division_id": team.get("division_id"),
            "wins": team["wins"],
            "losses": team["losses"],
            "record": team["record"],
            "pct": team["pct"],
            "pct_num": team["pct_num"],
            "division_rank": team.get("division_rank"),
            "division_rank_num": team.get(
                "division_rank_num",
                999,
            ),
            "clinch_indicator": team.get("clinch_indicator"),
            "officially_clinched": team.get(
                "officially_clinched",
                False,
            ),
        }

        rows_by_division.setdefault(
            division_key,
            [],
        ).append(row)

    for division_key, team_rows in rows_by_division.items():
        if division_key == "Unknown" or not team_rows:
            continue

        ranked_rows = sort_standings_rows(team_rows)
        official_rows = [
            row for row in ranked_rows
            if row["officially_clinched"]
        ]

        winner = None
        source = None

        if len(official_rows) > 1:
            raise RuntimeError(f"Multiple first-half clinch markers in {division_key}")
        if official_rows:
            # First-half standings use the marker to identify the team that
            # secured the first-half berth.
            winner = official_rows[0]
            source = "official_first_half_clinch_indicator"

        elif active_half == 2:
            # Once the second half is active, the first-half standings are
            # final. The division's first-ranked club owns the first berth.
            winner = ranked_rows[0]
            source = "final_first_half_rank"

        if winner:
            winner = dict(winner)
            winner["berth_type"] = "FIRST_HALF_CHAMPION"
            winner["source"] = source
            winners[division_key] = winner

    return winners


def build_eligible_race_rows(rows, excluded_team_id=None):
    eligible_rows = [
        dict(row)
        for row in rows
        if row["team_id"] != excluded_team_id
    ]

    eligible_rows = sort_standings_rows(eligible_rows)

    if not eligible_rows:
        return []

    leader = eligible_rows[0]

    for index, row in enumerate(eligible_rows, start=1):
        games_back_num = (
            (leader["wins"] - row["wins"])
            + (row["losses"] - leader["losses"])
        ) / 2

        row["eligible_rank"] = index
        row["eligible_games_back_num"] = games_back_num
        row["eligible_games_back"] = format_games_back(
            games_back_num
        )

        row.pop("raw", None)

    return eligible_rows


def build_playoff_races(
    regular_season_lookup,
    first_half_lookup,
    second_half_lookup,
    current_half_lookup,
    first_half_winners,
    active_half,
):
    races = {}
    division_team_ids = {}

    for team_id, team in regular_season_lookup.items():
        division_key = team.get("division", "Unknown")

        division_team_ids.setdefault(
            division_key,
            set(),
        ).add(team_id)

    for division_key, team_ids in division_team_ids.items():
        if division_key == "Unknown":
            continue

        representative_team = next(
            (
                regular_season_lookup[team_id]
                for team_id in team_ids
                if team_id in regular_season_lookup
            ),
            {},
        )

        division_name = representative_team.get(
            "division_name",
            get_division_display_name(division_key),
        )

        first_half_winner = first_half_winners.get(division_key)

        if active_half == 2:
            standings_type = "secondHalf"
            race_type = "SECOND_HALF_BERTH"
            source_lookup = second_half_lookup
            excluded_team_id = (
                first_half_winner.get("team_id")
                if first_half_winner else None
            )

        elif active_half == 1:
            standings_type = "firstHalf"
            race_type = "FIRST_HALF_BERTH"
            source_lookup = first_half_lookup
            excluded_team_id = None

        else:
            standings_type = "currentHalf"
            race_type = "UNKNOWN"
            source_lookup = current_half_lookup
            excluded_team_id = None

        division_rows = [
            team
            for team_id, team in source_lookup.items()
            if team_id in team_ids
        ]

        first_half_complete_waiting_for_second = (
            active_half == 1
            and first_half_winner is not None
        )

        confirmed_open_berth_team_id = None
        if first_half_complete_waiting_for_second:
            eligible_rows = []
            race_status = "FIRST_HALF_CLINCHED"

        else:
            eligible_rows = build_eligible_race_rows(
                division_rows,
                excluded_team_id=excluded_team_id,
            )

            eligible_clinched_rows = [
                row
                for row in eligible_rows
                if row.get("officially_clinched")
            ]

            if active_half == 2 and len(eligible_clinched_rows) > 1:
                raise RuntimeError(f"Multiple second-half clinch markers in {division_key}")
            if (
                active_half == 2
                and eligible_clinched_rows
            ):
                confirmed_open_berth_team_id = eligible_clinched_rows[0]["team_id"]
                # A marker on an eligible team can represent the secured
                # second-half berth. The first-half champion has already
                # been excluded, preventing its persistent asterisk from
                # being mistaken for a second-half clinch.
                race_status = "SECOND_HALF_CLINCHED"
            else:
                race_status = (
                    "ACTIVE"
                    if eligible_rows else "DATA_UNAVAILABLE"
                )

        open_berth_leader = (
            eligible_rows[0]
            if eligible_rows else None
        )

        races[division_key] = {
            "division": division_key,
            "division_name": division_name,
            "active_half": active_half,
            "race_type": race_type,
            "race_status": race_status,
            "standings_type": standings_type,
            "clinched_team": first_half_winner,
            "open_berth_basis": (
                "second_half_winning_percentage"
                if active_half == 2
                else "first_half_winning_percentage"
                if active_half == 1
                else "unknown"
            ),
            "open_berth_leader": open_berth_leader,
            "confirmed_open_berth_team_id": confirmed_open_berth_team_id,
            "eligible_teams": eligible_rows,
        }

    return races


def build_team_playoff_state(playoff_races):
    state_by_team_id = {}

    for race in playoff_races.values():
        clinched_team = race.get("clinched_team")

        if clinched_team:
            state_by_team_id[clinched_team["team_id"]] = {
                "playoff_clinched": True,
                "berth_type": "FIRST_HALF_CHAMPION",
                "active_race_eligible": False,
                "active_race_rank": None,
                "active_race_games_back": None,
            }

        second_half_clinched = (
            race.get("race_status") == "SECOND_HALF_CLINCHED"
        )
        confirmed_id = race.get("confirmed_open_berth_team_id")

        for row in race.get("eligible_teams", []):
            row_has_second_half_berth = (
                second_half_clinched
                and row["team_id"] == confirmed_id
            )

            state_by_team_id[row["team_id"]] = {
                "playoff_clinched": row_has_second_half_berth,
                "berth_type": (
                    "SECOND_HALF_REPRESENTATIVE"
                    if row_has_second_half_berth
                    else "NONE"
                ),
                "active_race_eligible": True,
                "active_race_rank": row.get("eligible_rank"),
                "active_race_games_back": row.get(
                    "eligible_games_back"
                ),
            }

    return state_by_team_id


# ---------------------------------------------------------------------------
# Existing snapshot and Power Index helpers
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Snapshot, model-state, and Power Index helpers
# ---------------------------------------------------------------------------


def preserve_rating_model_source(output_path, source_path=None):
    """Keep the exact updater code responsible for the current snapshot."""
    source = Path(source_path or __file__).read_bytes()
    target = Path(output_path).with_name("model_source.py")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.read_bytes() != source:
        target.write_bytes(source)
    return hashlib.sha256(source).hexdigest()


def load_json_file(path):
    if not path or not path.exists():
        return {}

    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Could not load JSON from {path}: {e}")
        return {}


def get_snapshot_view(snapshot, view_key):
    views = snapshot.get("views", {})
    view = views.get(view_key)

    if view:
        return view

    # Backward compatibility with snapshots created before multi-view support.
    if view_key == "overall" and snapshot.get("teams"):
        return {
            "teams": snapshot.get("teams", []),
            "input_fingerprint": None,
            "game_fingerprint": None,
        }

    return {}


def get_snapshot_team_map(snapshot, view_key):
    view = get_snapshot_view(snapshot, view_key)

    # Names are display labels, not franchise identities. Missing IDs
    # fail closed rather than matching a possibly unrelated club by name.
    return {
        team["team_id"]: team
        for team in view.get("teams", [])
        if type(team.get("team_id")) is int
    }


def get_snapshot_view_fingerprint(snapshot, view_key):
    view = get_snapshot_view(snapshot, view_key)
    return view.get("input_fingerprint")


def find_comparison_snapshot(today):
    monday = today - timedelta(days=today.weekday())

    monday_path = HISTORY_DIR / f"{monday.isoformat()}.json"

    if monday_path.exists():
        return monday_path

    for offset in range(1, 7):
        candidate_date = monday + timedelta(days=offset)
        candidate_path = HISTORY_DIR / f"{candidate_date.isoformat()}.json"

        if candidate_path.exists():
            return candidate_path

    return None


def normalize(value, values, reverse=False):
    min_value = min(values)
    max_value = max(values)

    if max_value == min_value:
        return 50

    score = 100 * (value - min_value) / (max_value - min_value)

    return 100 - score if reverse else score


def normalize_bounded(value, lower_bound, upper_bound, reverse=False):
    if upper_bound == lower_bound:
        return 50

    score = 100 * (value - lower_bound) / (upper_bound - lower_bound)

    score = max(0, min(100, score))

    return 100 - score if reverse else score


def format_power_delta(delta):
    rounded_delta = round(delta, 1)

    if rounded_delta > 0:
        return f"+{rounded_delta:.1f}"

    return f"{rounded_delta:.1f}"


def get_power_delta_direction(delta):
    rounded_delta = round(delta, 1)

    if rounded_delta > 0:
        return "up"

    if rounded_delta < 0:
        return "down"

    return "neutral"


def compress_power_score(smoothed_power_score):
    return (
        POWER_COMPRESSION_CENTER
        + (
            (smoothed_power_score - POWER_COMPRESSION_CENTER)
            * POWER_COMPRESSION_FACTOR
        )
    )


def inverse_compress_power_score(power_score):
    if POWER_COMPRESSION_FACTOR == 0:
        return POWER_COMPRESSION_CENTER

    return (
        POWER_COMPRESSION_CENTER
        + (
            (power_score - POWER_COMPRESSION_CENTER)
            / POWER_COMPRESSION_FACTOR
        )
    )


def get_previous_smoothed_power(previous_team, fallback_raw_score):
    if not previous_team:
        return fallback_raw_score

    # New snapshots retain an unrounded internal smoothing state so repeated
    # runs with identical inputs never drift because of one-decimal storage.
    value = previous_team.get("smoothed_power_state")

    if value is not None:
        return value

    # Multiview snapshots created before the precision-state fix stored only
    # the one-decimal debugging value. Use it once as the migration fallback.
    value = previous_team.get("smoothed_power_score")

    if value is not None:
        return value

    # The pre-multiview script stored its uncompressed smoothing intermediate
    # as displayed_power_score. Prefer that for a gentler migration.
    value = previous_team.get("displayed_power_score")

    if value is not None:
        return value

    value = previous_team.get("power_score")

    if value is not None:
        return inverse_compress_power_score(value)

    return fallback_raw_score


def get_previous_display_power(previous_team, fallback_power_score):
    if not previous_team:
        return fallback_power_score

    value = previous_team.get("power_score")
    return fallback_power_score if value is None else value


def get_view_smoothing_config(view_key):
    if view_key == "recent" and not RECENT_POWER_SMOOTHING_ENABLED:
        return {
            "enabled": False,
            "previous_weight": 0.0,
            "raw_weight": 1.0,
        }

    return {
        "enabled": True,
        "previous_weight": POWER_SMOOTHING_PREVIOUS_WEIGHT,
        "raw_weight": POWER_SMOOTHING_RAW_WEIGHT,
    }


def recent_weighting_config():
    fade_games = RECENT_MAX_GAMES - RECENT_FULL_WEIGHT_GAMES

    return {
        "version": RECENT_WEIGHTING_VERSION,
        "method": "linear_fade",
        "full_weight_games": RECENT_FULL_WEIGHT_GAMES,
        "max_games": RECENT_MAX_GAMES,
        "fade_games": fade_games,
        "formula": (
            "rank newest-to-oldest as r=1,2,...; weight=1 for r<=18; "
            "weight=(31-r)/13 for 19<=r<=30; weight=0 for r>=31"
        ),
    }


def power_weights_for_view(view_key):
    if view_key == "recent":
        return dict(RECENT_POWER_WEIGHTS)
    return {"diff": POWER_DIFF_WEIGHT, "win_pct": POWER_WIN_PCT_WEIGHT, "owp": POWER_OWP_WEIGHT}


def power_model_signature(view_key):
    smoothing = get_view_smoothing_config(view_key)

    signature = {
        "model_version": POWER_MODEL_VERSION if view_key == "recent" else UNCHANGED_VIEW_MODEL_VERSION,
        "weights": power_weights_for_view(view_key),
        "owp": {
            "lower_bound": OWP_LOWER_BOUND,
            "upper_bound": OWP_UPPER_BOUND,
            "exclude_head_to_head": OWP_EXCLUDE_HEAD_TO_HEAD,
            "empty_adjusted_record_fallback": 0.500,
        },
        "smoothing": smoothing,
        "compression": {
            "center": POWER_COMPRESSION_CENTER,
            "factor": POWER_COMPRESSION_FACTOR,
        },
    }

    if view_key == "recent":
        signature["recent_weighting"] = recent_weighting_config()

    return signature


def power_model_signature_hash(view_key):
    serialized = json.dumps(
        power_model_signature(view_key),
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def snapshot_view_model_compatible(snapshot, view_key):
    if not snapshot:
        return False

    view = get_snapshot_view(snapshot, view_key)
    stored_signature_hash = view.get("model_signature_hash")

    if stored_signature_hash is not None:
        return stored_signature_hash == power_model_signature_hash(view_key)

    # Snapshots created before per-view signatures can still be reused for the
    # unchanged views. Old Recent snapshots used the hard 24-game cutoff, so
    # they are intentionally incompatible with the new weighted Recent model.
    if view_key == "recent":
        return False

    return snapshot.get("model_version") in (UNCHANGED_VIEW_MODEL_VERSION, POWER_MODEL_VERSION)


# ---------------------------------------------------------------------------
# Schedule, game-history, and view helpers
# ---------------------------------------------------------------------------


def game_sort_key(game):
    return (
        game.get("game_date") or "",
        game.get("game_datetime") or "",
        safe_int(game.get("game_number"), 1),
        safe_int(game.get("game_pk"), 0),
    )


def get_completed_games(
    texas_league_team_ids,
    start_date,
    end_date,
):
    season = int(str(start_date)[:4])
    completed_games = []
    seen_game_pks = {}

    url = SCHEDULE_RANGE_URL.format(
        sport_id=SPORT_ID,
        league_id=LEAGUE_ID,
        start_date=start_date,
        end_date=end_date,
    )

    print("\nFetching completed regular-season schedule:")
    print(url)

    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        data = response.json()

    except Exception as e:
        raise RuntimeError(
            f"Could not fetch Texas League schedule range: {e}"
        ) from e

    for date_block in data.get("dates", []):
        date_block_date = date_block.get("date")

        for game in date_block.get("games", []):
            game_pk = game.get("gamePk")

            status = game.get("status", {})
            abstract_state = status.get("abstractGameState", "")

            if abstract_state != "Final":
                continue

            # Keep postseason games out of the regular-season Power Index.
            # MLB StatsAPI uses R for regular-season games.
            game_type = game.get("gameType")

            if game_type not in (None, "R"):
                continue

            away = game.get("teams", {}).get("away", {})
            home = game.get("teams", {}).get("home", {})

            away_team_data = away.get("team", {})
            home_team_data = home.get("team", {})

            away_team_id = away_team_data.get("id")
            home_team_id = home_team_data.get("id")

            if (
                away_team_id not in texas_league_team_ids
                or home_team_id not in texas_league_team_ids
            ):
                continue

            away_score = away.get("score")
            home_score = home.get("score")

            if away_score is None or home_score is None:
                print(
                    "Skipping final game without a complete score: "
                    f"gamePk={game_pk}"
                )
                continue

            if (type(game_pk) is not int or away_team_id == home_team_id
                    or type(away_score) is not int or type(home_score) is not int
                    or min(away_score, home_score) < 0):
                raise RuntimeError(f"Invalid completed-game identity or score: {game_pk}")
            identity = (away_team_id, home_team_id, away_score, home_score)
            if game_pk in seen_game_pks:
                if seen_game_pks[game_pk] != identity:
                    raise RuntimeError(f"Conflicting completed scores or teams for game {game_pk}")
                continue

            completed_games.append({
                "game_pk": game_pk,
                "game_date": date_block_date,
                "game_datetime": game.get("gameDate"),
                "game_number": game.get("gameNumber", 1),
                "game_type": game_type,
                "status": status.get("detailedState", "Final"),
                "away_team_id": away_team_id,
                "away_team": normalize_team_name(
                    away_team_data.get("name", "Away"),
                    away_team_id, season,
                ),
                "away_score": away_score,
                "home_team_id": home_team_id,
                "home_team": normalize_team_name(
                    home_team_data.get("name", "Home"),
                    home_team_id, season,
                ),
                "home_score": home_score,
            })

            seen_game_pks[game_pk] = identity

    completed_games.sort(key=game_sort_key)

    print(
        "Completed regular-season Texas League games fetched: "
        f"{len(completed_games)}"
    )

    return completed_games


def build_team_game_history(completed_games, texas_league_team_ids):
    history = {
        team_id: []
        for team_id in texas_league_team_ids
    }

    for game in completed_games:
        away_team_id = game["away_team_id"]
        home_team_id = game["home_team_id"]

        if away_team_id in history:
            history[away_team_id].append(game)

        if home_team_id in history:
            history[home_team_id].append(game)

    for team_id in history:
        history[team_id].sort(key=game_sort_key)

    return history


def calculate_team_game_stats(team_id, games):
    wins = 0
    losses = 0
    rs = 0
    ra = 0

    for game in games:
        if game["away_team_id"] == team_id:
            team_score = game["away_score"]
            opponent_score = game["home_score"]
        elif game["home_team_id"] == team_id:
            team_score = game["home_score"]
            opponent_score = game["away_score"]
        else:
            continue

        rs += team_score
        ra += opponent_score

        if team_score > opponent_score:
            wins += 1
        elif team_score < opponent_score:
            losses += 1

    games_with_decision = wins + losses
    pct_num = wins / games_with_decision if games_with_decision else 0.0

    return {
        "wins": wins,
        "losses": losses,
        "games": games_with_decision,
        "selected_games": len(games),
        "record": f"{wins}-{losses}",
        "pct_num": pct_num,
        "pct": format_pct(pct_num),
        "rs": rs,
        "ra": ra,
        "diff": rs - ra,
    }


def recent_game_weight(game_rank_newest_first):
    if game_rank_newest_first <= 0:
        return 0.0

    if game_rank_newest_first <= RECENT_FULL_WEIGHT_GAMES:
        return 1.0

    if game_rank_newest_first <= RECENT_MAX_GAMES:
        return (
            (RECENT_MAX_GAMES + 1 - game_rank_newest_first)
            / (RECENT_MAX_GAMES + 1 - RECENT_FULL_WEIGHT_GAMES)
        )

    return 0.0


def build_recent_game_weight_map(games):
    game_count = len(games)
    weights = {}

    for index, game in enumerate(games):
        game_pk = game.get("game_pk")

        if game_pk is None:
            continue

        rank_newest_first = game_count - index
        weights[game_pk] = recent_game_weight(rank_newest_first)

    return weights


def build_recent_game_weight_maps(games_by_team):
    return {
        team_id: build_recent_game_weight_map(games)
        for team_id, games in games_by_team.items()
    }


def game_weight(game, game_weights=None):
    if game_weights is None:
        return 1.0

    game_pk = game.get("game_pk")

    if game_pk is None:
        return 1.0

    return game_weights.get(game_pk, 0.0)


def calculate_weighted_team_game_stats(
    team_id,
    games,
    game_weights=None,
):
    weighted_wins = 0.0
    weighted_losses = 0.0
    weighted_rs = 0.0
    weighted_ra = 0.0

    for game in games:
        weight = game_weight(game, game_weights)

        if weight <= 0:
            continue

        if game["away_team_id"] == team_id:
            team_score = game["away_score"]
            opponent_score = game["home_score"]
        elif game["home_team_id"] == team_id:
            team_score = game["home_score"]
            opponent_score = game["away_score"]
        else:
            continue

        weighted_rs += weight * team_score
        weighted_ra += weight * opponent_score

        if team_score > opponent_score:
            weighted_wins += weight
        elif team_score < opponent_score:
            weighted_losses += weight

    effective_games = weighted_wins + weighted_losses
    pct_num = (
        weighted_wins / effective_games
        if effective_games else 0.0
    )
    weighted_diff = weighted_rs - weighted_ra
    diff_per_game = (
        weighted_diff / effective_games
        if effective_games else 0.0
    )

    return {
        "weighted_wins": weighted_wins,
        "weighted_losses": weighted_losses,
        "effective_games": effective_games,
        "pct_num": pct_num,
        "weighted_rs": weighted_rs,
        "weighted_ra": weighted_ra,
        "weighted_diff": weighted_diff,
        "diff_per_game": diff_per_game,
    }


def calculate_last_n_record(team_id, games, max_games=10):
    selected_games = games[-max_games:]
    stats = calculate_team_game_stats(team_id, selected_games)
    return stats["record"]


def select_first_half_games(
    all_games_by_team,
    first_half_lookup,
    active_half,
):
    selected = {}

    for team_id, games in all_games_by_team.items():
        official = first_half_lookup.get(team_id)

        if official:
            game_count = official.get("games", 0)
            selected[team_id] = list(games[:game_count])

        elif active_half == 1:
            # If the firstHalf endpoint is temporarily unavailable while the
            # first half is active, all completed games belong to that half.
            selected[team_id] = list(games)

        else:
            selected[team_id] = []

    return selected


def select_second_half_games(
    all_games_by_team,
    second_half_lookup,
):
    selected = {}

    for team_id, games in all_games_by_team.items():
        official = second_half_lookup.get(team_id)
        game_count = official.get("games", 0) if official else 0

        if game_count > 0:
            selected[team_id] = list(games[-game_count:])
        else:
            selected[team_id] = []

    return selected


def select_recent_games(all_games_by_team, max_games=RECENT_MAX_GAMES):
    return {
        team_id: list(games[-max_games:])
        for team_id, games in all_games_by_team.items()
    }


def build_view_game_sets(
    all_games_by_team,
    first_half_lookup,
    second_half_lookup,
    active_half,
):
    return {
        "overall": {
            team_id: list(games)
            for team_id, games in all_games_by_team.items()
        },
        "first_half": select_first_half_games(
            all_games_by_team,
            first_half_lookup,
            active_half,
        ),
        "second_half": select_second_half_games(
            all_games_by_team,
            second_half_lookup,
        ),
        "recent": select_recent_games(all_games_by_team),
    }


def opponent_id_for_game(team_id, game):
    if game["away_team_id"] == team_id:
        return game["home_team_id"]

    if game["home_team_id"] == team_id:
        return game["away_team_id"]

    return None


def calculate_head_to_head_excluded_win_pct(
    team_id,
    excluded_opponent_id,
    games,
    game_weights=None,
):
    independent_games = [
        game
        for game in games
        if opponent_id_for_game(team_id, game) != excluded_opponent_id
    ]

    if not independent_games:
        # With no independent evidence yet (most relevant very early in the
        # season), use a neutral schedule-strength value rather than allowing
        # the evaluated team to create its own OWP signal.
        return 0.500

    stats = calculate_weighted_team_game_stats(
        team_id,
        independent_games,
        game_weights,
    )

    return stats["pct_num"] if stats["effective_games"] else 0.500


def calculate_opponent_win_percentages_for_view(
    games_by_team,
    game_weights_by_team=None,
):
    average_opponent_win_pct = {}
    adjusted_pct_cache = {}

    for team_id, games in games_by_team.items():
        opponent_values = []
        evaluated_game_weights = (
            game_weights_by_team.get(team_id, {})
            if game_weights_by_team is not None
            else None
        )

        for game in games:
            evaluated_game_weight = game_weight(
                game,
                evaluated_game_weights,
            )

            if evaluated_game_weight <= 0:
                continue

            opponent_id = opponent_id_for_game(team_id, game)

            if opponent_id is None:
                continue

            cache_key = (opponent_id, team_id)

            if cache_key not in adjusted_pct_cache:
                opponent_games = games_by_team.get(opponent_id, [])
                opponent_game_weights = (
                    game_weights_by_team.get(opponent_id, {})
                    if game_weights_by_team is not None
                    else None
                )

                if OWP_EXCLUDE_HEAD_TO_HEAD:
                    adjusted_pct_cache[cache_key] = (
                        calculate_head_to_head_excluded_win_pct(
                            opponent_id,
                            team_id,
                            opponent_games,
                            opponent_game_weights,
                        )
                    )
                else:
                    stats = calculate_weighted_team_game_stats(
                        opponent_id,
                        opponent_games,
                        opponent_game_weights,
                    )
                    adjusted_pct_cache[cache_key] = (
                        stats["pct_num"]
                        if stats["effective_games"] else 0.500
                    )

            # Weight the opponent contribution by the age of the evaluated
            # team's game. Recent therefore fades old schedule-strength
            # evidence in the same way it fades old wins and run differential.
            opponent_values.append((
                adjusted_pct_cache[cache_key],
                evaluated_game_weight,
            ))

        total_weight = sum(weight for _, weight in opponent_values)

        if total_weight > 0:
            average_opponent_win_pct[team_id] = (
                sum(
                    value * weight
                    for value, weight in opponent_values
                )
                / total_weight
            )
        else:
            average_opponent_win_pct[team_id] = 0.500

    return average_opponent_win_pct


def build_previous_games(completed_games, max_games=5):
    previous_games = []

    for game in sorted(
        completed_games,
        key=game_sort_key,
        reverse=True,
    )[:max_games]:
        previous_games.append({
            "game_date": game.get("game_date"),
            "status": game.get("status", "Final"),
            "away_team": game.get("away_team", "Away"),
            "away_score": game.get("away_score", 0),
            "home_team": game.get("home_team", "Home"),
            "home_score": game.get("home_score", 0),
        })

    return previous_games


def unique_game_count(games_by_team):
    game_pks = {
        game["game_pk"]
        for games in games_by_team.values()
        for game in games
        if game.get("game_pk") is not None
    }

    return len(game_pks)


def build_game_fingerprint(view_key, games_by_team):
    payload = {
        "view": view_key,
        "games": {},
    }

    for team_id in sorted(games_by_team):
        payload["games"][str(team_id)] = [
            {
                "game_pk": game.get("game_pk"),
                "game_date": game.get("game_date"),
                "away_team_id": game.get("away_team_id"),
                "home_team_id": game.get("home_team_id"),
                "away_score": game.get("away_score"),
                "home_score": game.get("home_score"),
            }
            for game in games_by_team[team_id]
        ]

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def get_power_diff_per_game(team):
    return team.get(
        "weighted_diff_per_game",
        team.get("diff_per_game", 0.0),
    )


def get_power_win_pct_num(team):
    return team.get(
        "weighted_win_pct_num",
        team.get("win_pct_num", 0.0),
    )


def build_input_fingerprint(view_key, teams, game_fingerprint):
    payload = {
        "view": view_key,
        "game_fingerprint": game_fingerprint,
        "model": power_model_signature(view_key),
        "inputs": [
            {
                "team_id": team["team_id"],
                "wins": team["wins"],
                "losses": team["losses"],
                "rs": team["rs"],
                "ra": team["ra"],
                "diff_per_game": round(
                    get_power_diff_per_game(team),
                    8,
                ),
                "win_pct_num": round(
                    get_power_win_pct_num(team),
                    8,
                ),
                "owp_num": round(team["owp_num"], 8),
            }
            for team in sorted(teams, key=lambda row: row["team_id"])
        ],
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def official_stats_for_team(team_id, official_lookup, fallback_games):
    official = official_lookup.get(team_id) if official_lookup else None

    if official:
        raw = official.get("raw", {})
        last10_record = find_split_record(raw, "lastTen")

        wins = official.get("wins", 0)
        losses = official.get("losses", 0)
        games = wins + losses
        # Missing optional run fields are not a literal score of zero.
        # Completed schedule totals are independently reconciled with W/L.
        fallback_stats = (calculate_team_game_stats(team_id, fallback_games)
                          if raw.get("runsScored") is None or raw.get("runsAllowed") is None else {})
        rs = official["runs_scored"] if raw.get("runsScored") is not None else fallback_stats["rs"]
        ra = official["runs_allowed"] if raw.get("runsAllowed") is not None else fallback_stats["ra"]

        return {
            "wins": wins,
            "losses": losses,
            "games": games,
            "record": official.get("record", f"{wins}-{losses}"),
            "pct_num": official.get(
                "pct_num",
                wins / games if games else 0.0,
            ),
            "pct": official.get(
                "pct",
                format_pct(wins / games if games else 0.0),
            ),
            "rs": rs,
            "ra": ra,
            "diff": rs - ra,
            "last10": (
                format_record(last10_record)
                if last10_record
                else calculate_last_n_record(team_id, fallback_games)
            ),
            "source": "official_record_schedule_runs" if fallback_stats else "official_standings",
        }

    stats = calculate_team_game_stats(team_id, fallback_games)
    stats["last10"] = calculate_last_n_record(team_id, fallback_games)
    stats["source"] = "schedule_fallback"
    return stats


def build_base_view_teams(
    view_key,
    regular_season_lookup,
    official_lookup,
    games_by_team,
):
    teams = []
    recent_game_weights_by_team = (
        build_recent_game_weight_maps(games_by_team)
        if view_key == "recent"
        else None
    )

    for team_id in sorted(regular_season_lookup):
        regular_record = regular_season_lookup[team_id]
        games = games_by_team.get(team_id, [])
        weighted_stats = None

        if view_key == "recent":
            stats = calculate_team_game_stats(team_id, games)
            stats["last10"] = calculate_last_n_record(
                team_id,
                games,
            )
            stats["source"] = "schedule_recent_weighted_window"
            weighted_stats = calculate_weighted_team_game_stats(
                team_id,
                games,
                recent_game_weights_by_team.get(team_id, {}),
            )
        else:
            stats = official_stats_for_team(
                team_id,
                official_lookup,
                games,
            )

        games_count = stats["wins"] + stats["losses"]
        diff = stats["rs"] - stats["ra"]
        raw_win_pct_num = (
            stats["wins"] / games_count
            if games_count else 0.0
        )
        raw_diff_per_game = (
            diff / games_count
            if games_count else 0.0
        )

        team_row = {
            "team_id": team_id,
            "team": regular_record["team"],
            "division": regular_record.get("division", "Unknown"),
            "division_name": regular_record.get("division_name", ""),
            "view": view_key,
            "stats_source": stats.get("source"),
            "record": stats["record"],
            "pct": stats["pct"],
            "rs": stats["rs"],
            "ra": stats["ra"],
            "last10": stats["last10"],
            "wins": stats["wins"],
            "losses": stats["losses"],
            "games": games_count,
            "games_in_view": len(games),
            "diff": diff,
            "win_pct_num": raw_win_pct_num,
            "diff_per_game": raw_diff_per_game,
        }

        if weighted_stats is not None:
            team_row["weighted_win_pct_num"] = weighted_stats["pct_num"]
            team_row["weighted_win_pct"] = format_pct(
                weighted_stats["pct_num"]
            )
            team_row["weighted_rs"] = weighted_stats["weighted_rs"]
            team_row["weighted_ra"] = weighted_stats["weighted_ra"]
            team_row["weighted_diff_per_game"] = weighted_stats[
                "diff_per_game"
            ]
            team_row["weighted_run_differential"] = weighted_stats[
                "weighted_diff"
            ]
            team_row["effective_games"] = weighted_stats[
                "effective_games"
            ]

        teams.append(team_row)

    average_opponent_win_pct_by_id = (
        calculate_opponent_win_percentages_for_view(
            games_by_team,
            recent_game_weights_by_team,
        )
    )

    for team in teams:
        opponent_win_pct_num = average_opponent_win_pct_by_id.get(
            team["team_id"],
            0.500,
        )

        team["opponent_win_pct"] = format_pct(opponent_win_pct_num)
        team["owp"] = format_pct(opponent_win_pct_num)
        team["opponent_win_pct_num"] = opponent_win_pct_num
        team["owp_num"] = opponent_win_pct_num

    return teams


def add_common_team_context(
    teams,
    team_playoff_state,
    first_half_winners,
):
    for team in teams:
        team_id = team["team_id"]
        division_key = team.get("division", "Unknown")

        playoff_state = team_playoff_state.get(
            team_id,
            {
                "playoff_clinched": False,
                "berth_type": "NONE",
                "active_race_eligible": False,
                "active_race_rank": None,
                "active_race_games_back": None,
            },
        )

        team["first_half_winner"] = (
            first_half_winners.get(division_key, {}).get("team_id")
            == team_id
        )
        team["playoff_clinched"] = playoff_state["playoff_clinched"]
        team["berth_type"] = playoff_state["berth_type"]
        team["active_playoff_race_eligible"] = playoff_state[
            "active_race_eligible"
        ]
        team["active_playoff_race_rank"] = playoff_state[
            "active_race_rank"
        ]
        team["active_playoff_race_games_back"] = playoff_state[
            "active_race_games_back"
        ]


def add_overall_legacy_fields(
    teams,
    regular_season_lookup,
    first_half_lookup,
    second_half_lookup,
    current_half_lookup,
    active_half,
):
    for team in teams:
        team_id = team["team_id"]
        regular_record = regular_season_lookup.get(team_id, {})
        raw = regular_record.get("raw", {})

        expected_record = find_expected_record(raw)
        vs500_record = find_split_record(raw, "winners")

        first_half_record = first_half_lookup.get(team_id)
        second_half_record = second_half_lookup.get(team_id)
        current_half_record = current_half_lookup.get(team_id)

        first_half_values = get_record_values(
            first_half_record["raw"]
            if first_half_record else None
        )
        second_half_values = get_record_values(
            second_half_record["raw"]
            if second_half_record else None
        )
        current_half_values = get_record_values(
            current_half_record["raw"]
            if current_half_record else None
        )

        # Fields retained so the current live HTML continues to work before
        # the four-view front end is deployed.
        team["xwl"] = format_record(expected_record)
        team["vs500"] = format_record(vs500_record)
        team["identity"] = "TBD"

        team["first_half_record"] = first_half_values["record"]
        team["first_half_wins"] = first_half_values["wins"]
        team["first_half_losses"] = first_half_values["losses"]
        team["first_half_pct"] = first_half_values["pct"]
        team["first_half_pct_num"] = first_half_values["pct_num"]
        team["first_half_division_rank"] = (
            first_half_record.get("division_rank")
            if first_half_record else None
        )
        team["first_half_clinch_indicator"] = (
            first_half_record.get("clinch_indicator")
            if first_half_record else None
        )

        team["second_half_record"] = second_half_values["record"]
        team["second_half_wins"] = second_half_values["wins"]
        team["second_half_losses"] = second_half_values["losses"]
        team["second_half_pct"] = second_half_values["pct"]
        team["second_half_pct_num"] = second_half_values["pct_num"]
        team["second_half_division_rank"] = (
            second_half_record.get("division_rank")
            if second_half_record else None
        )
        team["second_half_games_back"] = (
            second_half_record.get("games_back")
            if second_half_record else None
        )
        team["second_half_clinch_indicator"] = (
            second_half_record.get("clinch_indicator")
            if second_half_record else None
        )

        team["current_half_record"] = current_half_values["record"]
        team["current_half_wins"] = current_half_values["wins"]
        team["current_half_losses"] = current_half_values["losses"]
        team["current_half_pct"] = current_half_values["pct"]
        team["current_half_pct_num"] = current_half_values["pct_num"]
        team["active_half"] = active_half


def validate_game_selection_against_official(
    view_key,
    games_by_team,
    official_lookup,
):
    warnings = []

    if not official_lookup:
        return warnings

    for team_id, official in official_lookup.items():
        games = games_by_team.get(team_id, [])
        calculated = calculate_team_game_stats(team_id, games)

        expected_wins = official.get("wins", 0)
        expected_losses = official.get("losses", 0)
        expected_rs = official.get("runs_scored", 0)
        expected_ra = official.get("runs_allowed", 0)

        mismatches = []

        if calculated["wins"] != expected_wins:
            mismatches.append(
                f"W {calculated['wins']} != {expected_wins}"
            )

        if calculated["losses"] != expected_losses:
            mismatches.append(
                f"L {calculated['losses']} != {expected_losses}"
            )

        # Only compare run totals when the standings endpoint provides them.
        raw = official.get("raw", {})

        if raw.get("runsScored") is not None and calculated["rs"] != expected_rs:
            mismatches.append(
                f"RS {calculated['rs']} != {expected_rs}"
            )

        if raw.get("runsAllowed") is not None and calculated["ra"] != expected_ra:
            mismatches.append(
                f"RA {calculated['ra']} != {expected_ra}"
            )

        if mismatches:
            warnings.append(
                f"{view_key}: schedule-selected games for "
                f"{official.get('team', team_id)} do not match official "
                f"standings ({'; '.join(mismatches)})."
            )

    return warnings


def apply_power_index(
    view_key,
    teams,
    input_fingerprint,
    previous_snapshot,
    comparison_snapshot,
):
    if not teams:
        return [], False

    previous_team_map = get_snapshot_team_map(
        previous_snapshot,
        view_key,
    )

    previous_model_compatible = snapshot_view_model_compatible(
        previous_snapshot,
        view_key,
    )
    comparison_model_compatible = snapshot_view_model_compatible(
        comparison_snapshot,
        view_key,
    )

    # Weekly movement must compare like with like. A model-version change can
    # legitimately move ratings even with identical games, so an older-model
    # baseline is not treated as a team-strength trend.
    comparison_team_map = (
        get_snapshot_team_map(comparison_snapshot, view_key)
        if comparison_model_compatible
        else {}
    )

    previous_fingerprint = get_snapshot_view_fingerprint(
        previous_snapshot,
        view_key,
    )

    data_changed = previous_fingerprint != input_fingerprint

    diff_values = [get_power_diff_per_game(team) for team in teams]
    actual_win_values = [get_power_win_pct_num(team) for team in teams]

    for team in teams:
        power_diff_per_game = get_power_diff_per_game(team)
        power_win_pct_num = get_power_win_pct_num(team)

        diff_score = normalize(
            power_diff_per_game,
            diff_values,
        )

        actual_win_score = normalize(
            power_win_pct_num,
            actual_win_values,
        )

        opponent_strength_score = normalize_bounded(
            team["opponent_win_pct_num"],
            OWP_LOWER_BOUND,
            OWP_UPPER_BOUND,
        )

        weights = power_weights_for_view(view_key)
        raw_power_score = (
            weights["diff"] * diff_score
            + weights["win_pct"] * actual_win_score
            + weights["owp"] * opponent_strength_score
        )

        previous_team = previous_team_map.get(team["team_id"])
        previous_smoothed_power_score = get_previous_smoothed_power(
            previous_team,
            raw_power_score,
        )
        smoothing = get_view_smoothing_config(view_key)

        if not smoothing["enabled"]:
            # Recent is already stabilized by its 18-game full-weight core
            # plus a 12-game linear fade. Publishing the current raw score
            # directly avoids layering historical smoothing on top of the
            # explicit recency weighting.
            smoothed_power_score = raw_power_score
            compressed_power_score = compress_power_score(
                smoothed_power_score
            )
        elif previous_team and not previous_model_compatible:
            # Do not blend a new formula with smoothing state created by an
            # older model. This is especially important for a frozen view such
            # as First Half, which otherwise could retain the old model forever.
            smoothed_power_score = raw_power_score
            compressed_power_score = compress_power_score(
                smoothed_power_score
            )
        elif previous_team and not data_changed:
            smoothed_power_score = previous_smoothed_power_score

            # If the underlying model inputs are unchanged, carry forward the
            # exact previously published Power score. This prevents a repeated
            # workflow run from moving a rating by 0.1 solely because an older
            # snapshot stored the smoothing intermediate at one decimal place.
            compressed_power_score = get_previous_display_power(
                previous_team,
                compress_power_score(smoothed_power_score),
            )
        elif previous_team:
            smoothed_power_score = (
                previous_smoothed_power_score
                * smoothing["previous_weight"]
                + raw_power_score
                * smoothing["raw_weight"]
            )
            compressed_power_score = compress_power_score(
                smoothed_power_score
            )
        else:
            # New views begin from their current raw score rather than from an
            # arbitrary neutral value. Compression is still applied below.
            smoothed_power_score = raw_power_score
            compressed_power_score = compress_power_score(
                smoothed_power_score
            )

        previous_power_score = get_previous_display_power(
            previous_team,
            compressed_power_score,
        )

        comparison_team = comparison_team_map.get(team["team_id"])
        comparison_power_score = (
            comparison_team.get("power_score", compressed_power_score)
            if comparison_team else compressed_power_score
        )

        power_delta = (
            compressed_power_score
            - comparison_power_score
        )

        power_delta_direction = get_power_delta_direction(power_delta)

        team["power_diff_per_game"] = power_diff_per_game
        team["power_win_pct_num"] = power_win_pct_num
        team["diff_score"] = round(diff_score, 1)
        team["run_profile_score"] = round(diff_score, 1)
        team["actual_win_score"] = round(actual_win_score, 1)
        team["opponent_strength_score"] = round(
            opponent_strength_score,
            1,
        )
        team["owp_score"] = round(opponent_strength_score, 1)
        team["quality_record_score"] = round(
            opponent_strength_score,
            1,
        )
        team["raw_power_state"] = raw_power_score
        team["raw_power_score"] = round(raw_power_score, 1)
        team["smoothing_enabled"] = smoothing["enabled"]

        # Preserve the smoothing state at full floating-point precision for
        # the next run. The *_score fields remain rounded for readable JSON
        # and debugging, but they are no longer used as the primary state.
        team["previous_smoothed_power_state"] = (
            previous_smoothed_power_score
        )
        team["smoothed_power_state"] = smoothed_power_score
        team["previous_smoothed_power_score"] = round(
            previous_smoothed_power_score,
            1,
        )
        team["smoothed_power_score"] = round(
            smoothed_power_score,
            1,
        )

        # Retain the old field name as an alias for compatibility/debugging.
        team["displayed_power_score"] = round(
            smoothed_power_score,
            1,
        )
        team["previous_power_score"] = round(
            previous_power_score,
            1,
        )
        team["comparison_power_score"] = round(
            comparison_power_score,
            1,
        )
        team["power_score"] = round(compressed_power_score, 1)
        team["power_delta"] = round(power_delta, 1)
        team["power_delta_display"] = format_power_delta(power_delta)
        team["power_delta_direction"] = power_delta_direction
        team["power_delta_class"] = f"delta-{power_delta_direction}"

    teams = sorted(
        teams,
        key=lambda team: team["power_score"],
        reverse=True,
    )

    comparison_rank_map = {
        team_id: team.get("rank")
        for team_id, team in comparison_team_map.items()
        if team.get("rank") is not None
    }

    for index, team in enumerate(teams, start=1):
        team["rank"] = index

        comparison_rank = comparison_rank_map.get(team["team_id"])

        if comparison_rank is None:
            team["trend"] = "→"
        elif index < comparison_rank:
            team["trend"] = "↑"
        elif index > comparison_rank:
            team["trend"] = "↓"
        else:
            team["trend"] = "→"

    return teams, data_changed



# ---------------------------------------------------------------------------
# Playoff forecast helpers
# ---------------------------------------------------------------------------


def fetch_remaining_regular_season_games(
    texas_league_team_ids,
    start_date,
    season,
):
    """
    Fetch non-final Texas League regular-season games from start_date through
    the end of the calendar year. The API range is intentionally wider than
    the known regular-season window so the script does not need a hard-coded
    season-ending date; postseason games are removed by gameType.
    """
    remaining_games = []
    seen_game_pks = set()
    end_date = f"{season}-12-31"

    url = SCHEDULE_RANGE_URL.format(
        sport_id=SPORT_ID,
        league_id=LEAGUE_ID,
        start_date=start_date,
        end_date=end_date,
    )

    print("\nFetching remaining regular-season schedule:")
    print(url)

    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        data = response.json()

    except Exception as e:
        raise RuntimeError(
            f"Could not fetch remaining Texas League schedule: {e}"
        ) from e

    excluded_detailed_states = {
        "cancelled",
        "canceled",
        "postponed",
    }

    for date_block in data.get("dates", []):
        date_block_date = date_block.get("date")

        for game in date_block.get("games", []):
            game_pk = game.get("gamePk")

            if game_pk in seen_game_pks:
                continue

            game_type = game.get("gameType")

            # MLB StatsAPI uses R for regular-season games.
            if game_type not in (None, "R"):
                continue

            status = game.get("status", {})
            abstract_state = status.get("abstractGameState", "")
            detailed_state = status.get("detailedState", "")

            if abstract_state == "Final":
                continue

            if detailed_state.strip().lower() in excluded_detailed_states:
                continue

            away = game.get("teams", {}).get("away", {})
            home = game.get("teams", {}).get("home", {})

            away_team_data = away.get("team", {})
            home_team_data = home.get("team", {})

            away_team_id = away_team_data.get("id")
            home_team_id = home_team_data.get("id")

            if (
                away_team_id not in texas_league_team_ids
                or home_team_id not in texas_league_team_ids
            ):
                continue

            remaining_games.append({
                "game_pk": game_pk,
                "game_date": date_block_date,
                "game_datetime": game.get("gameDate"),
                "game_number": game.get("gameNumber", 1),
                "game_type": game_type,
                "status": detailed_state or abstract_state or "Scheduled",
                "abstract_state": abstract_state,
                "away_team_id": away_team_id,
                "away_team": normalize_team_name(
                    away_team_data.get("name", "Away"),
                    away_team_id, season,
                ),
                "home_team_id": home_team_id,
                "home_team": normalize_team_name(
                    home_team_data.get("name", "Home"),
                    home_team_id, season,
                ),
            })

            seen_game_pks.add(game_pk)

    remaining_games.sort(key=game_sort_key)

    print(
        "Remaining regular-season Texas League games fetched: "
        f"{len(remaining_games)}"
    )

    return remaining_games


def active_half_schedule(remaining_games, completed_games, active_half, calendar):
    if active_half not in (1, 2):
        raise ValueError("Active half is unknown")
    if active_half == 1 and not calendar:
        raise ValueError("Verified first-half schedule boundary unavailable")
    completed_ids = {game["game_pk"] for game in completed_games}
    result = []
    for game in remaining_games:
        if game["game_pk"] in completed_ids:
            continue
        if calendar:
            if active_half == 1 and game["game_date"] >= calendar["second_half_start"]:
                continue
            if active_half == 2 and game["game_date"] < calendar["second_half_start"]:
                continue
        result.append(game)
    return result


def validate_half_schedule(lookup, remaining, active_half, calendar, today, races):
    if len(lookup) != 10:
        return "Active-half standings are incomplete."
    counts = {tid: 0 for tid in lookup}
    seen = set()
    for game in remaining:
        pk = game["game_pk"]
        a, h = game["away_team_id"], game["home_team_id"]
        if type(pk) is not int or pk in seen or a == h or a not in counts or h not in counts:
            return "Active-half schedule contains an invalid or duplicate matchup."
        seen.add(pk)
        counts[a] += 1
        counts[h] += 1
    # The published Texas League schedule has 69 games per half. A modest
    # tolerance allows cancellations; a grossly incomplete feed is not a
    # completed season. Shortened future seasons require explicit review.
    totals = {tid: row.get("games", 0) + counts[tid] for tid, row in lookup.items()}
    if any(not 60 <= total <= 75 for total in totals.values()):
        return "Active-half schedule totals are outside the expected 60–75 games per club."
    if (calendar and calendar["opening_day"].startswith("2027") and
            total_team_games(lookup) == 0 and any(total != 69 for total in totals.values())):
        return "The opening 2027 half schedule must account for all 69 scheduled games per club."
    if calendar and not remaining and any(r.get("race_status") == "ACTIVE" for r in races.values()):
        ending = calendar["first_half_end"] if active_half == 1 else calendar["regular_season_end"]
        if today.isoformat() < ending:
            return "Remaining schedule is empty before the active half ends."
    return None


def build_remaining_schedule_fingerprint(remaining_games):
    payload = [
        {
            "game_pk": game.get("game_pk"),
            "game_date": game.get("game_date"),
            "game_datetime": game.get("game_datetime"),
            "game_number": game.get("game_number"),
            "away_team_id": game.get("away_team_id"),
            "home_team_id": game.get("home_team_id"),
            "status": game.get("status"),
        }
        for game in remaining_games
    ]

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def standardize_team_values(team_value_map):
    if not team_value_map:
        return {}

    values = list(team_value_map.values())
    mean_value = sum(values) / len(values)
    variance = sum(
        (value - mean_value) ** 2
        for value in values
    ) / len(values)

    standard_deviation = math.sqrt(variance)

    if standard_deviation <= 1e-12:
        return {
            team_id: 0.0
            for team_id in team_value_map
        }

    return {
        team_id: (value - mean_value) / standard_deviation
        for team_id, value in team_value_map.items()
    }


def build_playoff_forecast_strengths(views):
    """
    Combine raw, unsmoothed Power signals after standardizing each view across
    the league. Independent view normalization means raw scores from different
    views should not be averaged directly without this standardization step.
    """
    view_z_scores = {}
    raw_values_by_view = {}

    for view_key, weight in PLAYOFF_FORECAST_VIEW_WEIGHTS.items():
        view = views.get(view_key, {})
        teams = view.get("teams", [])

        values = {
            team["team_id"]: float(
                team.get(
                    "raw_power_state",
                    team.get("raw_power_score", 50.0),
                )
            )
            for team in teams
        }

        raw_values_by_view[view_key] = values
        view_z_scores[view_key] = standardize_team_values(values)

    team_ids = set()

    for values in raw_values_by_view.values():
        team_ids.update(values)

    strengths = {}
    overall_games = {row["team_id"]: row.get("games", 0) for row in views.get("overall", {}).get("teams", [])}

    for team_id in team_ids:
        weighted_z = 0.0
        weight_used = 0.0
        components = {}

        for view_key, weight in PLAYOFF_FORECAST_VIEW_WEIGHTS.items():
            if team_id not in view_z_scores.get(view_key, {}):
                continue

            z_value = view_z_scores[view_key][team_id]
            weighted_z += weight * z_value
            weight_used += weight

            components[view_key] = {
                "weight": weight,
                "raw_power": round(
                    raw_values_by_view[view_key][team_id],
                    4,
                ),
                "z_score": round(z_value, 6),
            }

        if weight_used > 0:
            weighted_z /= weight_used

        sample_games = overall_games.get(team_id, 0)
        confidence = sample_games / (sample_games + PLAYOFF_FORECAST_PRIOR_GAMES)
        weighted_z *= confidence
        display_strength = (
            50.0
            + PLAYOFF_FORECAST_POINTS_PER_Z * weighted_z
        )

        strengths[team_id] = {
            "forecast_z": weighted_z,
            "forecast_strength": display_strength,
            "confidence_weight": confidence,
            "games_observed": sample_games,
            "components": components,
        }

    return strengths


def estimate_home_field_advantage(completed_games):
    decisions = 0
    home_wins = 0

    for game in completed_games:
        away_score = game.get("away_score")
        home_score = game.get("home_score")

        if away_score is None or home_score is None:
            continue

        if away_score == home_score:
            continue

        decisions += 1

        if home_score > away_score:
            home_wins += 1

    empirical_pct = (
        home_wins / decisions
        if decisions else 0.500
    )

    # Use the historically fitted intercept exactly as validated. The
    # current-season empirical rate is reported but does not change the fit.
    home_logit = PLAYOFF_FORECAST_HOME_LOGIT
    shrunk_pct = logistic(home_logit)

    return {
        "completed_games": decisions,
        "home_wins": home_wins,
        "empirical_home_win_pct": empirical_pct,
        "shrunk_home_win_pct": shrunk_pct,
        "home_logit": home_logit,
    }


def logistic(value):
    if value >= 0:
        exponent = math.exp(-value)
        return 1.0 / (1.0 + exponent)

    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


def calculate_matchup_probabilities(
    remaining_games,
    forecast_strengths,
    home_field,
):
    games_with_probabilities = []

    for game in remaining_games:
        away_team_id = game["away_team_id"]
        home_team_id = game["home_team_id"]

        away_strength = forecast_strengths.get(
            away_team_id,
            {"forecast_z": 0.0},
        )
        home_strength = forecast_strengths.get(
            home_team_id,
            {"forecast_z": 0.0},
        )

        strength_logit = (
            PLAYOFF_FORECAST_LOGIT_PER_Z
            * (
                home_strength["forecast_z"]
                - away_strength["forecast_z"]
            )
        )

        home_win_probability = logistic(
            strength_logit + home_field["home_logit"]
        )

        home_win_probability = max(
            PLAYOFF_FORECAST_MIN_GAME_WIN_PROB,
            min(
                PLAYOFF_FORECAST_MAX_GAME_WIN_PROB,
                home_win_probability,
            ),
        )

        games_with_probabilities.append({
            **game,
            "away_win_probability": 1.0 - home_win_probability,
            "home_win_probability": home_win_probability,
        })

    return games_with_probabilities


def build_completed_result_history(
    completed_games,
    texas_league_team_ids,
):
    history = {
        team_id: []
        for team_id in texas_league_team_ids
    }

    for game in sorted(completed_games, key=game_sort_key):
        away_team_id = game["away_team_id"]
        home_team_id = game["home_team_id"]
        away_score = game["away_score"]
        home_score = game["home_score"]

        if away_score > home_score:
            away_result = 1
            home_result = 0
        elif home_score > away_score:
            away_result = 0
            home_result = 1
        else:
            continue

        if away_team_id in history:
            history[away_team_id].append(away_result)

        if home_team_id in history:
            history[home_team_id].append(home_result)

    return history


def build_base_second_half_h2h(second_half_games_by_team):
    """
    Build a directional head-to-head matrix from unique completed second-half
    games. matrix[a][b] = {"wins": wins by a over b, "games": games a vs b}.
    """
    matrix = {}
    seen_game_pks = set()

    unique_games = []

    for games in second_half_games_by_team.values():
        for game in games:
            game_pk = game.get("game_pk")

            if game_pk in seen_game_pks:
                continue

            seen_game_pks.add(game_pk)
            unique_games.append(game)

    unique_games.sort(key=game_sort_key)

    for game in unique_games:
        away_id = game["away_team_id"]
        home_id = game["home_team_id"]
        away_score = game["away_score"]
        home_score = game["home_score"]

        matrix.setdefault(
            away_id,
            {},
        ).setdefault(
            home_id,
            {"wins": 0, "games": 0},
        )

        matrix.setdefault(
            home_id,
            {},
        ).setdefault(
            away_id,
            {"wins": 0, "games": 0},
        )

        matrix[away_id][home_id]["games"] += 1
        matrix[home_id][away_id]["games"] += 1

        if away_score > home_score:
            matrix[away_id][home_id]["wins"] += 1
        elif home_score > away_score:
            matrix[home_id][away_id]["wins"] += 1

    return matrix


def last_n_combined_win_pct(
    team_id,
    n,
    completed_result_history,
    simulated_future_results,
):
    past = completed_result_history.get(team_id, [])
    future = simulated_future_results.get(team_id, [])

    if len(future) >= n:
        selected = future[-n:]
    else:
        needed_from_past = n - len(future)
        selected = past[-needed_from_past:] + future

    if not selected:
        return 0.500

    return sum(selected) / len(selected)


def head_to_head_pct_among_tied(
    team_id,
    tied_team_ids,
    base_second_half_h2h,
    simulated_games,
    simulated_winners,
):
    tied_set = set(tied_team_ids)
    wins = 0
    games = 0

    for opponent_id in tied_set:
        if opponent_id == team_id:
            continue

        base = (
            base_second_half_h2h
            .get(team_id, {})
            .get(opponent_id, {})
        )

        wins += base.get("wins", 0)
        games += base.get("games", 0)

    for game, winner_id in zip(
        simulated_games,
        simulated_winners,
    ):
        away_id = game["away_team_id"]
        home_id = game["home_team_id"]

        if (
            away_id not in tied_set
            or home_id not in tied_set
        ):
            continue

        if team_id not in (away_id, home_id):
            continue

        games += 1

        if winner_id == team_id:
            wins += 1

    return wins / games if games else 0.500


def filter_best_by_metric(team_ids, metric_by_team):
    if not team_ids:
        return []

    best_value = max(
        metric_by_team[team_id]
        for team_id in team_ids
    )

    return [
        team_id
        for team_id in team_ids
        if abs(metric_by_team[team_id] - best_value) <= 1e-12
    ]


def resolve_playoff_tie(
    tied_team_ids,
    base_second_half_h2h,
    simulated_games,
    simulated_winners,
    completed_result_history,
    simulated_future_results,
    rng,
):
    candidates = list(tied_team_ids)

    h2h_metrics = {
        team_id: head_to_head_pct_among_tied(
            team_id,
            candidates,
            base_second_half_h2h,
            simulated_games,
            simulated_winners,
        )
        for team_id in candidates
    }

    candidates = filter_best_by_metric(
        candidates,
        h2h_metrics,
    )

    if len(candidates) == 1:
        return candidates[0], "second_half_head_to_head"

    # Official MiLB procedure next compares overall winning percentage over
    # the final 20 games, then 21, 22, and so on until the tie breaks.
    max_history_length = max(
        len(completed_result_history.get(team_id, []))
        + len(simulated_future_results.get(team_id, []))
        for team_id in candidates
    )

    for n in range(20, max_history_length + 1):
        last_n_metrics = {
            team_id: last_n_combined_win_pct(
                team_id,
                n,
                completed_result_history,
                simulated_future_results,
            )
            for team_id in candidates
        }

        candidates = filter_best_by_metric(
            candidates,
            last_n_metrics,
        )

        if len(candidates) == 1:
            return candidates[0], f"overall_last_{n}"

    # The published procedure should resolve a practical tie before this point.
    # Keep a deterministic seeded fallback so the simulation never fails if an
    # extraordinary exact tie survives every official comparison available.
    return rng.choice(candidates), "seeded_unresolved_fallback"


def current_second_half_records(second_half_lookup):
    return {
        team_id: {
            "wins": team.get("wins", 0),
            "losses": team.get("losses", 0),
        }
        for team_id, team in second_half_lookup.items()
    }


def build_forecast_fingerprint(
    playoff_races,
    second_half_lookup,
    forecast_strengths,
    remaining_schedule_fingerprint,
    completed_game_fingerprint,
    second_half_game_fingerprint,
    home_field,
):
    payload = {
        "forecast_model_version": PLAYOFF_FORECAST_MODEL_VERSION,
        "simulations": PLAYOFF_FORECAST_SIMULATIONS,
        "view_weights": PLAYOFF_FORECAST_VIEW_WEIGHTS,
        "logit_per_z": PLAYOFF_FORECAST_LOGIT_PER_Z,
        "min_game_win_prob": PLAYOFF_FORECAST_MIN_GAME_WIN_PROB,
        "max_game_win_prob": PLAYOFF_FORECAST_MAX_GAME_WIN_PROB,
        "remaining_schedule_fingerprint": remaining_schedule_fingerprint,
        "completed_game_fingerprint": completed_game_fingerprint,
        "second_half_game_fingerprint": second_half_game_fingerprint,
        "home_field": {
            "completed_games": home_field["completed_games"],
            "home_wins": home_field["home_wins"],
            "shrunk_home_win_pct": round(
                home_field["shrunk_home_win_pct"],
                10,
            ),
        },
        "second_half_records": {
            str(team_id): {
                "wins": record.get("wins", 0),
                "losses": record.get("losses", 0),
            }
            for team_id, record in sorted(second_half_lookup.items())
        },
        "strengths": {
            str(team_id): round(
                data["forecast_z"],
                10,
            )
            for team_id, data in sorted(forecast_strengths.items())
        },
        "race_status": {division: [race.get("active_half"), race.get("race_status"),
                                      (race.get("clinched_team") or {}).get("team_id")]
                                    + ([race["confirmed_open_berth_team_id"]]
                                       if race.get("confirmed_open_berth_team_id") is not None else [])
                        for division, race in sorted(playoff_races.items())},
        "eligible_team_ids": {
            division: [
                row.get("team_id")
                for row in race.get("eligible_teams", [])
            ]
            for division, race in sorted(playoff_races.items())
        },
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def simulate_playoff_forecast(
    playoff_races,
    second_half_lookup,
    remaining_games,
    forecast_strengths,
    completed_games,
    second_half_games_by_team,
    completed_game_fingerprint,
    second_half_game_fingerprint,
    previous_snapshot,
):
    if not PLAYOFF_FORECAST_ENABLED:
        return {
            "enabled": False,
            "status": "disabled",
        }

    halves = {race.get("active_half") for race in playoff_races.values()}
    active_half = next(iter(halves)) if len(halves) == 1 else None

    if active_half not in (1, 2) or not second_half_lookup:
        return {
            "enabled": True,
            "status": "unavailable",
            "model_version": PLAYOFF_FORECAST_MODEL_VERSION,
            "simulations": 0,
            "team_probabilities": {},
            "remaining_schedule": [],
            "note": (
                "An active half and complete standings are required."
            ),
        }

    home_field = estimate_home_field_advantage(completed_games)

    games_with_probabilities = calculate_matchup_probabilities(
        remaining_games,
        forecast_strengths,
        home_field,
    )

    remaining_schedule_fingerprint = (
        build_remaining_schedule_fingerprint(
            remaining_games
        )
    )

    forecast_fingerprint = build_forecast_fingerprint(
        playoff_races,
        second_half_lookup,
        forecast_strengths,
        remaining_schedule_fingerprint,
        completed_game_fingerprint,
        second_half_game_fingerprint,
        home_field,
    )

    simulation_count = (
        PLAYOFF_FORECAST_SIMULATIONS
        if games_with_probabilities
        else 1
    )

    forecast_status = (
        "active"
        if games_with_probabilities
        else "first_half_complete" if active_half == 1 else "season_complete"
    )

    previous_forecast = previous_snapshot.get(
        "playoff_forecast",
        {},
    )

    if (
        previous_forecast.get("forecast_fingerprint")
        == forecast_fingerprint
        and previous_forecast.get("status") == forecast_status
    ):
        reused = dict(previous_forecast)
        reused["reused_previous_result"] = True
        reused["remaining_schedule"] = games_with_probabilities
        # Refresh display labels even when the numerical simulation is cached.
        # Do not mutate the previous snapshot or change deterministic odds.
        reused["team_probabilities"] = {
            key: {**row, "team": second_half_lookup.get(row.get("team_id"), {}).get("team", row.get("team"))}
            for key, row in previous_forecast.get("team_probabilities", {}).items()
        }
        print(
            "Playoff forecast inputs are unchanged; "
            "reusing previous deterministic simulation result."
        )
        return reused

    seed = int(forecast_fingerprint[:16], 16)
    rng = random.Random(seed)

    team_ids = sorted(second_half_lookup)
    current_records = current_second_half_records(
        second_half_lookup
    )

    base_second_half_h2h = build_base_second_half_h2h(
        second_half_games_by_team
    )

    completed_result_history = build_completed_result_history(
        completed_games,
        set(team_ids),
    )

    berth_counts = {
        team_id: 0
        for team_id in team_ids
    }

    final_wins_sum = {
        team_id: 0.0
        for team_id in team_ids
    }

    final_losses_sum = {
        team_id: 0.0
        for team_id in team_ids
    }

    tiebreak_method_counts = {}

    eligible_by_division = {
        division: [
            row["team_id"]
            for row in race.get("eligible_teams", [])
        ]
        for division, race in playoff_races.items()
    }

    clinched_open_berth_by_division = {}

    for division, race in playoff_races.items():
        if race.get("race_status") != "SECOND_HALF_CLINCHED":
            continue

        confirmed_id = race.get("confirmed_open_berth_team_id")
        if confirmed_id is not None:
            clinched_open_berth_by_division[division] = confirmed_id

    for _ in range(simulation_count):
        simulated_wins = {
            team_id: current_records.get(
                team_id,
                {"wins": 0},
            )["wins"]
            for team_id in team_ids
        }

        simulated_losses = {
            team_id: current_records.get(
                team_id,
                {"losses": 0},
            )["losses"]
            for team_id in team_ids
        }

        simulated_future_results = {
            team_id: []
            for team_id in team_ids
        }

        simulated_winners = []

        for game in games_with_probabilities:
            away_id = game["away_team_id"]
            home_id = game["home_team_id"]

            home_won = (
                rng.random()
                < game["home_win_probability"]
            )

            if home_won:
                winner_id = home_id
                loser_id = away_id
                simulated_future_results[home_id].append(1)
                simulated_future_results[away_id].append(0)
            else:
                winner_id = away_id
                loser_id = home_id
                simulated_future_results[away_id].append(1)
                simulated_future_results[home_id].append(0)

            simulated_wins[winner_id] += 1
            simulated_losses[loser_id] += 1
            simulated_winners.append(winner_id)

        for team_id in team_ids:
            final_wins_sum[team_id] += simulated_wins[team_id]
            final_losses_sum[team_id] += simulated_losses[team_id]

        for division, eligible_team_ids in eligible_by_division.items():
            if not eligible_team_ids:
                continue

            clinched_winner = clinched_open_berth_by_division.get(
                division
            )

            if clinched_winner is not None:
                berth_counts[clinched_winner] += 1
                tiebreak_method_counts["officially_clinched"] = (
                    tiebreak_method_counts.get(
                        "officially_clinched",
                        0,
                    )
                    + 1
                )
                continue

            pct_by_team = {}

            for team_id in eligible_team_ids:
                wins = simulated_wins[team_id]
                losses = simulated_losses[team_id]
                games = wins + losses

                pct_by_team[team_id] = (
                    wins / games
                    if games else 0.0
                )

            best_pct = max(pct_by_team.values())

            tied_team_ids = [
                team_id
                for team_id, pct in pct_by_team.items()
                if abs(pct - best_pct) <= 1e-12
            ]

            if len(tied_team_ids) == 1:
                berth_winner = tied_team_ids[0]
                method = "winning_percentage"
            else:
                berth_winner, method = resolve_playoff_tie(
                    tied_team_ids,
                    base_second_half_h2h,
                    games_with_probabilities,
                    simulated_winners,
                    completed_result_history,
                    simulated_future_results,
                    rng,
                )

            if active_half == 1 and method == "second_half_head_to_head":
                method = "first_half_head_to_head"
            berth_counts[berth_winner] += 1
            tiebreak_method_counts[method] = (
                tiebreak_method_counts.get(method, 0) + 1
            )

    team_probabilities = {}

    for team_id in team_ids:
        probability = (
            berth_counts[team_id]
            / simulation_count
        )

        expected_final_wins = (
            final_wins_sum[team_id]
            / simulation_count
        )

        expected_final_losses = (
            final_losses_sum[team_id]
            / simulation_count
        )

        remaining_games_for_team = sum(
            1
            for game in games_with_probabilities
            if team_id in (
                game["away_team_id"],
                game["home_team_id"],
            )
        )

        team_probabilities[str(team_id)] = {
            "team_id": team_id,
            "team": second_half_lookup.get(
                team_id,
                {},
            ).get("team"),
            "open_berth_probability": probability,
            "open_berth_probability_display": (
                f"{100 * probability:.1f}%"
            ),
            "remaining_games": remaining_games_for_team,
            "expected_final_second_half_wins": round(
                expected_final_wins,
                2,
            ) if active_half == 2 else None,
            "expected_final_second_half_losses": round(
                expected_final_losses,
                2,
            ) if active_half == 2 else None,
            "expected_final_active_half_wins": round(expected_final_wins, 2),
            "expected_final_active_half_losses": round(expected_final_losses, 2),
            "expected_final_active_half_record": (
                f"{expected_final_wins:.1f}-{expected_final_losses:.1f}"
            ),
            # Compatibility aliases for the existing second-half schema.
            "expected_final_second_half_record": (
                f"{expected_final_wins:.1f}-{expected_final_losses:.1f}" if active_half == 2 else None
            ),
            "forecast_strength": round(
                forecast_strengths.get(
                    team_id,
                    {"forecast_strength": 50.0},
                )["forecast_strength"],
                1,
            ),
            "forecast_z": round(
                forecast_strengths.get(
                    team_id,
                    {"forecast_z": 0.0},
                )["forecast_z"],
                6,
            ),
        }

    return {
        "enabled": True,
        "status": forecast_status,
        "model_version": PLAYOFF_FORECAST_MODEL_VERSION,
        "calibration_status": "game_level_backtested_berth_validation_pending",
        "active_half": active_half,
        "probability_scope": "first_half_berth" if active_half == 1 else "remaining_second_half_berth",
        "simulations": simulation_count,
        "deterministic_seed": seed,
        "forecast_fingerprint": forecast_fingerprint,
        "remaining_schedule_fingerprint": (
            remaining_schedule_fingerprint
        ),
        "completed_game_fingerprint": completed_game_fingerprint,
        "second_half_game_fingerprint": second_half_game_fingerprint,
        "reused_previous_result": False,
        "strength_model": {
            "source_score": "raw_power_state",
            "standardization": (
                "Each selected Power view is z-standardized across the "
                "10-team league before weighting."
            ),
            "weights": PLAYOFF_FORECAST_VIEW_WEIGHTS,
            "confidence_prior_games": PLAYOFF_FORECAST_PRIOR_GAMES,
            "calibration_training_seasons": PLAYOFF_FORECAST_TRAINING_SEASONS,
            "calibration_training_games": PLAYOFF_FORECAST_TRAINING_GAMES,
            "display_points_per_z": (
                PLAYOFF_FORECAST_POINTS_PER_Z
            ),
            "matchup_logit_per_z_difference": (
                PLAYOFF_FORECAST_LOGIT_PER_Z
            ),
            "single_game_probability_floor": (
                PLAYOFF_FORECAST_MIN_GAME_WIN_PROB
            ),
            "single_game_probability_ceiling": (
                PLAYOFF_FORECAST_MAX_GAME_WIN_PROB
            ),
        },
        "home_field": {
            "method": (
                "Fixed historical home intercept fitted with the 2024–2026 matchup model."
            ),
            "calibrated_home_logit": PLAYOFF_FORECAST_HOME_LOGIT,
            "completed_games": home_field["completed_games"],
            "home_wins": home_field["home_wins"],
            "empirical_home_win_pct": round(
                home_field["empirical_home_win_pct"],
                6,
            ),
            "shrunk_home_win_pct": round(
                home_field["shrunk_home_win_pct"],
                6,
            ),
        },
        "tiebreakers": {
            "order": [
                "first_half_head_to_head" if active_half == 1 else "second_half_head_to_head",
                "overall_last_20",
                "overall_last_21_plus_until_broken",
            ],
            "simulation_resolution_counts": (
                tiebreak_method_counts
            ),
        },
        "remaining_regular_season_games": len(games_with_probabilities),
        "remaining_active_half_games": len(games_with_probabilities),
        "team_probabilities": team_probabilities,
        "remaining_schedule": games_with_probabilities,
        "note": (
            "These are model estimates, not official probabilities. "
            "Game-level probabilities were calibrated on 2024–2026 results. "
            "First-half probabilities are for the first berth only, not eventual postseason qualification. "
            "Berth-level calibration remains provisional."
        ),
    }


def attach_playoff_forecast_to_data(
    playoff_races,
    views,
    first_half_winners,
    playoff_forecast,
):
    probabilities = playoff_forecast.get(
        "team_probabilities",
        {},
    )

    first_half_winner_ids = {
        winner["team_id"]
        for winner in first_half_winners.values()
        if winner.get("team_id") is not None
    }

    for division, race in playoff_races.items():
        for row in race.get("eligible_teams", []):
            team_probability = probabilities.get(
                str(row["team_id"]),
                {},
            )

            row["forecast_strength"] = (
                team_probability.get("forecast_strength")
            )
            row["remaining_games"] = (
                team_probability.get("remaining_games")
            )
            row["open_berth_probability"] = (
                team_probability.get(
                    "open_berth_probability"
                )
            )
            row["open_berth_probability_display"] = (
                team_probability.get(
                    "open_berth_probability_display"
                )
            )
            row["expected_final_active_half_record"] = team_probability.get("expected_final_active_half_record")
            row["expected_final_second_half_wins"] = (
                team_probability.get(
                    "expected_final_second_half_wins"
                )
            )
            row["expected_final_second_half_losses"] = (
                team_probability.get(
                    "expected_final_second_half_losses"
                )
            )
            row["expected_final_second_half_record"] = (
                team_probability.get(
                    "expected_final_second_half_record"
                )
            )

        leader = race.get("open_berth_leader")

        if leader:
            leader_probability = probabilities.get(
                str(leader["team_id"]),
                {},
            )

            leader["open_berth_probability"] = (
                leader_probability.get(
                    "open_berth_probability"
                )
            )
            leader["open_berth_probability_display"] = (
                leader_probability.get(
                    "open_berth_probability_display"
                )
            )

    for view in views.values():
        for team in view.get("teams", []):
            team_id = team["team_id"]
            team_probability = probabilities.get(
                str(team_id),
                {},
            )

            open_probability = team_probability.get(
                "open_berth_probability",
                None,
            )

            already_clinched = team_id in first_half_winner_ids

            team["forecast_strength"] = (
                team_probability.get("forecast_strength")
            )
            team["remaining_games"] = (
                team_probability.get("remaining_games")
            )
            team["open_berth_probability"] = (
                0.0 if already_clinched else open_probability
            )
            team["open_berth_probability_display"] = (
                "0.0%"
                if already_clinched
                else team_probability.get(
                    "open_berth_probability_display"
                )
            )
            team["active_half_berth_probability"] = (
                1.0 if already_clinched and playoff_forecast.get("active_half") == 1 else team["open_berth_probability"]
            )
            team["playoff_berth_probability"] = (
                1.0 if already_clinched else open_probability if playoff_forecast.get("active_half") == 2 else None
            )
            team["playoff_berth_probability_display"] = (
                "100.0%" if already_clinched else
                team_probability.get("open_berth_probability_display") if playoff_forecast.get("active_half") == 2 else None
            )
            team["expected_final_active_half_record"] = team_probability.get("expected_final_active_half_record")
            team["expected_final_second_half_record"] = (
                team_probability.get(
                    "expected_final_second_half_record"
                )
            )


# ---------------------------------------------------------------------------
# Main program
# ---------------------------------------------------------------------------


def main(run_now_utc=None):
    """Run the complete update; a supplied clock allows isolated lifecycle tests."""
    run_now_utc = run_now_utc or datetime.now(timezone.utc)
    run_now_local = run_now_utc.astimezone(LEAGUE_TIMEZONE)
    today = run_now_local.date()

    season, regular_season_data = resolve_season(today)

    # Completed archives are immutable. Keep the current dashboard untouched
    # during offseason fallback (including API outages after rollover).
    archive_path = Path("data/archive") / str(season) / "manifest.json"
    if archive_path.is_file():
        archive_manifest = json.loads(archive_path.read_text(encoding="utf-8"))
        archive_standings_path = archive_path.with_name("standings.json")
        if (
            archive_manifest.get("season") == season
            and archive_manifest.get("status") == "complete"
            and archive_standings_path.is_file()
        ):
            print(f"Season {season} is archived; no live data or snapshots written.")
            raise SystemExit(0)

    season_start_date = f"{season}-01-01"

    first_half_data = fetch_standings(
        season,
        "firstHalf",
        required=False,
    )
    second_half_data = fetch_standings(
        season,
        "secondHalf",
        required=False,
    )
    current_half_data = fetch_standings(
        season,
        "currentHalf",
        required=False,
    )

    regular_season_lookup = build_standings_lookup(
        regular_season_data, season
    )
    # Ten API rows are not necessarily ten unique clubs. Never replace the
    # last good snapshot with a partial league or invalid division alignment.
    if (len(regular_season_lookup) != 10
            or any(sum(row["division"] == division for row in regular_season_lookup.values()) != 5
                   for division in EXPECTED_DIVISIONS)):
        raise RuntimeError("Could not locate valid Texas League standings: expected ten unique clubs in two five-team divisions")

    first_half_lookup = build_standings_lookup(first_half_data, season)
    second_half_lookup = build_standings_lookup(second_half_data, season)
    current_half_lookup = build_standings_lookup(current_half_data, season)

    calendar = season_calendar(season)
    active_half, active_half_detection_method = resolve_active_half(
        today, calendar, regular_season_lookup, first_half_lookup,
        second_half_lookup, current_half_lookup,
    )
    if active_half == 1 and not total_team_games(second_half_lookup) and (
        set(first_half_lookup) != set(regular_season_lookup)
        or not records_match(first_half_lookup, regular_season_lookup)
    ):
        first_half_lookup = regular_season_lookup

    all_ids = set(regular_season_lookup)
    # At the known split boundary, require a complete second-half table even
    # if its record is still 0–0. A delayed endpoint must not turn the clock
    # backwards to a fictitious first-half race.
    second_half_due = calendar and today.isoformat() >= calendar["second_half_start"]
    if (active_half == 2 or second_half_due) and set(second_half_lookup) != all_ids:
        raise RuntimeError("Incomplete secondHalf standings; preserving last verified snapshot")
    if active_half not in (1, 2):
        raise RuntimeError("Active half could not be verified; preserving last verified snapshot")
    if active_half == 2 or second_half_due:
        if set(first_half_lookup) != all_ids:
            raise RuntimeError("Incomplete firstHalf standings; preserving last verified snapshot")
        if any(regular_season_lookup[tid][stat] != first_half_lookup[tid][stat] + second_half_lookup[tid][stat]
               for tid in all_ids for stat in ("wins", "losses")):
            raise RuntimeError("Overall and half-season records do not reconcile; preserving last verified snapshot")
        if active_half != 2:
            raise RuntimeError("Second half could not be verified at the calendar boundary")

    first_half_winners = find_first_half_winners(
        first_half_lookup,
        active_half,
    )

    playoff_races = build_playoff_races(
        regular_season_lookup,
        first_half_lookup,
        second_half_lookup,
        current_half_lookup,
        first_half_winners,
        active_half,
    )

    team_playoff_state = build_team_playoff_state(playoff_races)

    comparison_snapshot_path = find_comparison_snapshot(today)
    comparison_snapshot = load_json_file(comparison_snapshot_path)
    previous_snapshot = load_json_file(OUTPUT_PATH)

    # Never carry a prior year's rating/smoothing state into a new season.
    if previous_snapshot and previous_snapshot.get("season") != season:
        prior_season = previous_snapshot.get("season")
        if type(prior_season) is not int or prior_season >= season:
            raise RuntimeError("Refusing an invalid or backwards season rollover")
        prior_archive = Path("data/archive") / str(prior_season)
        prior_manifest = load_json_file(prior_archive / "manifest.json")
        prior_standings = load_json_file(prior_archive / "standings.json")
        if not (
            prior_manifest and prior_manifest.get("status") == "complete"
            and prior_manifest.get("season") == prior_season
            and prior_standings and prior_standings.get("season") == prior_season
        ):
            raise RuntimeError(f"Season {prior_season} must be archived before rollover")
        previous_snapshot = {}
    if comparison_snapshot and comparison_snapshot.get("season") != season:
        comparison_snapshot = {}
        comparison_snapshot_path = None

    if comparison_snapshot_path:
        print(
            "Comparing trends and power deltas against weekly baseline "
            f"{comparison_snapshot_path}"
        )
    else:
        print(
            "No weekly baseline snapshot found. "
            "Trends and power deltas will default to neutral."
        )

    texas_league_team_ids = set(regular_season_lookup)

    if not texas_league_team_ids:
        raise RuntimeError(
            "No Texas League teams were found in regular-season standings."
        )

    print("\nTexas League team IDs:")
    print(sorted(texas_league_team_ids))

    completed_games = get_completed_games(
        texas_league_team_ids,
        season_start_date,
        today.isoformat(),
    )

    remaining_games = fetch_remaining_regular_season_games(
        texas_league_team_ids,
        today.isoformat(),
        season,
    )

    all_games_by_team = build_team_game_history(
        completed_games,
        texas_league_team_ids,
    )

    view_game_sets = build_view_game_sets(
        all_games_by_team,
        first_half_lookup,
        second_half_lookup,
        active_half,
    )

    previous_games = build_previous_games(completed_games)

    view_official_lookups = {
        "overall": regular_season_lookup,
        "first_half": first_half_lookup,
        "second_half": second_half_lookup,
        "recent": {},
    }

    view_validation_warnings = []

    for view_key in ("overall", "first_half", "second_half"):
        official_lookup = view_official_lookups[view_key]

        if official_lookup:
            view_validation_warnings.extend(
                validate_game_selection_against_official(
                    view_key,
                    view_game_sets[view_key],
                    official_lookup,
                )
            )

    if view_validation_warnings:
        # An inconsistent completed ledger also contaminates OWP and Recent,
        # not just the postseason forecast; retain the last verified ratings.
        raise RuntimeError("Game results do not match official standings: " + "; ".join(view_validation_warnings))

    views = {}

    for view_key, config in VIEW_CONFIG.items():
        official_lookup = view_official_lookups[view_key]
        games_by_team = view_game_sets[view_key]

        view_teams = build_base_view_teams(
            view_key,
            regular_season_lookup,
            official_lookup,
            games_by_team,
        )

        add_common_team_context(
            view_teams,
            team_playoff_state,
            first_half_winners,
        )

        if view_key == "overall":
            add_overall_legacy_fields(
                view_teams,
                regular_season_lookup,
                first_half_lookup,
                second_half_lookup,
                current_half_lookup,
                active_half,
            )

        game_fingerprint = build_game_fingerprint(
            view_key,
            games_by_team,
        )

        input_fingerprint = build_input_fingerprint(
            view_key,
            view_teams,
            game_fingerprint,
        )

        ranked_teams, data_changed = apply_power_index(
            view_key,
            view_teams,
            input_fingerprint,
            previous_snapshot,
            comparison_snapshot,
        )

        team_game_counts = {
            team["team"]: team["games_in_view"]
            for team in ranked_teams
        }

        views[view_key] = {
            "key": view_key,
            "label": config["label"],
            "description": config["description"],
            "standings_type": config["standings_type"],
            "window_type": (
                "rolling"
                if view_key == "recent"
                else "fixed_then_frozen"
                if view_key == "first_half"
                else "expanding"
            ),
            "max_games_per_team": (
                RECENT_MAX_GAMES
                if view_key == "recent" else None
            ),
            "unique_games_selected": unique_game_count(games_by_team),
            "team_game_counts": team_game_counts,
            "game_fingerprint": game_fingerprint,
            "input_fingerprint": input_fingerprint,
            "model_signature_hash": power_model_signature_hash(view_key),
            "data_changed_since_previous_run": data_changed,
            "previous_model_compatible": snapshot_view_model_compatible(
                previous_snapshot,
                view_key,
            ),
            "comparison_model_compatible": snapshot_view_model_compatible(
                comparison_snapshot,
                view_key,
            ),
            "smoothing": get_view_smoothing_config(view_key),
            "teams": ranked_teams,
        }

    # Backward-compatible alias used by the current live page.
    teams = views["overall"]["teams"]

    playoff_forecast_strengths = (
        build_playoff_forecast_strengths(views)
    )

    active_key = "first_half" if active_half == 1 else "second_half"
    active_lookup = first_half_lookup if active_half == 1 else second_half_lookup
    forecast_issue = None
    try:
        half_remaining_games = active_half_schedule(remaining_games, completed_games, active_half, calendar)
        forecast_issue = validate_half_schedule(active_lookup, half_remaining_games, active_half, calendar, today, playoff_races)
        if (active_half == 2 and not half_remaining_games and not forecast_issue
                and any(race.get("race_status") != "SECOND_HALF_CLINCHED" for race in playoff_races.values())):
            # Do not label a season complete or convert a one-trial tiebreak
            # prediction into a confirmed playoff berth without official
            # second-half qualification markers.
            forecast_issue = "Final second-half playoff berths are not officially confirmed."
    except ValueError as exc:
        half_remaining_games = []
        forecast_issue = str(exc)
    if forecast_issue:
        print(f"Playoff forecast withheld: {forecast_issue}")
        playoff_forecast = {"enabled": True, "status": "unavailable",
                            "model_version": PLAYOFF_FORECAST_MODEL_VERSION, "active_half": active_half,
                            "team_probabilities": {}, "note": forecast_issue}
    else:
        playoff_forecast = simulate_playoff_forecast(
            playoff_races, active_lookup, half_remaining_games,
            playoff_forecast_strengths, completed_games, view_game_sets[active_key],
            views["overall"]["game_fingerprint"], views[active_key]["game_fingerprint"],
            previous_snapshot,
        )

    attach_playoff_forecast_to_data(
        playoff_races,
        views,
        first_half_winners,
        playoff_forecast,
    )


    # ---------------------------------------------------------------------------
    # Validation
    # ---------------------------------------------------------------------------


    playoff_validation_warnings = []
    expected_team_count = 10
    regular_team_count = len(regular_season_lookup)
    first_half_team_count = len(first_half_lookup)
    second_half_team_count = len(second_half_lookup)
    current_half_team_count = len(current_half_lookup)

    detected_divisions = set(playoff_races)
    first_half_winner_divisions = set(first_half_winners)
    division_count = len(detected_divisions)
    first_half_winner_count = len(first_half_winners)

    unknown_division_teams = sorted(
        team["team"]
        for team in teams
        if team.get("division") == "Unknown"
    )

    if regular_team_count != expected_team_count:
        playoff_validation_warnings.append(
            "Expected 10 Texas League teams in regularSeason, "
            f"found {regular_team_count}."
        )

    if unknown_division_teams:
        playoff_validation_warnings.append(
            "Could not resolve a division for: "
            + ", ".join(unknown_division_teams)
            + "."
        )

    if detected_divisions != EXPECTED_DIVISIONS:
        playoff_validation_warnings.append(
            "Expected playoff races for North and South, but detected "
            f"{sorted(detected_divisions)}."
        )

    if active_half is None:
        playoff_validation_warnings.append(
            "The active half could not be determined."
        )

    if (
        active_half == 2
        and first_half_winner_divisions != EXPECTED_DIVISIONS
    ):
        playoff_validation_warnings.append(
            "Second half was detected, but the script did not identify "
            "the first-half champions for both North and South."
        )

    if active_half == 1 and first_half_team_count == 0:
        playoff_validation_warnings.append(
            "First half was detected, but firstHalf standings are empty."
        )

    if active_half == 2 and second_half_team_count == 0:
        playoff_validation_warnings.append(
            "Second half was detected, but secondHalf standings are empty."
        )

    for division_key in EXPECTED_DIVISIONS:
        race = playoff_races.get(division_key)

        if not race:
            continue

        expected_division_team_count = 5
        actual_division_team_count = sum(
            1
            for team in teams
            if team.get("division") == division_key
        )

        if actual_division_team_count != expected_division_team_count:
            playoff_validation_warnings.append(
                f"Expected 5 teams in the {division_key} Division, "
                f"found {actual_division_team_count}."
            )

        if active_half == 2:
            eligible_team_count = len(race.get("eligible_teams", []))

            if eligible_team_count != 4:
                playoff_validation_warnings.append(
                    f"Expected 4 eligible teams in the {division_key} "
                    f"second-half race after excluding the first-half "
                    f"champion, found {eligible_team_count}."
                )

    forecast_validation_warnings = []

    if active_half in (1, 2) and PLAYOFF_FORECAST_ENABLED:
        if playoff_forecast.get("status") not in (
            "active",
            "first_half_complete",
            "season_complete",
        ):
            forecast_validation_warnings.append(
                playoff_forecast.get("note", "Playoff forecast did not reach an active or completed state.")
            )

        if playoff_forecast.get("status") == "active":
            remaining_counts = {
                int(team_id): values.get("remaining_games", 0)
                for team_id, values in playoff_forecast.get(
                    "team_probabilities",
                    {},
                ).items()
            }

            teams_with_no_remaining_schedule = [
                regular_season_lookup[team_id]["team"]
                for team_id in sorted(texas_league_team_ids)
                if (
                    active_lookup.get(team_id, {}).get("games", 0) < 60
                    and remaining_counts.get(team_id, 0) == 0
                )
            ]

            if teams_with_no_remaining_schedule:
                forecast_validation_warnings.append(
                    "No remaining regular-season games were found for: "
                    + ", ".join(teams_with_no_remaining_schedule)
                    + "."
                )

        if playoff_forecast.get("status") in (
            "active",
            "first_half_complete",
            "season_complete",
        ):
            forecast_probabilities = playoff_forecast.get(
                "team_probabilities",
                {},
            )

            for division_key, race in playoff_races.items():
                eligible_ids = [
                    row.get("team_id")
                    for row in race.get("eligible_teams", [])
                    if row.get("team_id") is not None
                ]

                if not eligible_ids:
                    continue

                probability_sum = sum(
                    forecast_probabilities.get(
                        str(team_id),
                        {},
                    ).get("open_berth_probability", 0.0)
                    for team_id in eligible_ids
                )

                if abs(probability_sum - 1.0) > 0.002:
                    forecast_validation_warnings.append(
                        f"{division_key} playoff forecast probabilities "
                        f"sum to {probability_sum:.4f}, expected 1.0000."
                    )

    playoff_state_valid = (
        regular_team_count == expected_team_count
        and active_half in (1, 2)
        and detected_divisions == EXPECTED_DIVISIONS
        and not unknown_division_teams
        and (
            active_half == 1
            or first_half_winner_divisions == EXPECTED_DIVISIONS
        )
        and not playoff_validation_warnings
    )

    validation_warnings = (
        playoff_validation_warnings
        + view_validation_warnings
        + forecast_validation_warnings
    )


    # ---------------------------------------------------------------------------
    # Output
    # ---------------------------------------------------------------------------


    output = {
        "last_updated": run_now_utc.isoformat(),
        "season": season,
        "model_version": POWER_MODEL_VERSION,
        "previous_games": previous_games,

        # Existing field retained for the current page.
        "data_source": "regularSeason",

        "standings_sources": {
            # Legacy meaning retained: the default/top-level table is Overall.
            "power_index": "regularSeason",
            "overall": "regularSeason",
            "first_half": "firstHalf",
            "second_half": "secondHalf",
            "recent": "schedule_last_30_weighted",
            "active_half": "currentHalf",
            "remaining_schedule": "schedule_future_regular_season",
        },

        "season_state": {
            "split_season": True,
            "active_half": active_half,
            "active_half_label": (
                "First Half"
                if active_half == 1
                else "Second Half"
                if active_half == 2
                else "Unknown"
            ),
            "active_half_detection_method": (
                active_half_detection_method
            ),
            "first_half_complete": active_half == 2,
            "second_half_started": active_half == 2,
            "league_timezone": LEAGUE_TIMEZONE_NAME,
            "local_date": today.isoformat(),
            "no_completed_games": not bool(completed_games),
            "calendar": calendar,
        },

        "playoff_format": {
            "berths_per_division": 2,
            "first_berth": "first_half_champion",
            "second_berth": (
                "highest second-half winning percentage excluding "
                "the first-half champion"
            ),
            "standings_measure": "winning_percentage",
            "tiebreakers": [
                "head_to_head_record_in_respective_half",
                "overall_winning_percentage_last_20_games",
                "overall_winning_percentage_last_21_plus_until_broken",
            ],
        },

        "first_half_winners": first_half_winners,
        "playoff_races": playoff_races,
        "playoff_forecast": playoff_forecast,

        "validation": {
            "playoff_state_valid": playoff_state_valid,
            "expected_team_count": expected_team_count,
            "regular_season_team_count": regular_team_count,
            "first_half_team_count": first_half_team_count,
            "second_half_team_count": second_half_team_count,
            "current_half_team_count": current_half_team_count,
            "division_count": division_count,
            "detected_divisions": sorted(detected_divisions),
            "expected_divisions": sorted(EXPECTED_DIVISIONS),
            "first_half_winner_count": first_half_winner_count,
            "first_half_winner_divisions": sorted(
                first_half_winner_divisions
            ),
            "unknown_division_teams": unknown_division_teams,
            "playoff_warnings": playoff_validation_warnings,
            "view_game_selection_warnings": view_validation_warnings,
            "playoff_forecast_warnings": forecast_validation_warnings,
            "warnings": validation_warnings,
        },

        "view_definitions": {
            "overall": (
                "All completed regular-season games for each team."
            ),
            "first_half": (
                "Official first-half standings and each team's first "
                "official first-half game count for schedule-based OWP."
            ),
            "second_half": (
                "Official second-half standings and each team's most recent "
                "official second-half game count for schedule-based OWP."
            ),
            "recent": (
                "Each team's most recent up to 30 completed regular-season "
                "games. The newest 18 games count at full weight. Games 19-30 "
                "fade linearly from 12/13 weight down to 1/13, and game 31 and "
                "older contribute zero to Recent Power."
            ),
        },

        "trend_basis": (
            "Within each view, rank arrows compare against that same view's "
            "weekly baseline snapshot from Monday or the first available "
            "snapshot of the current week."
        ),

        "power_delta_basis": (
            "Within each view, Power delta compares against the same weekly "
            "baseline snapshot used for that view's rank arrows."
        ),

        "comparison_snapshot": (
            str(comparison_snapshot_path)
            if comparison_snapshot_path else None
        ),

        "power_formula": {
            "formula": (
                "Overall / First Half / Second Half: 50% Run Differential Per Game + 25% Win Pct + 25% OWP. "
                "Recent: 60% Run Differential Per Game + 30% Win Pct + 10% OWP."
            ),
            "weights_by_view": {key: power_weights_for_view(key) for key in VIEW_CONFIG},
            "diff": (
                "Run Differential Per Game = normalized run differential "
                "per game within the selected view. Recent uses the 18-full + "
                "12-game linear-fade weights."
            ),
            "actual_winning_percentage": (
                "Actual Winning Percentage = normalized winning percentage "
                "within the selected view. Recent uses the same linear-fade "
                "game weights for the Power input."
            ),
            "opponent_strength": (
                "Average Opponent Winning Percentage = opponents' winning "
                "percentages within the same selected view after excluding games "
                "against the team being evaluated, bounded-normalized against "
                ".450 to .550"
            ),
        },

        "power_smoothing": {
            "enabled": True,
            "data_change_driven": True,
            "full_precision_state": True,
            "default": {
                "enabled": True,
                "previous_weight": POWER_SMOOTHING_PREVIOUS_WEIGHT,
                "raw_weight": POWER_SMOOTHING_RAW_WEIGHT,
            },
            "recent": get_view_smoothing_config("recent"),
            "formula": (
                "Overall, First Half, and Second Half smooth changed inputs as "
                "previous_smoothed_power_score * 0.75 + raw_power_score * 0.25. "
                "Recent uses no additional smoothing because its 18-game "
                "full-weight core plus 12-game linear fade already provides "
                "temporal smoothing."
            ),
            "state_note": (
                "The internal smoothed_power_state is stored without display "
                "rounding for smoothed views. Recent stores its current raw score "
                "in the same field for schema compatibility. When the model version "
                "changes, smoothed views reset to the new raw score instead of "
                "blending incompatible model states."
            ),
        },

        "power_compression": {
            "enabled": True,
            "center": POWER_COMPRESSION_CENTER,
            "factor": POWER_COMPRESSION_FACTOR,
            "formula": (
                "power_score = 50 + "
                "((smoothed_power_score - 50) * 0.75)"
            ),
            "note": (
                "Compression is applied once after smoothing and is not fed "
                "back into the next smoothing step."
            ),
        },

        "power_delta": {
            "enabled": True,
            "neutral_threshold": 0,
            "formula": (
                "power_delta = power_score - comparison_power_score"
            ),
        },

        "owp": {
            "enabled": True,
            "season_start_date": season_start_date,
            "lower_bound": OWP_LOWER_BOUND,
            "upper_bound": OWP_UPPER_BOUND,
            "exclude_head_to_head": OWP_EXCLUDE_HEAD_TO_HEAD,
            "empty_adjusted_record_fallback": ".500",
            "formula": (
                "For each selected team game, use that opponent's winning "
                "percentage from the same view after excluding all games against "
                "the team being evaluated, then average those opponent values. "
                "Opponents remain weighted by games played. In Recent, opponent "
                "records and each faced-opponent contribution use the same "
                "18-full + 12-game linear-fade weights. If an opponent has no "
                "independent games after the exclusion, use neutral .500. OWP "
                "score is bounded-normalized so .450 = 0, .500 = 50, and "
                ".550 = 100."
            ),
            # Legacy field retained for the current page/debug output.
            "completed_games_used": len(completed_games),
            "completed_regular_season_games_fetched": len(completed_games),
        },

        "recent_window": {
            "version": RECENT_WEIGHTING_VERSION,
            "max_games_per_team": RECENT_MAX_GAMES,
            "full_weight_games": RECENT_FULL_WEIGHT_GAMES,
            "fade_games": (
                RECENT_MAX_GAMES - RECENT_FULL_WEIGHT_GAMES
            ),
            "weighting": "linear_fade",
            "weight_formula": (
                "rank newest-to-oldest as r=1,2,...; weight=1 for r<=18; "
                "weight=(31-r)/13 for 19<=r<=30; weight=0 for r>=31"
            ),
            "effective_full_game_weight_at_max_window": round(
                sum(
                    recent_game_weight(rank)
                    for rank in range(1, RECENT_MAX_GAMES + 1)
                ),
                6,
            ),
            "oldest_included_game_weight": round(
                recent_game_weight(RECENT_MAX_GAMES),
                6,
            ),
            "minimum_games_required": 0,
            "rolling": True,
            "display_fields": (
                "Recent rows expose weighted_win_pct, weighted_rs, weighted_ra, "
                "weighted_run_differential, and weighted OWP so the table can "
                "display the same recency-weighted inputs used by Recent Power."
            ),
        },

        # New multi-view structure for the future tabbed interface.
        "views": views,

        # Backward-compatible alias: the current site can continue reading teams.
        "teams": teams,
    }

    OUTPUT_PATH.parent.mkdir(exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    output["rating_model_source_sha256"] = preserve_rating_model_source(OUTPUT_PATH)

    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    history_path = HISTORY_DIR / f"{today.isoformat()}.json"

    with history_path.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"\nWrote {OUTPUT_PATH}")
    print(f"Wrote {history_path}")
    print(f"Season: {season}")
    print(f"Model version: {POWER_MODEL_VERSION}")
    print(f"Active half: {active_half}")
    print(f"Active-half detection: {active_half_detection_method}")
    print(f"Detected divisions: {sorted(detected_divisions)}")
    print(f"First-half winners found: {first_half_winner_count}")
    print(
        "First-half winner divisions: "
        f"{sorted(first_half_winner_divisions)}"
    )
    print(f"Playoff state valid: {playoff_state_valid}")
    print(
        "Playoff forecast status: "
        f"{playoff_forecast.get('status')}"
    )
    print(
        "Remaining regular-season games: "
        f"{len(remaining_games)}"
    )
    print(
        "Playoff forecast simulations: "
        f"{playoff_forecast.get('simulations', 0)}"
    )

    for view_key in VIEW_CONFIG:
        view = views[view_key]
        print(
            f"View {view_key}: "
            f"{len(view['teams'])} teams, "
            f"{view['unique_games_selected']} unique selected games, "
            f"data_changed={view['data_changed_since_previous_run']}"
        )

    if validation_warnings:
        print("Validation warnings:")

        for warning in validation_warnings:
            print(f"- {warning}")

    print(f"Teams written to legacy alias: {len(teams)}")
    print(f"Previous games written: {len(previous_games)}")
    print(
        "Completed regular-season games fetched: "
        f"{len(completed_games)}"
    )
    print(f"Last updated: {output['last_updated']}")


if __name__ == "__main__":
    main()
