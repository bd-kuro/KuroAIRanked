// Long run of the shared-ladder service on its fake database: 80 days across a soft act change and an episode
// change, with three registered players (two of them friends) playing every day. Invariants every simulated day.
//   node --no-warnings qa/soak_server.mjs [days]
import { makeEnv, call, sql, advance } from "../server/test/harness.mjs";

const DAYS = Number(process.argv[2]) || (process.env.QA_QUICK ? 16 : 80);
const bad = []; let checks = 0;
const ok = (c, msg) => { checks++; if (!c) { bad.push(msg); console.log("  FAIL:", String(msg).slice(0, 400)); } return !!c; };
const fin = (x) => typeof x === "number" && Number.isFinite(x);
const env = makeEnv();
// starts on 20 February 2027 (act 2 of episode 1 once counted from the service's own start): March is a soft
// reset, April opens a new episode when DAYS reaches it
const T0 = Date.UTC(2027, 1, 20, 5) / 1000;
await advance(env, T0);
let t = T0 + 60;
const people = [];
for (const [name, race] of [["Soaker", "zerg"], ["Buddy", "terran"], ["Third", "random"]]) {
  const r = await call(env, "/register", { name, race }, { now: t });
  ok(r.status === 200 && r.data.token, "register " + name + ": " + JSON.stringify(r.data).slice(0, 200));
  people.push({ name, race, tok: r.data.token, id: r.data.me.id, code: r.data.me.code, games: 0, wins: 0 });
}
const [A, B, C] = people;
let r = await call(env, "/friend", { code: B.code }, { token: A.tok, now: t });
ok(r.status === 200, "add friend by code: " + JSON.stringify(r.data).slice(0, 200));
r = await call(env, "/friend", { code: A.code }, { token: A.tok, now: t });
ok(r.status >= 400 && r.status < 500 && r.data.error, "adding yourself as a friend should be refused: " + r.status + " " + JSON.stringify(r.data).slice(0, 120));
for (const code of ["", "ZZZZZ-ZZZZZ", "<b>x</b>", "A".repeat(5000), null, 5, {}, []]) {
  r = await call(env, "/friend", { code }, { token: A.tok, now: t });
  ok(r.status >= 400 && r.status < 500 && typeof r.data.error === "string", "bad friend code " + JSON.stringify(code).slice(0, 30) + " -> " + r.status + " " + JSON.stringify(r.data).slice(0, 120));
}
async function game(P, outcome) {
  const q = await call(env, "/queue", { mode: "ranked", race: P.race === "random" ? "random" : P.race }, { token: P.tok, now: t });
  if (!ok(q.status === 200, `day queue ${P.name}: ${q.status} ${JSON.stringify(q.data).slice(0, 200)}`)) return;
  t += 600;
  const x = await call(env, "/result", { outcome, duration: 590, map: "Test", my_race: P.race === "random" ? "zerg" : P.race }, { token: P.tok, now: t });
  if (ok(x.status === 200, `result ${P.name}: ${x.status} ${JSON.stringify(x.data).slice(0, 200)}`)) { P.games++; P.wins += outcome === "win" ? 1 : 0; }
  t += 30;
}
const seasons = []; let slow = 0, maxGm = 0; const t00 = Date.now();
for (let day = 1; day <= DAYS; day++) {
  const dayStart = T0 + day * 86400;
  const w = Date.now(); await advance(env, dayStart); const took = (Date.now() - w) / 1000;
  if (took > 60) { slow++; ok(false, `day ${day}: one simulated day took ${took.toFixed(0)}s`); }
  t = Math.max(t, dayStart) + 60;
  for (const P of people) { if (P === C && day % 3) continue; for (let g = 0; g < (P === A ? 3 : 1); g++) await game(P, (day + g + P.id) % 3 ? "win" : "loss"); }
  // a friend game reported by both sides (the same replay facts from each app)
  // invariants
  const bots = sql(env, "SELECT id, mmr, skill, wins, losses, s_wins, s_losses, state, peak FROM bots");
  ok(bots.every((b) => fin(b.mmr) && b.mmr >= 0 && b.mmr < 12000), `day ${day}: a bot has a broken MMR: ${JSON.stringify(bots.find((b) => !(fin(b.mmr) && b.mmr >= 0 && b.mmr < 12000)))}`);
  ok(bots.every((b) => fin(b.skill)), `day ${day}: a bot has a broken skill`);
  ok(bots.every((b) => Number.isInteger(b.wins) && Number.isInteger(b.losses) && b.wins >= 0 && b.losses >= 0 && b.s_wins >= 0 && b.s_losses >= 0 && b.s_wins <= b.wins && b.s_losses <= b.losses),
    `day ${day}: a bot has a broken record: ${JSON.stringify(bots.find((b) => !(b.s_wins <= b.wins && b.s_losses <= b.losses && b.wins >= 0 && b.losses >= 0)))}`);
  const pl = sql(env, "SELECT * FROM players");
  for (const p of pl) {
    ok(fin(p.mmr) && p.mmr >= 0, `day ${day}: player ${p.name} MMR ${p.mmr}`);
    const P = people.find((x) => x.id === p.id);
    const races = sql(env, "SELECT * FROM player_races WHERE player_id=?", p.id);
    const rw = races.reduce((s, x) => s + x.wins, 0), rl = races.reduce((s, x) => s + x.losses, 0);
    ok(rw + rl === P.games && rw === P.wins, `day ${day}: ${p.name} played ${P.games} (${P.wins} won) but the service has ${rw}-${rl}`);
    ok(races.every((x) => fin(x.mmr) && x.mmr >= 0 && x.s_wins <= x.wins && x.s_losses <= x.losses && x.placements_left >= 0 && x.placements_left <= 5), `day ${day}: ${p.name} has a broken race rating ${JSON.stringify(races).slice(0, 300)}`);
  }
  const holds = sql(env, "SELECT * FROM holds");
  ok(holds.length === 0, `day ${day}: ${holds.length} bots are still held for a game that ended`);
  const dupe = sql(env, "SELECT a, b, ts, COUNT(*) n FROM games GROUP BY a, b, ts HAVING n > 1 LIMIT 1");
  ok(dupe.length === 0, `day ${day}: the same game is recorded twice ${JSON.stringify(dupe)}`);
  for (const path of ["/health", "/world", "/ladder", "/roster", "/pro", "/catalog", "/profile?id=" + bots[5].id, "/profile?id=-" + A.id, "/profile?id=abc", "/profile?id=999999999", "/avatar?id=1", "/nope"]) {
    const x = await call(env, path, undefined, { now: t });
    ok(x.status < 500, `day ${day}: GET ${path} -> ${x.status} ${JSON.stringify(x.data).slice(0, 160)}`);
    if (x.status === 200 && !(x.data instanceof ArrayBuffer)) ok(!/NaN|Infinity|undefined/.test(JSON.stringify(x.data).replace(/"[^"]*"/g, '""')), `day ${day}: GET ${path} carries NaN or undefined`);
  }
  const lad = (await call(env, "/ladder", undefined, { now: t })).data;
  const rows = lad.rows || lad.ladder || lad.players || [];
  if (day === 1) console.log("  note: ladder keys", Object.keys(lad).join(","), "rows", rows.length, rows[0] ? Object.keys(rows[0]).join(",") : "");
  const W = (await call(env, "/world", undefined, { now: t })).data; const L = W.lines || {};
  maxGm = Math.max(maxGm, (L.gm_ids || []).length);
  if (Array.isArray(L.gm_ids)) {
    ok(new Set(L.gm_ids).size === L.gm_ids.length, `day ${day}: someone is on the Grandmaster list twice`);
    ok(L.gm_ids.length <= 50 && (L.gm_n == null || L.gm_n === L.gm_ids.length), `day ${day}: Grandmaster list has ${L.gm_ids.length} members, gm_n says ${L.gm_n}`);
    const gmBots = L.gm_ids.filter((i) => i > 0);
    if (gmBots.length) {
      const q = sql(env, `SELECT id, mmr, s_wins + s_losses g, state FROM bots WHERE id IN (${gmBots.join(",")})`);
      ok(q.length === gmBots.length && q.every((b) => b.state === 0), `day ${day}: a Grandmaster is not an active ladder player`);
      ok(q.every((b) => b.g >= 5), `day ${day}: a Grandmaster has not finished placements: ${JSON.stringify(q.find((b) => b.g < 5))}`);
    }
  }
  const h = (await call(env, "/health", undefined, { now: t })).data;
  if (!seasons.length || seasons[seasons.length - 1][0] !== h.season) {
    const top = sql(env, "SELECT MAX(mmr) hi, MIN(mmr) lo FROM bots WHERE state=0")[0];
    seasons.push([h.season, h.season_no, day, Math.round(top.hi), Math.round(top.lo), (L.gm_ids || []).length]); console.log("  note: day", day, "lines", JSON.stringify(L).slice(0, 300));
  }
  for (const P of people) {
    const pg = await call(env, "/ping", {}, { token: P.tok, now: t });
    ok(pg.status === 200, `day ${day}: ping ${P.name} -> ${pg.status} ${JSON.stringify(pg.data).slice(0, 200)}`);
  }
}
console.log("  note: most Grandmasters on one day:", maxGm);
console.log("  note: acts seen (key, number, first day, top MMR, bottom MMR, GMs):", JSON.stringify(seasons));
if (DAYS >= 45) ok(seasons.length >= 3, "the run should cross two act changes: " + JSON.stringify(seasons));
for (let i = 1; i < seasons.length; i++) ok(seasons[i][1] === seasons[i - 1][1] + 1, `act number went ${seasons[i - 1][1]} -> ${seasons[i][1]}`);
const n = sql(env, "SELECT (SELECT COUNT(*) FROM games) g, (SELECT COUNT(*) FROM bots) b, (SELECT COUNT(*) FROM bots WHERE state=0) live")[0];
console.log(`  note: ${DAYS} days in ${((Date.now() - t00) / 1000).toFixed(0)}s; games kept ${n.g}, bots ${n.b} (${n.live} active)`);
ok(n.g < 3_000_000, "the games table grew to " + n.g + " rows");
// friends see each other, and removing works
r = await call(env, "/ping", {}, { token: A.tok, now: t });
console.log("  note: ping keys", Object.keys(r.data).join(","));
r = await call(env, "/friend", { code: B.code, remove: true }, { token: A.tok, now: t });
ok(r.status === 200, "remove friend: " + JSON.stringify(r.data).slice(0, 160));
console.log(`server soak: ${checks} checks, ${bad.length} failed`);
for (const b of bad.slice(0, 40)) console.log("  -", String(b).slice(0, 400));
process.exit(bad.length ? 1 : 0);
