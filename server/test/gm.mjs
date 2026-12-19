// Grandmaster members: drawn once a day, 15 games per 3 weeks to stay. node --no-warnings server/test/gm.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql, advance } from "./harness.mjs";
const T0 = Date.UTC(2027, 0, 2, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
let t = T0 + 60;
const reg = await call(env, "/register", { name: "Champ", race: "zerg" }, { now: t });
const tok = reg.data.token, pid = reg.data.me.id;
async function game(outcome = "win") {
  await call(env, "/queue", { mode: "ranked", race: "zerg" }, { token: tok, now: t });
  t += 600;
  const x = await call(env, "/result", { outcome, duration: 590, map: "Test", my_race: "zerg" }, { token: tok, now: t });
  assert.equal(x.status, 200); t += 30;
}
for (let i = 0; i < 5; i++) await game();
const exec = (q, ...p) => env.DB.raw.prepare(q).run(...p);
exec("UPDATE player_races SET mmr=6500, peak=6500 WHERE player_id=?", pid); exec("UPDATE players SET mmr=6500 WHERE id=?", pid);
t = T0 + 86400 + 3 * 3600; await advance(env, t);
const top = sql(env, "SELECT id FROM bots WHERE state=0 AND s_wins+s_losses>=5 ORDER BY mmr DESC LIMIT 60").map((r) => r.id);
assert.ok(top.length === 60, "need 60 ranked bots, have " + top.length);
top.forEach((id, i) => exec("UPDATE bots SET mmr=?, skill=? WHERE id=?", 6000 - i * 5, 6000 - i * 5, id));
const lines = async () => { await call(env, "/ladder", undefined, { now: t }); return (await call(env, "/world", undefined, { now: t })).data.lines; };
t = T0 + 2 * 86400 + 3 * 3600; await advance(env, t);
let L = await lines();
assert.ok(Array.isArray(L.gm_ids) && L.gm_ids.length === 50 && L.gm_ids.includes(-pid) && L.gm_n === 50, JSON.stringify(L).slice(0, 300));
// nobody gets in during the day
const outsider = sql(env, "SELECT id FROM bots WHERE state=0 AND s_wins+s_losses>=5 AND mmr<4000 LIMIT 1")[0].id;
exec("UPDATE bots SET mmr=7000, skill=7000 WHERE id=?", outsider);
t += 4 * 3600; await advance(env, t); L = await lines();
assert.ok(!L.gm_ids.includes(outsider), "entered before the daily draw");
t = T0 + 3 * 86400 + 3 * 3600; await advance(env, t); L = await lines();
assert.ok(L.gm_ids.includes(outsider) && L.gm_ids.length === 50 && L.gm_ids.includes(-pid), "daily draw");
// three weeks without playing: out, although still the highest rating
exec("UPDATE player_races SET mmr=9000 WHERE player_id=?", pid); exec("UPDATE players SET mmr=9000 WHERE id=?", pid);
t = T0 + 24 * 86400 + 3 * 3600; await advance(env, t); L = await lines();
assert.ok(!L.gm_ids.includes(-pid) && L.gm_ids.length >= 40, "inactive member should be out: " + JSON.stringify(sql(env, "SELECT value FROM meta WHERE key='gm'")).slice(0, 200));
// 15 games later: back in at the next draw. Ranked friend games count too, also the ones lost (stored with the player as b)
for (let i = 0; i < 8; i++) await game();
const friendId = -999;
for (let i = 0; i < 7; i++) exec("INSERT INTO games (ts,a,b,winner,map,dur,a_mmr,b_mmr,delta,note) VALUES (?,?,?,?,?,?,?,?,?,?)",
  t + i, friendId, -pid, friendId, "Test", 600, 6000, 9000, 50, "friend game");
exec("UPDATE player_races SET mmr=9000 WHERE player_id=?", pid); exec("UPDATE players SET mmr=9000 WHERE id=?", pid);
t = Math.floor(t / 86400) * 86400 + 86400 + 8 * 3600; await advance(env, t); L = await lines();
assert.ok(L.gm_ids.includes(-pid), "active again, should be back");
// a member who falls under the Masters line (4680) is out the same day, and nobody under the line is ever a member
const faller = L.gm_ids.find((i) => i > 0);
exec("UPDATE bots SET mmr=4500, skill=4500 WHERE id=?", faller);
t += 2 * 3600; await advance(env, t); L = await lines();
assert.ok(!L.gm_ids.includes(faller), "a member under the Masters line should be out at once");
const under = sql(env, "SELECT id, mmr FROM bots WHERE id IN (" + L.gm_ids.filter((i) => i > 0).join(",") + ") AND mmr < 4680");
assert.equal(under.length, 0, "members under the line: " + JSON.stringify(under));
console.log("gm ok", L.gm_n, L.gm_cut, L.gm_day);
