// node --no-warnings server/test/friend-rating.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql, advance } from "./harness.mjs";

const T0 = Date.UTC(2027, 0, 1, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
await call(env, "/ladder", undefined, { now: T0 });   // brings the new database up to the current schema
let t = T0 + 60;

async function reg(name, race) {
  const r = await call(env, "/register", { name, race }, { now: t });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  return r.data;
}

const alpha = await reg("Alpha", "protoss");
const a = alpha.token, b = (await reg("Bravo", "terran")).token;
assert.equal((await call(env, "/friend", { code: alpha.me.code }, { token: b, now: t })).status, 200);
// A large favorite still gains points. A repeated report cannot rate the replay twice.
env.DB.raw.exec(`INSERT INTO player_races (player_id,race,mmr,ranked,placements_left,s_wins)
  SELECT id,race,CASE name WHEN 'Bravo' THEN 4007.7 ELSE 2224.8 END,1,0,12
  FROM players WHERE name IN ('Alpha','Bravo')`);
const report = (token, now, won) => call(env, "/friend_game", {
  key: "cd".repeat(16), duration: 600, map: "Blackrock LE", outcome: won ? "win" : "loss",
  my_race: won ? "terran" : "protoss", opp_race: won ? "protoss" : "terran", race: won ? "terran" : "protoss",
}, { token, now });
assert.equal((await report(b,t+620,true)).data.status, "waiting");
const loss = (await report(a,t+625,false)).data;
assert.equal(loss.status, "rated");
const win = (await report(b,t+630,true)).data;
assert.equal(win.delta, 30);
assert.equal(loss.delta, -30);
assert.equal(win.after, 4037.7);
assert.equal(loss.after, 2194.8);
assert.equal((await report(b,t+635,true)).data.after, win.after);
assert.equal(sql(env,"SELECT COUNT(*) AS n FROM games WHERE map='Blackrock LE' AND a<0 AND b<0")[0].n,1);

env.DB.raw.close();
console.log("Passed friend rating floor and replay deduplication");
