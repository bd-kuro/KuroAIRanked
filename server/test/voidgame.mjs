// Owner tool that calls off a game: node --no-warnings server/test/voidgame.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql, advance } from "./harness.mjs";
const T0 = Date.UTC(2027, 0, 1, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
let t = T0 + 60;
const tok = (await call(env, "/register", { name: "Leaver", race: "zerg" }, { now: t })).data.token;
async function game(outcome, dur = 590) {
  await call(env, "/queue", { mode: "ranked", race: "zerg" }, { token: tok, now: t });
  t += 600;
  const x = await call(env, "/result", { outcome, duration: dur, map: "Test", my_race: "zerg" }, { token: tok, now: t });
  assert.equal(x.status, 200); t += 30; return x.data;
}
const g1 = await game("win");
const snap = () => ({ p: sql(env, "SELECT mmr,wins,losses,s_wins,s_losses,streak,placements_left,ranked FROM players WHERE name='Leaver'")[0],
  e: sql(env, "SELECT mmr,wins,losses,s_wins,s_losses,streak,placements_left,ranked FROM player_races WHERE race='zerg' AND player_id=(SELECT id FROM players WHERE name='Leaver')")[0] });
const before = snap();
const g2 = await game("loss", 60);
const gid = sql(env, "SELECT max(id) AS id FROM games WHERE a<0")[0].id;
const botBefore = sql(env, "SELECT b, b_mmr, b_after FROM games WHERE id=?", gid)[0];
const botNow = sql(env, "SELECT mmr, wins, losses FROM bots WHERE id=?", botBefore.b)[0];
// wrong key is refused
const realFetch = await import("../src/index.js");
const bad = await realFetch.default.fetch(new Request("http://test/admin/void", { method: "POST", headers: { "content-type": "application/json", "x-admin-key": "x".repeat(30) }, body: JSON.stringify({ id: gid }) }), env, { waitUntil() {} });
assert.equal(bad.status, 403);
const list = await call(env, "/admin/games", { name: "leav" }, { now: t });
assert.ok(list.data.games.length === 2 && list.data.games[0].id === gid && list.data.games[0].won === false, JSON.stringify(list.data).slice(0, 300));
const v = await call(env, "/admin/void", { id: gid }, { now: t });
assert.ok(v.data.ok && v.data.was === "loss", JSON.stringify(v.data));
const after = snap();
assert.deepEqual({ ...after.e, mmr: Math.round(after.e.mmr) }, { ...before.e, mmr: Math.round(before.e.mmr) }, JSON.stringify([before, after]));
assert.deepEqual({ ...after.p, mmr: Math.round(after.p.mmr) }, { ...before.p, mmr: Math.round(before.p.mmr) });
const botAfter = sql(env, "SELECT mmr, wins, losses FROM bots WHERE id=?", botBefore.b)[0];
assert.ok(Math.abs(botAfter.mmr - (botNow.mmr - (botBefore.b_after - botBefore.b_mmr))) < 0.2 && botAfter.wins === botNow.wins - 1);
assert.equal(sql(env, "SELECT note FROM games WHERE id=?", gid)[0].note, "called off");
const again = await call(env, "/admin/void", { id: gid }, { now: t });
assert.equal(again.data.ok, false);
assert.deepEqual(snap().e.losses, before.e.losses);
// a win can be called off too, and the next game still counts
const g3 = await game("win");
const gid3 = sql(env, "SELECT max(id) AS id FROM games WHERE a<0")[0].id;
const v3 = await call(env, "/admin/void", { id: gid3 }, { now: t });
assert.ok(v3.data.ok && v3.data.was === "win");
assert.equal(snap().e.wins, before.e.wins); assert.equal(snap().e.placements_left, before.e.placements_left);
const g4 = await game("win"); assert.equal(g4.counted, true);
console.log("voidgame ok", v.data);
