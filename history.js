/* Read-only historical review. All ratings come from the verified replay,
   not a second implementation of the model. No external chart dependencies. */
(function () {
  "use strict";
  const COLORS = ["#fbbf24", "#38bdf8", "#f87171", "#22c55e", "#c084fc",
    "#e2e8f0", "#f472b6", "#a3e635", "#2dd4bf", "#f97316"];
  // Full historical names, not IDs: a rebrand must not inherit an old mobile label.
  const SHORT_LABELS = {
    "Midland RockHounds":"RockHounds", "Tulsa Drillers":"Drillers",
    "Springfield Cardinals":"Cardinals", "Ozarks Springbirds":"Springbirds",
    "Corpus Christi Hooks":"Hooks", "San Antonio Missions":"Missions",
    "Frisco RoughRiders":"RoughRiders", "Arkansas Travelers":"Travelers",
    "Northwest Arkansas Naturals":"Naturals", "Wichita Wind Surge":"Wind Surge",
    "Wichita Turbo Tubs":"Turbo Tubs", "Amarillo Sod Poodles":"Sod Poodles"
  };
  const shortLabel = team => Object.hasOwn(SHORT_LABELS, team.team) ? SHORT_LABELS[team.team] : team.team;
  const number = (v, digits = 1) => Number.isFinite(v) ? v.toFixed(digits) : "—";
  const pct = v => Number.isFinite(v) ? (v * 100).toFixed(1) + "%" : "—";
  const signed = v => Number.isFinite(v) ? (v > 0 ? "+" : "") + number(v, 2) : "—";
  const dateMs = d => Date.parse(d + "T00:00:00Z");
  const dateText = (d, withYear = false) => new Date(dateMs(d)).toLocaleDateString("en-US", {
    month: "short", day: "numeric", ...(withYear ? {year: "numeric"} : {}), timeZone: "UTC"
  });
  function invariant(condition, message) {
    if (!condition) throw new Error(message);
  }
  function prepare(history, manifest) {
    invariant(history.schema_version === 1 && manifest.schema_version === 1 && manifest.status === "verified"
      && history.season === manifest.season, "Unverified or incompatible historical replay");
    invariant(Array.isArray(history.teams) && Array.isArray(history.days)
      && history.teams.length === 10 && history.days.length === manifest.game_days
      && history.days.length > 1, "Unexpected replay coverage");
    const teamIds = new Set(history.teams.map(t => t.team_id));
    invariant(teamIds.size === 10 && history.teams.every(t =>
      Number.isInteger(t.team_id) && typeof t.team === "string" && ["North", "South"].includes(t.division)),
    "Invalid replay teams");
    const field = Object.fromEntries(history.row_fields.map((key, i) => [key, i]));
    const dayField = Object.fromEntries(history.day_fields.map((key, i) => [key, i]));
    const required = ["team_id", "rank", "power_score", "games", "wins", "losses", "power_win_pct_num",
      "power_diff_per_game", "owp_num", "diff_score", "actual_win_score", "opponent_strength_score",
      "effective_games", "weighted_rs", "weighted_ra"];
    invariant(required.every(key => Number.isInteger(field[key])) &&
      ["date", "completed_games", "recent", "overall", "second_half"].every(key => Number.isInteger(dayField[key])),
      "Replay fields missing");
    const signature = manifest.model_signatures?.recent;
    const threshold = signature?.recent_weighting?.full_weight_games;
    const window = signature?.recent_weighting?.max_games;
    const weights = signature?.weights;
    invariant(Number.isInteger(threshold) && threshold > 0 && Number.isInteger(window) && window >= threshold &&
      weights && ["diff", "win_pct", "owp"].every(k => Number.isFinite(weights[k])) &&
      Math.abs(weights.diff + weights.win_pct + weights.owp - 1) < 1e-6 &&
      signature.model_version === history.model_version, "Recent model signature unavailable");
    const teams = history.teams.map((t, i) => ({...t, color: COLORS[i]}));
    const dates = [], times = [], rows = {};
    for (const team of teams) rows[team.team_id] = {recent: [], overall: []};
    let halfIndex = null;
    let completed = 0;
    history.days.forEach((day, i) => {
      const date = day[dayField.date], time = dateMs(date);
      const count = day[dayField.completed_games];
      invariant(typeof date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(time) &&
        date.startsWith(String(history.season)) && (i === 0 || time > times[i - 1]) &&
        Number.isInteger(count) && count > completed, "Invalid historical dates or completion counts");
      dates.push(date); times.push(time); completed = count;
      if (halfIndex === null && Array.isArray(day[dayField.second_half])) halfIndex = i;
      for (const view of ["recent", "overall"]) {
        const source = day[dayField[view]];
        invariant(Array.isArray(source) && source.length === teams.length, "Missing historical view");
        const mapped = new Map();
        for (const row of source) {
          const id = row[field.team_id];
          invariant(teamIds.has(id) && !mapped.has(id) && Number.isInteger(row[field.games]) &&
            row[field.games] >= 0 && Number.isInteger(row[field.rank]) &&
            row[field.rank] >= 1 && row[field.rank] <= teams.length && Number.isFinite(row[field.power_score])
            && row[field.power_score] >= 0 && row[field.power_score] <= 100, "Invalid rating row");
          const obj = Object.fromEntries(required.map(k => [k, row[field[k]]]));
          if (obj.games > 0 && view === "recent") {
            invariant(obj.games <= window && ["power_win_pct_num", "power_diff_per_game", "owp_num",
              "diff_score", "actual_win_score", "opponent_strength_score", "effective_games",
              "weighted_rs", "weighted_ra"].every(k => Number.isFinite(obj[k])) &&
              obj.effective_games > 0, "Recent input data missing");
          }
          // Teams with no games do not have an observed performance rating.
          mapped.set(id, obj.games > 0 ? obj : null);
        }
        for (const t of teams) rows[t.team_id][view].push(mapped.get(t.team_id));
      }
    });
    invariant(dates[0] === manifest.first_date && dates.at(-1) === manifest.last_date &&
      completed === manifest.game_count, "Replay manifest coverage mismatch");
    const peaks = Object.fromEntries(teams.map(t => [t.team_id, peakOf(rows[t.team_id].recent, threshold)]));
    return {season: history.season, teams, dates, times, rows, peaks, threshold, window, weights, halfIndex,
      gameCount: completed, finalIndex: dates.length - 1};
  }
  function peakOf(rows, threshold) {
    let peak = null;
    rows.forEach((row, index) => {
      if (row && row.games >= threshold && (peak === null || row.power_score > peak.row.power_score)) {
        peak = {index, row};
      }
    });
    return peak;
  }
  function nearestIndex(times, target) {
    let lo = 0, hi = times.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (times[mid] < target) lo = mid + 1;
      else hi = mid;
    }
    return lo > 0 && target - times[lo - 1] <= times[lo] - target ? lo - 1 : lo;
  }
  function scopeTeams(data, scope) {
    return data.teams.filter(t => scope === "all" || t.division === scope);
  }

  // Expose only pure helpers in Node for tests; browser logic below uses DOM.
  if (typeof module !== "undefined" && module.exports) {
    module.exports = {prepare, peakOf, nearestIndex, scopeTeams, dateText, shortLabel};
    return;
  }
  const $ = id => document.getElementById(id);
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const set = (id, text) => { $(id).textContent = text; };
  const swatch = color => {
    const node = el("i", undefined, "swatch");
    node.style.setProperty("--series", color);
    node.setAttribute("aria-hidden", "true");
    return node;
  };
  const state = {scope: "all", visible: new Set(), leagueIndex: 0, teamIndex: 0, teamId: null};
  let data;
  const geometries = new Map();

  function drawChart(canvas, series, selectedIndex) {
    const bounds = canvas.getBoundingClientRect();
    const w = bounds.width, h = bounds.height;
    if (w <= 0 || h <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const c = canvas.getContext("2d");
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    const pad = {left: 43, right: 15, top: 28, bottom: 31};
    const width = w - pad.left - pad.right, height = h - pad.top - pad.bottom;
    if (width <= 0 || height <= 0) return;
    const first = data.times[0], last = data.times.at(-1);
    const x = index => pad.left + (data.times[index] - first) / (last - first) * width;
    const y = rating => pad.top + (100 - rating) / 100 * height;
    geometries.set(canvas, {left: pad.left, width, first, last});
    c.font = "12px Arial, Helvetica, sans-serif";
    c.lineWidth = 1;
    c.textAlign = "right";
    c.textBaseline = "middle";
    for (const tick of [0, 25, 50, 75, 100]) {
      c.strokeStyle = tick === 50 ? "#52657c" : "#202d43";
      c.setLineDash(tick === 50 ? [5, 4] : []);
      c.beginPath(); c.moveTo(pad.left, y(tick)); c.lineTo(w - pad.right, y(tick)); c.stroke();
      c.fillStyle = "#94a3b8";
      c.fillText(String(tick), pad.left - 8, y(tick));
    }
    c.setLineDash([]);
    // Calendar spacing is real, even where no league games were completed.
    const monthTicks = [0];
    for (let i = 1; i < data.dates.length; i++) {
      if (data.dates[i].slice(0, 7) !== data.dates[i-1].slice(0, 7)) monthTicks.push(i);
    }
    c.textAlign = "center"; c.textBaseline = "top";
    for (let i = 0; i < monthTicks.length; i++) {
      const index = monthTicks[i];
      if (w < 520 && i % 2 === 1 && i !== monthTicks.length - 1) continue;
      const px = x(index);
      c.strokeStyle = "#172435";
      c.beginPath(); c.moveTo(px, pad.top); c.lineTo(px, h - pad.bottom); c.stroke();
      c.fillStyle = "#94a3b8";
      c.fillText(new Date(data.times[index]).toLocaleDateString("en-US", {month:"short", timeZone:"UTC"}), px, h - pad.bottom + 8);
    }
    if (data.halfIndex !== null) {
      const hx = x(data.halfIndex);
      c.strokeStyle = "#64748b"; c.setLineDash([3, 5]); c.beginPath();
      c.moveTo(hx, pad.top); c.lineTo(hx, h - pad.bottom); c.stroke(); c.setLineDash([]);
      c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = "#cbd5e1";
      c.fillText("Second half", Math.min(w - 48, Math.max(48, hx)), 13);
    }
    for (const s of series) {
      c.lineWidth = series.length > 5 ? 1.6 : 2.4;
      c.lineJoin = "round"; c.lineCap = "round"; c.strokeStyle = s.color;
      for (let i = 1; i < s.rows.length; i++) {
        const p = s.rows[i - 1], r = s.rows[i];
        if (!p || !r) continue;
        const provisional = p.games < data.threshold || r.games < data.threshold;
        c.setLineDash(provisional ? [3, 4] : []);
        c.globalAlpha = provisional ? .55 : .95;
        c.beginPath(); c.moveTo(x(i - 1), y(p.power_score)); c.lineTo(x(i), y(r.power_score)); c.stroke();
      }
    }
    c.globalAlpha = 1; c.setLineDash([]);
    c.strokeStyle = "#e2e8f0"; c.lineWidth = 1;
    c.beginPath(); c.moveTo(x(selectedIndex), pad.top); c.lineTo(x(selectedIndex), h - pad.bottom); c.stroke();
    for (const s of series) {
      const selected = s.rows[selectedIndex];
      if (!selected) continue;
      c.fillStyle = s.color; c.strokeStyle = "#070c1b"; c.lineWidth = 1.5;
      c.beginPath(); c.arc(x(selectedIndex), y(selected.power_score), 4, 0, Math.PI * 2); c.fill(); c.stroke();
    }
  }
  function selectedScope() { return scopeTeams(data, state.scope); }
  function visibleScope() { return selectedScope().filter(t => state.visible.has(t.team_id)); }
  function drawLeague() {
    drawChart($("league-chart"), visibleScope().map(t => ({color:t.color, rows:data.rows[t.team_id].recent})), state.leagueIndex);
  }
  function drawTeam() {
    const r = data.rows[state.teamId];
    drawChart($("team-chart"), [{color:"#fbbf24", rows:r.overall}, {color:"#38bdf8", rows:r.recent}], state.teamIndex);
  }
  function selectedDate(slider, label, index) {
    $(slider).value = String(index);
    const text = dateText(data.dates[index], true);
    set(label, text);
    $(slider).setAttribute("aria-valuetext", text);
  }
  function renderLegend() {
    const target = $("league-legend");
    target.replaceChildren();
    for (const team of selectedScope()) {
      const button = el("button");
      button.type = "button";
      button.append(swatch(team.color), el("span", team.team, "legend-full"),
        el("span", shortLabel(team), "legend-short"));
      button.setAttribute("aria-label", team.team);
      button.setAttribute("aria-pressed", String(state.visible.has(team.team_id)));
      button.addEventListener("click", () => {
        if (state.visible.has(team.team_id)) {
          if (visibleScope().length <= 1) return;
          state.visible.delete(team.team_id);
        } else state.visible.add(team.team_id);
        button.setAttribute("aria-pressed", String(state.visible.has(team.team_id)));
        renderLeague();
      });
      target.append(button);
    }
  }
  function renderLeague() {
    selectedDate("league-date", "league-date-label", state.leagueIndex);
    const scopeName = state.scope === "all" ? "League" : state.scope + " Division";
    set("league-table-caption", scopeName + " · " + dateText(data.dates[state.leagueIndex], true) + " and season peaks");
    const body = $("league-rows"); body.replaceChildren();
    const sorted = visibleScope().sort((a,b) => {
      const rank = team => data.rows[team.team_id].recent[state.leagueIndex]?.rank ?? 99;
      return rank(a) - rank(b) || a.team.localeCompare(b.team);
    });
    for (const t of sorted) {
      const row = el("tr"); row.setAttribute("role", "row");
      const teamCell = el("td"); teamCell.setAttribute("role", "cell");
      const button = el("button", t.team, "team-link"); button.type = "button";
      button.setAttribute("aria-label", "Explore " + t.team + " peak");
      button.addEventListener("click", () => {
        $("team-select").value = String(t.team_id);
        selectTeam(t.team_id);
        $("team-analysis").scrollIntoView({block: "start"});
        $("team-select").focus({preventScroll:true});
      });
      teamCell.append(swatch(t.color), button); row.append(teamCell);
      const r = data.rows[t.team_id].recent, day = r[state.leagueIndex], peak = data.peaks[t.team_id];
      for (const [label,value,className] of [
        ["Rank",day ? "#" + day.rank : "—"],
        ["Recent",day ? number(day.power_score) : "—"],
        ["Peak",peak ? number(peak.row.power_score) : "—","peak-score"],
        ["Peak date",peak ? dateText(data.dates[peak.index]) : "—"],
        ["Final",number(r.at(-1)?.power_score)]]) {
        const cell = el("td",value,className); cell.setAttribute("role","cell");
        const mobileLabel = el("span",label,"mobile-cell-label"); mobileLabel.setAttribute("aria-hidden","true");
        cell.prepend(mobileLabel); row.append(cell);
      }
      body.append(row);
    }
    drawLeague();
  }
  function card(label, value, detail) {
    const box = el("div"); box.append(el("span",label), el("strong",value), el("small",detail)); return box;
  }
  function renderTeamSummary() {
    const r = data.rows[state.teamId], peak = data.peaks[state.teamId], recent = r.recent.at(-1), overall = r.overall.at(-1);
    set("team-peak", peak ? number(peak.row.power_score) : "—");
    set("team-peak-date", peak ? dateText(data.dates[peak.index]) + " · league #" + peak.row.rank : "No qualified peak");
    set("team-final-recent", number(recent?.power_score));
    set("team-final-recent-rank", recent ? "League #" + recent.rank : "Unavailable");
    set("team-final-overall", number(overall?.power_score));
    set("team-final-overall-rank", overall ? "League #" + overall.rank : "Unavailable");
    $("jump-peak").disabled = !peak;
  }
  function renderTeam() {
    const team = data.teams.find(t => t.team_id === state.teamId);
    const series = data.rows[state.teamId], r = series.recent[state.teamIndex], overall = series.overall[state.teamIndex];
    selectedDate("team-date", "team-date-label", state.teamIndex);
    set("team-detail-heading", team.team + " · " + dateText(data.dates[state.teamIndex]));
    set("selected-overall", overall ? "Overall " + number(overall.power_score) + " · league #" + overall.rank : "Overall unavailable");
    const note = $("team-sample-note");
    note.hidden = Boolean(r && r.games >= data.threshold);
    note.textContent = r ? "Early sample: only " + r.games + " games; excluded from the season peak." :
      "No completed games for this team as of this date.";
    const snapshot = $("team-snapshot"), components = $("team-components");
    snapshot.replaceChildren(); components.replaceChildren();
    if (r) {
      const grid = el("div", undefined, "snapshot-grid");
      grid.append(card("Recent Power", number(r.power_score), "League #" + r.rank + " · " + r.wins + "–" + r.losses + " literal record"),
        card("Run differential/game", signed(r.power_diff_per_game),
          number(r.weighted_rs/r.effective_games, 2) + " scored / " + number(r.weighted_ra/r.effective_games, 2) + " allowed"),
        card("Winning percentage", pct(r.power_win_pct_num), "Recency-weighted"),
        card("Opponent strength", pct(r.owp_num), "Recency-weighted OWP"));
      snapshot.append(grid);
      for (const [label, weight, score] of [
        ["Run margin",data.weights.diff,r.diff_score], ["Winning percentage",data.weights.win_pct,r.actual_win_score],
        ["Opponent strength",data.weights.owp,r.opponent_strength_score]]) {
        const row = el("div", undefined, "component"), lab = el("div", label, "component-label");
        lab.append(el("small", Math.round(weight * 100) + "% model weight"));
        const track = el("div", undefined, "component-bar"), fill = el("i");
        fill.style.width = Math.max(0, Math.min(100, score)) + "%"; track.append(fill);
        track.setAttribute("aria-hidden","true");
        row.append(lab,track,el("div",number(score),"component-value")); components.append(row);
      }
    } else snapshot.append(el("p", "Rating inputs are unavailable until the team plays its first game."));
    drawTeam();
  }
  function selectTeam(id) {
    state.teamId = id;
    state.teamIndex = data.peaks[id]?.index ?? data.finalIndex;
    renderTeamSummary(); renderTeam();
  }
  function bindChart(canvas, update) {
    canvas.addEventListener("click", event => {
      const g = geometries.get(canvas);
      if (!g) return;
      const relativeX = event.clientX - canvas.getBoundingClientRect().left;
      const fraction = Math.max(0, Math.min(1, (relativeX - g.left) / g.width));
      update(nearestIndex(data.times, g.first + fraction * (g.last - g.first)));
    });
  }
  function initialize(manifest) {
    set("review-title", data.season + " Season Review");
    document.title = data.season + " Season Review | Texas League Power Index";
    set("review-nav", data.season + " Review");
    $("archive-link").href = "./?season=" + data.season;
    set("coverage-games", data.gameCount.toLocaleString("en-US"));
    set("coverage-days", String(data.dates.length));
    set("coverage-range", dateText(data.dates[0]) + " – " + dateText(data.dates.at(-1)));
    set("model-context", "Verified retrospective replay · " + data.season + " archived model. Recent uses " +
      [data.weights.diff,data.weights.win_pct,data.weights.owp].map(w => Math.round(w*100)+"%").join(" / ") +
      " run margin, winning percentage and opponent strength. " + data.threshold + " full-weight games; up to " + data.window + " games.");
    document.querySelector(".table-note").textContent = "Peak = highest displayed Recent Power after the team has played at least " +
      data.threshold + " games (earliest occurrence if tied). Click a team to explore its peak. Ranks always refer to all 10 clubs, not a filtered division.";
    document.querySelector("#league-date ~ .chart-hint").textContent = "Select a date with the slider or tap the chart. Dashed early segments have fewer than " +
      data.threshold + " games; the vertical divider marks the start of the second half.";
    set("replay-method", manifest.method);
    set("replay-limitations", manifest.limitations);
    $("replay-manifest").href = "data/replay/" + data.season + "/manifest.json";
    $("replay-games").href = "data/replay/" + data.season + "/games.json";
    if (typeof manifest.source_url === "string" && manifest.source_url.startsWith("https://statsapi.mlb.com/")) $("source-link").href = manifest.source_url;
    else $("source-link").hidden = true;
    for (const slider of ["league-date","team-date"]) $(slider).max = String(data.finalIndex);
    state.leagueIndex = data.finalIndex;
    for (const team of [...data.teams].sort((a,b)=>a.team.localeCompare(b.team))) {
      const option = el("option", team.team); option.value = String(team.team_id); $("team-select").append(option);
    }
    // Frisco is a familiar entry point; any team may be selected.
    const defaultTeam = data.teams.find(t=>t.team_id===540) || data.teams[0];
    $("team-select").value = String(defaultTeam.team_id);
    state.visible = new Set(data.teams.map(t => t.team_id));
    $("history-content").hidden = false;
    $("history-status").hidden = true;
    renderLegend(); renderLeague(); selectTeam(defaultTeam.team_id);
    $("scope-controls").addEventListener("click", e => {
      const button = e.target.closest("button[data-scope]");
      if (!button) return;
      state.scope = button.dataset.scope;
      state.visible = new Set(selectedScope().map(t=>t.team_id));
      for (const control of $("scope-controls").querySelectorAll("button")) control.setAttribute("aria-pressed", String(control === button));
      renderLegend(); renderLeague();
    });
    const updateLeague = index => { state.leagueIndex = index; renderLeague(); };
    const updateTeam = index => { state.teamIndex = index; renderTeam(); };
    $("league-date").addEventListener("input", e => updateLeague(Number(e.target.value)));
    $("team-date").addEventListener("input", e => updateTeam(Number(e.target.value)));
    $("team-select").addEventListener("change", e => selectTeam(Number(e.target.value)));
    $("jump-peak").addEventListener("click", () => { const peak=data.peaks[state.teamId]; if (peak) updateTeam(peak.index); });
    $("jump-final").addEventListener("click", () => updateTeam(data.finalIndex));
    bindChart($("league-chart"), updateLeague); bindChart($("team-chart"), updateTeam);
    const observer = new ResizeObserver(entries => {
      for (const entry of entries) if (entry.target === $("league-chart")) drawLeague(); else drawTeam();
    });
    observer.observe($("league-chart")); observer.observe($("team-chart"));
  }
  async function load() {
    const response = await fetch("data/replay/index.json");
    invariant(response.ok, "Replay catalog unavailable");
    const catalog = await response.json();
    invariant(catalog.schema_version===1 && Array.isArray(catalog.seasons) &&
      catalog.seasons.every(y=>Number.isInteger(y)&&y>=2000&&y<=2099) && catalog.seasons.length>0, "Invalid replay catalog");
    const requested = new URLSearchParams(location.search).get("season");
    const season = requested === null ? Math.max(...catalog.seasons) : Number(requested);
    invariant((requested === null || /^20\d{2}$/.test(requested)) && catalog.seasons.includes(season), "No verified replay for this season");
    const base = "data/replay/" + season + "/";
    const [manifestResponse, historyResponse] = await Promise.all([fetch(base + "manifest.json"),fetch(base + "history.json")]);
    invariant(manifestResponse.ok && historyResponse.ok, "Historical replay files unavailable");
    const [manifest,text] = await Promise.all([manifestResponse.json(),historyResponse.text()]);
    invariant(manifest.season === season, "Historical season mismatch");
    if (window.crypto?.subtle) {
      const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
      const hex = Array.from(new Uint8Array(hash), b=>b.toString(16).padStart(2,"0")).join("");
      invariant(hex === manifest.files?.["history.json"]?.sha256, "Historical replay checksum mismatch");
    }
    data = prepare(JSON.parse(text),manifest);
    initialize(manifest);
  }
  load().catch(error => {
    console.error(error);
    $("history-status").hidden = false;
    set("history-status", "The requested historical replay could not be verified or loaded. Return to the current dashboard or try again later.");
    $("history-content").hidden = true;
  });
})();
