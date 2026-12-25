// A result whose answer was lost is sent again: the player must get the original answer, and the game must count once.
//   node --no-warnings server/test/repeatresult.mjs
import assert from "node:assert/strict";
import { makeEnv, call, advance, sql } from "./harness.mjs";

const T0 = Date.UTC(2027, 0, 1, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
let t = T0 + 60;
const token = (await call(env, "/register", { name: "Repeater", race: "zerg" }, { now: t })).data.token;
const queue = () => call(env, "/queue", { mode: "ranked", race: "zerg" }, { token, now: t });
const report = (extra) => ({ outcome: "win", duration: 590, map: "Test", my_race: "zerg", race: "zerg", note: "", stats: { apm: 90.5, opp_apm: 80 }, ...extra });
const send = (body, at = t) => call(env, "/result", body, { token, now: at });
const games = () => sql(env, "SELECT * FROM games WHERE a<0 ORDER BY id");
const player = () => sql(env, "SELECT wins, losses, mmr, rec FROM players WHERE name='Repeater'")[0];
const bot = (id) => sql(env, "SELECT wins, losses, mmr FROM bots WHERE id=?", id)[0];

// app 2.0.3 (no match_id) and newer apps
for (const id of [undefined, "abc123"]) {
  await queue(); t += 600;
  const body = report(id ? { match_id: id } : {});
  const a = await send(body);
  assert.equal(a.data.counted, true, JSON.stringify(a.data));
  const was = { n: games().length, p: player(), b: bot(games().at(-1).b) };
  const again = await send(body, t + 1800);
  assert.equal(again.status, 200, "the same result sent again was refused: " + JSON.stringify(again.data));
  for (const k of ["counted", "race", "before", "after", "delta", "placement", "placements_left", "ranked", "bot", "progress"]) {
    assert.deepEqual(again.data[k], a.data[k], k);
  }
  assert.notEqual(again.data.delta, 0);
  assert.deepEqual({ n: games().length, p: player(), b: bot(games().at(-1).b) }, was, "the game was counted twice");
  t += 3600;
}

// a different result is not a repeat, and neither is an old report with no name on it days later
assert.equal((await send(report({ match_id: "another" }))).status, 409);
assert.equal((await send(report({ outcome: "loss" }))).status, 409);
await queue(); t += 600;
await send(report({ duration: 400 }));
t += 3 * 3600;
assert.equal((await send(report({ duration: 400 }))).status, 409);

// an identical-looking report for a NEW game counts as a new game
{
  const n = games().length;
  await queue(); t += 600; await send(report());
  await queue(); t += 600; await send(report());
  assert.equal(games().length, n + 2);
}

// a repeat of the last game while the next one is on: the next game stays open
{
  await queue(); t += 600;
  await send(report({ match_id: "one" }));
  await queue(); t += 600;
  const n = games().length;
  assert.equal((await send(report({ match_id: "one" }))).data.counted, true);
  assert.equal(games().length, n);
  assert.equal((await send(report({ match_id: "two", outcome: "loss" }))).data.counted, true);
  assert.equal(games().length, n + 1);
}

// both copies on the way at once (the app gives up after 8 seconds and sends again): one game, one answer
for (let gap = 0; gap <= 40; gap++) {
  await queue(); t += 600;
  const n = games().length, w = player().wins, body = report({ match_id: "race" + gap });
  const later = (async () => { for (let i = 0; i < gap; i++) await null; return send(body); })();
  const [x, y] = await Promise.all([send(body), later]);
  assert.equal(games().length, n + 1, `two copies (${gap} apart) counted twice`);
  assert.equal(player().wins, w + 1);
  assert.equal(x.data.counted, true, JSON.stringify(x.data)); assert.equal(y.data.counted, true, JSON.stringify(y.data));
  assert.equal(x.data.delta, y.data.delta);
  assert.equal(x.data.me.wins, w + 1); assert.equal(y.data.me.wins, w + 1);
}

// a write that fails for another reason is an error, not an answer; sending it again counts the game
{
  await queue(); t += 600;
  const n = games().length, real = env.DB.batch;
  env.DB.batch = async (list) => { if (list.some((s) => /INSERT INTO games/.test(s.sql))) throw new Error("D1_ERROR: made to fail"); return real(list); };
  assert.equal((await send(report({ match_id: "broken" }))).status, 500);
  env.DB.batch = real;
  assert.equal((await send(report({ match_id: "broken" }))).data.counted, true);
  assert.equal(games().length, n + 1);
}
console.log("repeatresult: all checks passed");
