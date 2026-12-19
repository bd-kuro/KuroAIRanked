// The scene (schema 12): node --no-warnings server/test/scene.mjs [old worker, default /tmp/oldsrv/index.js]
// A schema 11 database (made by the old worker, a few days in) is upgraded by the new one: a scene table appears and
// nothing else changes. Then a week of ladder: every item is checked against the games and cups it claims to be about,
// and the writes stay inside their caps.
// The old worker: git archive origin/main server/src | tar -x -C /tmp/oldsrv --strip-components=2
import assert from "node:assert/strict";
import { makeDB } from "./d1shim.mjs";
import { PER_DAY, KEEP, UPSET_GAP, HUMAN_UPSET_GAP, STREAKS, ENDED_STREAK, botGameItems, humanGameItems, cupItems } from "../src/scene.js";

const oldW = (await import(process.argv[2] || "/tmp/oldsrv/index.js")).default, newW = (await import("../src/index.js")).default;
const env = { DB: makeDB(), ADMIN_KEY: "test", ADMIN_API_KEY: "test-admin-api-key", KOFI_VERIFICATION_TOKEN: "kofi-test-token", ALLOW_SQL: "1", MIN_GAME_S: "0" };
const sql = (q, ...p) => env.DB.raw.prepare(q).all(...p).map((r) => ({ ...r }));
const exec = (q, ...p) => env.DB.raw.prepare(q).run(...p);
let sceneLic = null;
async function sceneLicense(now) {
  if (sceneLic) return sceneLic;
  const { ensureTestLicense } = await import("./harness.mjs");
  sceneLic = await ensureTestLicense(env, now);
  return sceneLic;
}
async function call(w, path, body, now, token) {
  const real = Date.now; Date.now = () => now * 1000;
  try {
    const headers = { "content-type": "application/json", "x-admin-key": "test" };
    if (token) headers.authorization = "Bearer " + token;
    if (body !== undefined && w === newW && !String(path).startsWith("/admin")) {
      const lic = await sceneLicense(now);
      headers["x-kuro-license"] = lic.key; headers["x-kuro-device"] = lic.fingerprint; headers["x-kuro-session"] = lic.session;
    }
    const res = await w.fetch(new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) }), env, { waitUntil() {} });
    const d = await res.json(); if (res.status !== 200) throw new Error(path + " " + JSON.stringify(d)); return d;
  } finally { Date.now = real; }
}
async function adv(w, until) { for (;;) { const r = await call(w, "/admin/tick", { now: until, steps: 1440, clans: true }, until); if (r.steps === 0 || r.behind === 0) return; } }

// ---- pure parts
const g0 = { w: 1, l: 2, wName: "Ax", lName: "Bo", wRanked: true, lRanked: true, wBefore: 3000, lBefore: 3000 + UPSET_GAP, wAfter: 3060, lStreakBefore: 0, wStreak: 1 };
assert.equal(botGameItems(g0, 3000 + UPSET_GAP, 1)[0].text, `Upset: Ax (3,000) beat Bo (${(3000 + UPSET_GAP).toLocaleString("en-US")}).`, "an upset at the line");
assert.equal(botGameItems({ ...g0, lBefore: 3000 + UPSET_GAP - 1 }, 0, 1).length, 0, "a smaller gap is not news");
assert.equal(botGameItems(g0, 3000 + UPSET_GAP + 0.5, 1).length, 0, "nor one below the line");
assert.equal(botGameItems({ ...g0, wRanked: false }, 0, 1).length, 0, "nor a game with someone unranked");
assert.equal(botGameItems({ ...g0, lBefore: 3000, lStreakBefore: ENDED_STREAK }, 0, 1)[0].kind, "streak_end");
assert.deepEqual(botGameItems({ ...g0, lStreakBefore: ENDED_STREAK }, 0, 1).map((x) => x.text), [`Upset: Ax (3,000) beat Bo (${(3000 + UPSET_GAP).toLocaleString("en-US")}), ending a ${ENDED_STREAK}-game win streak.`], "one line for one game");
assert.equal(botGameItems({ ...g0, lBefore: 3000, wStreak: STREAKS[0] }, 0, 1)[0].text, `Ax has won ${STREAKS[0]} in a row, now at 3,060 MMR.`);
assert.equal(botGameItems({ ...g0, lBefore: 3000, wStreak: STREAKS[0] + 1 }, 0, 1).length, 0, "only the milestone itself");
const h0 = { who: -7, name: "Will", b: 3, bName: "Cy", before: 3100, bBefore: 3100 + HUMAN_UPSET_GAP, after: 3160, won: true, placement: false, streak: 2 };
assert.equal(humanGameItems(h0, 1)[0].text, "Upset: Will (3,100) beat Cy (3,350).");
assert.equal(humanGameItems({ ...h0, placement: true }, 1).length, 0, "placements are not news");
assert.equal(humanGameItems({ ...h0, won: false }, 1).length, 0);
assert.deepEqual(humanGameItems({ ...h0, bBefore: 3100, streak: 5 }, 1).map((x) => x.kind), ["streak"]);

