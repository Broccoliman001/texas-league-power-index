/* Read-only dashboard presentation state. Never publishes or alters live data.
   The archive catalog (not the calendar alone) authorizes a preseason preview. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TLPI_DASHBOARD = api;
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  // Confirmed 2027 setup, mirroring TEAM_NAMES_BY_SEASON, VERIFIED_CALENDARS
  // and RECENT_POWER_WEIGHTS in scripts/update_standings.py. Later previews
  // use the latest archived club list, explicitly labeled provisional unless
  // the next season has its own confirmed configuration.
  const PRESEASON_CONFIG = {
    2027: {
      openingDay: "2027-04-02",
      names: {440: "Ozarks Springbirds", 3898: "Wichita Turbo Tubs"},
      recentWeights: {diff: .60, win_pct: .30, owp: .10}
    }
  };

  const VIEW_LABELS = {
    overall: "Overall", first_half: "First Half",
    second_half: "Second Half", recent: "Recent"
  };

  function leagueDate(now) {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit"
    }).formatToParts(now);
    const fields = Object.fromEntries(parts.map(p => [p.type, p.value]));
    return [fields.year, fields.month, fields.day].join("-");
  }

  function neutralTeam(team, config) {
    return {
      team_id: team.team_id,
      team: config?.names?.[team.team_id] || team.team,
      division: team.division,
      // Intentionally whitelist identity only; never spread archived statistics.
      rank: null, power_score: 50, games: 0, wins: 0, losses: 0,
      record: "0-0", pct: "—", rs: 0, ra: 0, diff: 0, owp: "—", last10: "—"
    };
  }

  function buildPreseasonPreview(archived, now) {
    const sourceTeams = archived.views?.overall?.teams || archived.teams;
    if (!Array.isArray(sourceTeams) || sourceTeams.length !== 10 ||
        new Set(sourceTeams.map(t => t.team_id)).size !== 10 ||
        !sourceTeams.every(t => Number.isInteger(t.team_id) && t.team_id > 0 &&
          typeof t.team === "string" && t.team.trim() &&
          ["North", "South"].includes(t.division)) ||
        sourceTeams.filter(t => t.division === "North").length !== 5 ||
        archived.playoff_forecast?.status !== "season_complete") {
      throw new Error("A complete archived ten-club season is required for a preseason preview.");
    }
    const season = archived.season + 1;
    const config = PRESEASON_CONFIG[season];
    const teams = sourceTeams.map(t => neutralTeam(t, config))
      .sort((a, b) => a.team.localeCompare(b.team, "en-US"));
    if (new Set(teams.map(t => t.team)).size !== 10) {
      throw new Error("Duplicate team names in preseason preview.");
    }

    const views = Object.fromEntries(Object.entries(VIEW_LABELS).map(([key, label]) =>
      [key, {key, label, description: "No completed games published for this season.",
        teams: teams.map(t => ({...t}))}]));
    const openingDay = config?.openingDay || null;
    const awaiting = Boolean(openingDay && leagueDate(now) >= openingDay);

    return {
      season, preseason_preview: true, teams, views, previous_games: [],
      preview: {
        previous_season: archived.season,
        opening_day: openingDay,
        awaiting_official_data: awaiting,
        confirmed_setup: Boolean(config)
      },
      ...(config?.recentWeights ? {
        power_formula: {weights_by_view: {recent: {...config.recentWeights}}}
      } : {})
    };
  }

  function selectDashboardState(data, archiveEntries, requestedArchive = null, now = new Date()) {
    if (!Number.isInteger(data?.season) || data.season < 2000 || data.season > 2099) {
      throw new Error("Standings season is unavailable or invalid.");
    }
    const entries = Array.isArray(archiveEntries) ? archiveEntries : [];
    const entry = entries.find(item => item.season === data.season);
    if (requestedArchive !== null) {
      if (data.season !== requestedArchive) throw new Error("Archive season does not match requested season.");
      return {mode: "archive", data, archiveEntry: entry};
    }
    if (entry) {
      // A stale feed cannot masquerade as next year's preview if a later
      // completed archive is known. Never roll a data object into 2100.
      if (entries.some(item => item.season > data.season) || data.season >= 2099) {
        throw new Error("The current season feed is stale.");
      }
      return {mode: "preview", data: buildPreseasonPreview(data, now), archiveEntry: entry};
    }
    // Includes official Opening Day (0 games, real schedule and odds).
    // The verified updater, not a client-side date, switches the live season.
    if (entries.some(item => item.season >= data.season)) {
      throw new Error("The current season feed predates an available archive.");
    }
    return {mode: "live", data, archiveEntry: null};
  }

  return {selectDashboardState};
});
