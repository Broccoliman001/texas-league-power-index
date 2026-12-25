const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {test} = require("node:test");
const crypto = require("node:crypto");
const {prepare, peakOf, nearestIndex, scopeTeams, shortLabel} = require("../history.js");
const root = process.env.SEASON_REVIEW_TEST_ROOT || path.resolve(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file));
const json = file => JSON.parse(read(file));
const catalog = json("data/replay/index.json");
const hash = file => crypto.createHash("sha256").update(read(file)).digest("hex");

for (const season of catalog.seasons) {
  const base = "data/replay/" + season + "/";
  const manifest = json(base + "manifest.json");
  const history = json(base + "history.json");
  const archive = json("data/archive/" + season + "/standings.json");
  const data = prepare(history, manifest);
  test(season + " replay checksum and archive binding", () => {
    assert.equal(hash(base+"history.json"), manifest.files["history.json"].sha256);
    assert.equal(hash(base+"games.json"), manifest.files["games.json"].sha256);
    assert.equal(hash("data/archive/"+season+"/standings.json"), manifest.archived_standings_sha256);
    assert.equal(data.gameCount, manifest.game_count);
    assert.equal(data.dates.length, manifest.game_days);
    assert.equal(data.season, season);
  });
  test(season + " game-day coverage and literal game totals", () => {
    const ledger = json(base+"games.json");
    const games = ledger.games.map(row=>Object.fromEntries(ledger.fields.map((f,i)=>[f,row[i]])));
    const ids = new Set(games.map(g=>g.game_pk));
    assert.equal(ids.size, manifest.game_count);
    const dayField = Object.fromEntries(history.day_fields.map((f,i)=>[f,i]));
    for (let i=0;i<data.dates.length;i++) {
      const completed = games.filter(g=>g.available_date<=data.dates[i]);
      assert.equal(completed.length,history.days[i][dayField.completed_games]);
      for (const team of data.teams) {
        const played = completed.filter(g=>[g.away_team_id,g.home_team_id].includes(team.team_id)).length;
        assert.equal(data.rows[team.team_id].overall[i]?.games ?? 0, played);
        assert.equal(data.rows[team.team_id].recent[i]?.games ?? 0, Math.min(played,data.window));
      }
    }
  });
  test(season + " final Recent scores exactly match frozen archive", () => {
    const expected = new Map(archive.views.recent.teams.map(t=>[t.team_id,t]));
    for (const t of data.teams) {
      const actual=data.rows[t.team_id].recent.at(-1), archived=expected.get(t.team_id);
      for (const k of ["power_score","games","wins","losses","rank","owp_num","power_diff_per_game","power_win_pct_num"]) {
        assert.equal(actual[k],archived[k],t.team+" "+k);
      }
    }
  });
  test(season + " scopes are league-normalized, complete, and disjoint", () => {
    assert.equal(scopeTeams(data,"all").length,10);
    assert.equal(scopeTeams(data,"North").length,5);
    assert.equal(scopeTeams(data,"South").length,5);
    assert.equal(new Set([...scopeTeams(data,"North"),...scopeTeams(data,"South")].map(t=>t.team_id)).size,10);
    for (const t of data.teams) {
      const peak=data.peaks[t.team_id];
      assert.ok(peak.row.games>=data.threshold);
      assert.equal(peak.row.power_score,Math.max(...data.rows[t.team_id].recent.filter(r=>r&&r.games>=data.threshold).map(r=>r.power_score)));
    }
  });
  test(season + " unverified and malformed replay fails closed", () => {
    assert.throws(()=>prepare(history,{...manifest,status:"unverified"}));
    assert.throws(()=>prepare(history,{...manifest,game_count:0}));
    const altered=structuredClone(history); altered.days[1][0]=altered.days[0][0];
    assert.throws(()=>prepare(altered,manifest));
    const broken=structuredClone(history); broken.days[0][5]=null;
    assert.throws(()=>prepare(broken,manifest));
  });
  if (season===2026) test("2026 Frisco peak and late decline reconcile",()=>{
    const peak=data.peaks[540];
    assert.equal(data.dates[peak.index],"2026-06-26");
    assert.equal(peak.row.power_score,86);
    assert.equal(data.rows[540].recent.at(-1).power_score,39.4);
    assert.equal(data.rows[540].overall.at(-1).power_score,59.5);
    assert.equal(data.dates[data.halfIndex],"2026-06-23");
    assert.equal(data.rows[440].recent[0],null); // Springfield did not play on the first available day.
  });
}
test("peak excludes incomplete samples and ties select earliest",()=>{
  const row=(score,games)=>({power_score:score,games});
  const peak=peakOf([null,row(97,5),row(80,18),row(80,30),row(79,30)],18);
  assert.equal(peak.index,2);
  assert.equal(peakOf([row(100,5)],18),null);
});
test("calendar-date chart selection uses nearest observed game day",()=>{
  const times=[0,1,5,9];
  assert.equal(nearestIndex(times,0),0);
  assert.equal(nearestIndex(times,4),2);
  assert.equal(nearestIndex(times,3),1);
  assert.equal(nearestIndex(times,100),3);
  assert.equal(nearestIndex(times,-5),0);
});

test("historical short labels follow the archived name rather than franchise ID",()=>{
  assert.equal(shortLabel({team_id:440,team:"Springfield Cardinals"}),"Cardinals");
  assert.equal(shortLabel({team_id:440,team:"Ozarks Springbirds"}),"Springbirds");
  assert.equal(shortLabel({team_id:3898,team:"Wichita Wind Surge"}),"Wind Surge");
  assert.equal(shortLabel({team_id:3898,team:"Wichita Turbo Tubs"}),"Turbo Tubs");
  assert.equal(shortLabel({team_id:440,team:"Future Name"}),"Future Name");
});