// ---- a schema 11 database, three days in
const T0 = Date.UTC(2027, 2, 1, 5) / 1000;            // a Monday; the Grandmaster Cup is on Saturday 6 March, 20:00 UTC
await call(oldW, "/world", undefined, T0);
await adv(oldW, T0 + 3 * 86400);
assert.equal(sql("SELECT value FROM meta WHERE key='schema'")[0].value, "11");
assert.equal(sql("SELECT COUNT(*) n FROM sqlite_master WHERE name='scene'")[0].n, 0, "no scene table before");
const tables = sql("SELECT name, sql FROM sqlite_master WHERE type IN ('table','index') AND name NOT LIKE 'sqlite%' ORDER BY name");
const keep = sql("SELECT COUNT(*) n, SUM(wins+losses) g, round(SUM(mmr)) m FROM bots")[0], games0 = sql("SELECT COUNT(*) n FROM games")[0].n;

// ---- the new worker's first minute upgrades it
let t = T0 + 3 * 86400 + 60;
await adv(newW, t);
assert.equal(sql("SELECT value FROM meta WHERE key='schema'")[0].value, "12", "schema 12");
const after = sql("SELECT name, sql FROM sqlite_master WHERE type IN ('table','index') AND name NOT LIKE 'sqlite%' ORDER BY name");
const NEW12 = ["scene", "bot_dms", "bot_dms_pid"];      // schema 12: the scene, and whispers bots send first (src/botdms.js)
assert.deepEqual(after.filter((x) => !NEW12.includes(x.name)), tables, "every other table and index exactly as it was");
for (const n of NEW12) assert.ok(after.some((x) => x.name === n), "new in 12: " + n);
const k2 = sql("SELECT COUNT(*) n, SUM(wins+losses) g FROM bots")[0];
assert.equal(k2.n, keep.n); assert.ok(k2.g >= keep.g && k2.g < keep.g + 200, "the bots carry on (one minute of games)");
assert.ok(sql("SELECT COUNT(*) n FROM games")[0].n >= games0);
await call(newW, "/world", undefined, t + 5);
await call(newW, "/health", undefined, t + 6);
assert.equal(sql("SELECT value FROM meta WHERE key='schema'")[0].value, "12", "a second read changes nothing");
// an old worker reading the upgraded database still works (a rollback is safe)
await call(oldW, "/world", undefined, t + 7);
await call(oldW, "/ladder", undefined, t + 8);

