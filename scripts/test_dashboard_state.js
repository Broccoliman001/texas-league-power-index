"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {selectDashboardState} = require("../dashboard-state.js");
const ROOT = path.resolve(__dirname, "..");
const read = file => JSON.parse(fs.readFileSync(path.join(ROOT, file), "utf8"));
const archive = read("data/archive/2026/standings.json");
const catalog = [{season: 2026, source_commit: "308d4c8e50fdda11a67c045b8a29c42045ce5124"}];
const winter = new Date("2026-12-24T18:00:00Z");

test("current dashboard previews 2027 without mutating or spreading 2026 data", () => {
  const original = JSON.stringify(archive);
  const state = selectDashboardState(archive, catalog, null, winter);
  const {data} = state;
  assert.equal(state.mode, "preview");
  assert.equal(data.season, 2027);
  assert.equal(data.preview.opening_day, "2027-04-02");
  assert.equal(data.preview.awaiting_official_data, false);
  assert.equal(data.preview.confirmed_setup, true);
  assert.deepEqual(data.previous_games, []);
  for (const field of ["last_updated", "playoff_races", "playoff_forecast", "first_half_winners", "season_state", "validation"]) {
    assert.equal(Object.hasOwn(data, field), false, field);
  }
  const names = data.teams.map(t => t.team);
  assert.equal(names.length, 10);
  assert.deepEqual(names, [...names].sort((a,b)=>a.localeCompare(b,"en-US")));
  assert.ok(names.includes("Ozarks Springbirds"));
  assert.ok(names.includes("Wichita Turbo Tubs"));
  assert.ok(!names.includes("Springfield Cardinals"));
  assert.ok(!names.includes("Wichita Wind Surge"));
  assert.deepEqual(data.power_formula.weights_by_view.recent, {diff:.60, win_pct:.30, owp:.10});
  for (const [key, view] of Object.entries(data.views)) {
    assert.equal(view.key, key);
    assert.deepEqual(view.teams, data.teams);
    for (const team of view.teams) {
      assert.equal(team.rank, null);
      assert.equal(team.power_score, 50);
      assert.equal(team.record, "0-0");
      assert.equal(team.pct, "—");
      assert.equal(team.owp, "—");
      assert.equal(team.rs, 0);
      assert.equal(team.ra, 0);
      assert.equal(team.diff, 0);
      assert.equal(team.playoff_clinched, undefined);
      assert.equal(team.power_delta_display, undefined);
    }
  }
  assert.equal(JSON.stringify(archive), original);
});

test("explicit historical archive is returned unchanged, including 2026 labels", () => {
  const state = selectDashboardState(archive, catalog, 2026, winter);
  assert.equal(state.mode, "archive");
  assert.equal(state.data, archive);
  assert.ok(state.data.views.overall.teams.some(t => t.team === "Wichita Wind Surge"));
  assert.throws(()=>selectDashboardState(archive, catalog, 2027, winter), /does not match/);
});

test("scheduled opening day is not enough to promote placeholder data", () => {
  const before = selectDashboardState(archive, catalog, null, new Date("2027-04-02T04:59:59Z"));
  const after = selectDashboardState(archive, catalog, null, new Date("2027-04-02T05:00:00Z"));
  assert.equal(before.data.preview.awaiting_official_data, false);
  assert.equal(after.mode, "preview");
  assert.equal(after.data.preview.awaiting_official_data, true);
  assert.equal(after.data.playoff_forecast, undefined);
});

test("official Opening Day and subsequent live data take precedence immediately", () => {
  const live = {season:2027, season_state:{no_completed_games:true}, playoff_forecast:{status:"active"},
    views:{overall:{teams:[]}}};
  const opening = selectDashboardState(live, catalog, null, new Date("2027-04-02T12:00:00Z"));
  assert.equal(opening.mode, "live");
  assert.equal(opening.data, live);
  assert.equal(opening.data.playoff_forecast.status, "active");
  const played = {...live, season_state:{no_completed_games:false}};
  assert.equal(selectDashboardState(played, catalog).data, played);
});

test("future offseason uses latest club labels provisionally instead of inventing future setup", () => {
  const published = structuredClone(archive);
  published.season = 2027;
  for (const team of published.views.overall.teams) {
    if(team.team_id===440) team.team="Ozarks Springbirds";
    if(team.team_id===3898) team.team="Wichita Turbo Tubs";
  }
  const state=selectDashboardState(published,[...catalog,{season:2027}],null,new Date("2027-10-15T12:00:00Z"));
  assert.equal(state.mode,"preview");
  assert.equal(state.data.season,2028);
  assert.equal(state.data.preview.confirmed_setup,false);
  assert.equal(state.data.preview.opening_day,null);
  assert.equal(state.data.power_formula,undefined);
  assert.ok(state.data.teams.some(t=>t.team==="Ozarks Springbirds"));
});

test("incomplete, duplicate or stale archived data fails closed", () => {
  const missing = structuredClone(archive);
  missing.views.overall.teams.pop();
  assert.throws(()=>selectDashboardState(missing,catalog),/complete archived/);
  const duplicate = structuredClone(archive);
  duplicate.views.overall.teams[1].team_id=duplicate.views.overall.teams[0].team_id;
  assert.throws(()=>selectDashboardState(duplicate,catalog),/complete archived/);
  const incomplete = {...archive,playoff_forecast:{status:"active"}};
  assert.throws(()=>selectDashboardState(incomplete,catalog),/complete archived/);
  assert.throws(()=>selectDashboardState(archive,[...catalog,{season:2027}]),/stale/);
});