// ---- a week of ladder, with the cup on Saturday
const usage0 = JSON.parse(sql("SELECT value FROM meta WHERE key='usage'")[0].value);
const c0 = Date.now();
for (let d = 1; d <= 6; d++) await adv(newW, (t = T0 + 3 * 86400 + 60 + d * 86400));
console.log("6 days in", Math.round((Date.now() - c0) / 6), "ms per simulated day");
const items = sql("SELECT * FROM scene ORDER BY id");
const kinds = {};
for (const x of items) kinds[x.kind] = (kinds[x.kind] || 0) + 1;
console.log("scene items", items.length, kinds);
if (process.env.SCENE_DEBUG) {
  const ln = JSON.parse(sql("SELECT value FROM meta WHERE key='lines'")[0].value).lines;
  for (const [gap, lo] of [[200, 3], [250, 3], [300, 3], [200, 4], [250, 4], [300, 4]]) console.log("gap", gap, "line", lo, sql(`SELECT COUNT(*) n FROM games WHERE b_mmr - a_mmr >= ${gap} AND b_mmr >= ${ln[lo]} AND a>0 AND winner=a AND ts > ${T0 + 3 * 86400}`)[0].n);
  console.log("games", sql(`SELECT COUNT(*) n FROM games WHERE ts > ${T0 + 3 * 86400}`)[0].n, ln);
}
assert.ok(items.length >= 10, "a week makes some news: " + items.length);
const perDay = {};
for (const x of items) { const d = new Date(x.ts * 1000).toISOString().slice(0, 10); perDay[d] = (perDay[d] || 0) + 1; }
for (const [d, n] of Object.entries(perDay)) assert.ok(n <= PER_DAY + 8, d + ": " + n + " items");      // + cup and people's games, outside the cap
const line = JSON.parse(sql("SELECT value FROM meta WHERE key='lines'")[0].value).lines[4];

// every item is about a game (or cup) that really happened, with the numbers it says
let checked = 0;
for (const x of items) {
  const ids = JSON.parse(x.ids), data = JSON.parse(x.data);
  if (x.kind === "upset" && !data.human && ids.every((i) => i > 0) && !/Cup/.test(x.text)) {
    const g = sql("SELECT * FROM games WHERE a=?1 AND b=?2 AND winner=?1 AND ts=?3", ids[0], ids[1], x.ts);
    assert.equal(g.length, 1, "the upset's game: " + x.text);
    assert.ok(Math.abs(g[0].a_mmr - data.w_mmr) <= 1 && Math.abs(g[0].b_mmr - data.l_mmr) <= 1, "the MMRs it names");
    assert.ok(g[0].b_mmr - g[0].a_mmr >= UPSET_GAP);
    assert.ok(x.text.includes(g[0].a_name) && x.text.includes(g[0].b_name));
    checked++;
  } else if (x.kind === "streak" && !data.human) {
    const g = sql("SELECT * FROM games WHERE (a=?1 OR b=?1) AND ts<=?2 AND note<>'called off' ORDER BY ts DESC, id DESC LIMIT ?3", ids[0], x.ts, data.streak + 1);
    assert.ok(g.slice(0, data.streak).every((r) => r.winner === ids[0]), "the streak's games are all wins: " + x.text);
    if (g.length > data.streak) assert.notEqual(g[data.streak].winner, ids[0], "and the game before it was not: " + x.text);
    assert.ok(Math.abs(g[0].a_after - data.mmr) <= 1, "the MMR it names");
    checked++;
  } else if (x.kind === "streak_end") {
    const g = sql("SELECT * FROM games WHERE a=?1 AND b=?2 AND ts=?3", ids[0], ids[1], x.ts);
    assert.equal(g.length, 1, "the game that ended it");
    const prev = sql("SELECT winner FROM games WHERE (a=?1 OR b=?1) AND ts<?2 ORDER BY ts DESC, id DESC LIMIT ?3", ids[1], x.ts, data.streak);
    assert.ok(prev.length < data.streak || prev.every((r) => r.winner === ids[1]), "the streak it ended: " + x.text);
    checked++;
  } else if (x.kind === "cup") {
    const ev = sql("SELECT * FROM pro_events WHERE ts=?1", x.ts);
    assert.equal(ev.length, 1, "the cup it is about");
    const st = JSON.parse(ev[0].state);
    assert.equal(st.entrants[st.champion].pid, ids[0]);
    assert.ok(x.text.startsWith(st.entrants[st.champion].name + " won the " + ev[0].name), x.text);
    assert.deepEqual(cupItems(ev[0].name, st, x.ts).map((i) => i.text).sort(), sql("SELECT text FROM scene WHERE ts=?1", x.ts).map((r) => r.text).sort());
    checked++;
  }
}
assert.ok(checked >= items.length - 2, "nearly every item checked against its game: " + checked + "/" + items.length);
assert.ok(sql("SELECT COUNT(*) n FROM pro_events")[0].n >= 1, "the cup was played");
assert.ok(kinds.cup >= 1, "and made the scene");

// ---- a person's upset, reported by their app
const reg = await call(newW, "/register", { name: "Kurotest", race: "terran" }, t + 10);
const tok = reg.token, pid = reg.me.id;
exec("INSERT OR REPLACE INTO player_races (player_id, race, mmr, peak, season_peak, wins, losses, s_wins, s_losses, streak, placements_left, ranked) VALUES (?1, 'terran', 3200, 3200, 3200, 6, 4, 6, 4, 0, 0, 1)", pid);
exec("UPDATE players SET mmr=3200, ranked=1, placements_left=0, s_wins=6, s_losses=4 WHERE id=?1", pid);
await call(newW, "/queue", { mode: "ranked", race: "terran" }, t + 20, tok);
const hold = sql("SELECT * FROM holds WHERE player_id=?1", pid)[0];
exec("UPDATE bots SET mmr=3700 WHERE id=?1", hold.bot_id);
const res = await call(newW, "/result", { outcome: "win", duration: 600, map: "Test", my_race: "terran" }, t + 700, tok);
assert.ok(res.counted);
const mine = sql("SELECT * FROM scene WHERE kind='upset' AND ids LIKE ?1", `[${-pid},%`);
assert.equal(mine.length, 1, "the person's upset");
assert.equal(mine[0].text, `Upset: Kurotest (3,200) beat ${hold.info && JSON.parse(hold.info).bot_name} (3,700).`);
const lastGame = sql("SELECT * FROM games WHERE a=?1 ORDER BY id DESC LIMIT 1", -pid)[0];
assert.equal(lastGame.b_mmr, 3700); assert.equal(lastGame.a_mmr, 3200);

// ---- the view: JSON, newest first, `after` works, clans founded ride along
const v = await call(newW, "/scene", undefined, t + 800);
assert.ok(v.items.length > 0 && v.items.length <= 40);
assert.ok(v.items.every((x, i) => i === 0 || x.id < v.items[i - 1].id), "newest first");
assert.equal(v.last, v.items[0].id);
assert.equal((await call(newW, "/scene?after=" + v.last, undefined, t + 801)).items.length, 0, "nothing after the newest");
assert.deepEqual(v.clans, [], "clans only when asked");
const vc = await call(newW, "/scene?clans=1&after=" + v.last, undefined, t + 802);
assert.ok(Array.isArray(vc.clans) && vc.clans.every((c) => / founded the clan .+ \[.+\]\.$/.test(c.text)), JSON.stringify(vc.clans));
JSON.parse(JSON.stringify(v));

// ---- cost: rows written for the scene in a week, against what the ladder writes anyway
const usage1 = JSON.parse(sql("SELECT value FROM meta WHERE key='usage'")[0].value);
console.log("usage today", usage1, "scene rows", items.length, "(", Math.round(items.length / 6), "a day )");
assert.ok(items.length / 6 <= PER_DAY, "within the daily cap");

// ---- pruning: newDay keeps the newest KEEP
exec(`INSERT INTO scene (ts, kind, text, ids, data) SELECT ${t}, 'upset', 'filler', '[]', '{}' FROM (SELECT 1 FROM bots LIMIT ${KEEP + 50})`);
await adv(newW, (t += 86400));
assert.ok(sql("SELECT COUNT(*) n FROM scene")[0].n <= KEEP + PER_DAY + 10, "pruned to the newest " + KEEP);
console.log("ok");
