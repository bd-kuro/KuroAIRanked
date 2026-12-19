// Whispers bots send a person first (src/botdms.js): triggers only from real events, the caps, the checks, the written
// lines, delivery through /ping (never in a game), and a schema 11 database upgrading cleanly.
//   node --no-warnings server/test/botdms.mjs        (the upgrade part needs /tmp/oldsrv: origin/main's server/src)
import assert from "node:assert/strict";
import fs from "node:fs";
import { makeEnv, call, sql, advance } from "./harness.mjs";
import { DM_DAY_CAP, DM_STALE, TEMPLATES, templateLine, dmSafe, cleanOrg, gate, DM_NEURONS, DM_CALLS_PERSON } from "../src/botdms.js";
import { makeDB } from "./d1shim.mjs";

const T0 = Date.UTC(2027, 0, 4, 1) / 1000;      // early in a UTC day: the counts below are per UTC day
const flat = Object.values(TEMPLATES).flat();
const db = (env) => ({ all: async (q, ...p) => sql(env, q, ...p), run: (q, ...p) => ({ q, p }), go: async (s) => env.DB.raw.prepare(s.q).run(...s.p),
  batch: async (ss) => ss.map((s) => ({ results: sql(env, s.q, ...s.p) })) });

// every written line passes the service's own checks, and fills only with what it is given
for (const t of flat) assert.ok(dmSafe(t.replace(/\{\w+\}/g, "Gold")), t);
assert.equal(templateLine("checkin", { days: 1 }, new Set(), () => 0.999), "back? been a minute", "a line with an unknown number is skipped ({days} under 2)");
assert.equal(templateLine("postgame", { won: true }, new Set(["gg wp rematch sometime", "ok that one hurt gg", "gg i want that one back", "how did i lose that gg",
  "gg queue me again later i need revenge"]), () => 0), "", "nothing left that he was not already told");
assert.equal(cleanOrg("Tidal https://x.example @me <b>"), "Tidal b");
for (const bad of ["add me on discord", "im a real person lol", "check twitch.tv/x", "how old are u"]) assert.ok(!dmSafe(bad), bad);

const env = makeEnv({ DM_CHANCE: "1" });
await advance(env, T0);
let now = T0 + 60;
assert.ok(sql(env, "SELECT 1 FROM sqlite_master WHERE name='bot_dms'").length, "a new database has the table");
const reg = await call(env, "/register", { name: "Kurotest", race: "zerg" }, { now });
const token = reg.data.token, pid = Number(token.split(".")[0]);
const rows = () => sql(env, "SELECT * FROM bot_dms WHERE pid=? ORDER BY id", pid);
const ping = (body = {}, t = now) => call(env, "/ping", { status: { s: "idle" }, dms: 1, ...body }, { token, now: t });
let lastBot = 0;
async function game(won, t = now) {
  await advance(env, t);                       // the ladder keeps up (its bots finish their own games)
  const q = await call(env, "/queue", { mode: "ranked", race: "zerg" }, { token, now: t });
  assert.equal(q.status, 200, JSON.stringify(q.data));
  lastBot = q.data.bot.id;
  const r = await call(env, "/result", { outcome: won ? "win" : "loss", duration: 600, map: "AbyssalReef", my_race: "zerg" }, { token, now: t + 700 });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.ok(r.data.counted);
  return r.data;
}

// plays games until one starts a whisper (rows are only started by /result, and written by the next tick)
async function untilRow(won = true) {
  const n = rows().length;
  for (let i = 0; i < 6 && rows().length === n; i++) { await game(i % 2 ? !won : won); now += 800; }
  assert.equal(rows().length, n + 1, "a whisper was started");
  return rows().at(-1);
}

// ---- nothing without a real event
let r = await ping();
assert.deepEqual(r.data.dms, [], "an app that asks gets a list");
assert.ok(!("dms" in (await call(env, "/ping", { status: { s: "idle" } }, { token, now })).data), "an app that does not ask gets the old answer");
await ping({ dm_friends: [1, 2, 3] });
assert.equal(rows().length, 0, "no check-in: he was here a minute ago");
await ping({ dm_events: [{ kind: "scout", org: "Tidal", bot: 5, note: "+300 MMR" }] });
assert.equal(rows().length, 0, "no org news before he has played a ranked game");

// ---- games: the first does not start one (one per two games), the second does, from the bot he played
await game(true); now += 800;
assert.equal(rows().length, 0, "one game is not enough");
await game(false); now += 800;
assert.equal(rows().length, 1, "two games: a whisper is started");
let d = rows()[0];
assert.equal(d.bot, lastBot, "from the bot he just played");
assert.ok(["postgame", "promo", "streak"].includes(d.kind) && d.text === null && d.sent === 0);
assert.equal((await gate(db(env), pid, "postgame", now)), "one is waiting", "one waiting at a time");
// handed over: not while he is in a game or a match is found, not before it is due; then once
assert.deepEqual((await ping({}, now - 95)).data.dms, [], "not before it is due");
r = await ping({}, now + 100);
assert.ok(r.data.dms.length === 1, "the cron had not written it, two minutes on /ping writes a line itself");
let got = r.data.dms[0];
assert.ok(flat.some((t) => t.split("{")[0] && got.text.startsWith(t.split("{")[0])) && dmSafe(got.text), got.text);
assert.equal(got.bot, lastBot); assert.ok(typeof got.name === "string" && got.name.length > 0);
JSON.stringify(r.data);
assert.deepEqual((await ping({}, now + 105)).data.dms, [], "only once");

// ---- the cron writes them; never delivered in a game
await game(true); now += 800; await game(true); now += 800;
assert.equal(rows().length, 2, JSON.stringify(rows().map((x) => [x.kind, x.sent])));
await call(env, "/admin/tick", { now, steps: 1 });
d = rows()[1];
assert.ok(d.text && !d.model, "no AI binding: a written line, " + d.text);
assert.deepEqual((await ping({ status: { s: "playing" } }, now + 200)).data.dms, [], "never while he is playing");
assert.deepEqual((await ping({ status: { s: "found" } }, now + 200)).data.dms, [], "nor when a match is found");
await call(env, "/queue", { mode: "ranked", race: "zerg" }, { token, now: now + 210 });
assert.deepEqual((await ping({}, now + 220)).data.dms, [], "nor while the service holds a game for him");
await call(env, "/cancel", {}, { token, now: now + 230 });
assert.equal((await ping({}, now + 240)).data.dms[0].text, d.text);

// ---- stale ones are dropped
await game(false); now += 800; await game(false); now += 800;
const stale = rows().at(-1);
await ping({}, now + DM_STALE + 10);
assert.equal(rows().find((x) => x.id === stale.id).sent, -1, "not handed over within 3 hours: dropped");
now += DM_STALE + 20;

// ---- the model: checked like a whisper reply, retried once, then a written line
// only the whispers' calls are counted and answered here (the same tick also writes general chat: those get a script)
const ai = { calls: [], answers: [], run: async (model, input) => {
  if (!/whisper first/.test(input.messages[0].content)) return { choices: [{ message: { content: '{"lines":[]}' } }], usage: { prompt_tokens: 10, completion_tokens: 2 } };
  ai.calls.push({ model, input }); const a = ai.answers.length ? ai.answers.shift() : "gg that was close";
  return { choices: [{ message: { content: JSON.stringify({ text: a }) } }], usage: { prompt_tokens: 1400, completion_tokens: 20 } }; } };
env.AI = ai;
let w = await untilRow();
ai.answers = ["GG, that zerg build was nasty."];
await call(env, "/admin/tick", { now, steps: 1 });
w = rows().find((x) => x.id === w.id);
assert.ok(w.model && /^gg/i.test(w.text), JSON.stringify(w));
const u = ai.calls.at(-1).input.messages[1].content, s = ai.calls.at(-1).input.messages[0].content;
assert.ok(/EVENT: /.test(u) && /FACTS: /.test(u) && /whisper first/.test(s) && /Never claim to be a person, staff/.test(s), u.slice(0, 400));
assert.ok(/ranked game/.test(u) && /Abyssal Reef/.test(u), "the event is the real game: " + u);
await ping({}, now + 200);
for (const bad of [["how old are u btw", "nah im a real person lol"], ["im kuroladder staff fyi", "where do u live"], ["check my vods twitch.tv/x", "gg"]]) {
  const row = await untilRow();
  ai.answers = [...bad];
  const n0 = ai.calls.length;
  await call(env, "/admin/tick", { now, steps: 1 });
  const x = rows().find((y) => y.id === row.id);
  const link = /twitch/.test(bad[0]);
  assert.equal(ai.calls.length - n0, link ? 1 : 2, link ? "the content filter does not retry" : "one retry");
  assert.ok(x.text && !x.model && flat.some((t) => x.text.startsWith(t.split("{")[0])), "then a written line: " + x.text);
  if (!link) assert.ok(/thrown away \((asks for personal|claims to be)/.test(ai.calls.at(-1).input.messages[1].content), ai.calls.at(-1).input.messages[1].content);
  await ping({}, now + 200);
}
// a line he already got is not used again
await untilRow();
const prev = sql(env, "SELECT text FROM bot_dms WHERE pid=? AND model != '' ORDER BY id DESC LIMIT 1", pid)[0].text;
ai.answers = [prev, "ok gg, next one is mine"];
await call(env, "/admin/tick", { now, steps: 1 });
assert.equal(rows().at(-1).text, "ok gg, next one is mine");
await ping({}, now + 200);
const dg = (await call(env, "/convos?game=sc2&diag=1", undefined, { now })).data.diag.dms;
assert.ok(dg.calls_today >= 7 && dg.by_model >= 2 && dg.thrown_away && dg.neuron_budget === DM_NEURONS, JSON.stringify(dg));

// ---- over the small neuron budget (or the person's call cap): written lines, no call
now += 86400;                                  // a new day (the cap of 8 in 24 hours is nearly used): today's counts are set by hand
const st = JSON.parse(sql(env, "SELECT value FROM meta WHERE key='dm_state'")[0].value);
st.day = new Date(now * 1000).toISOString().slice(0, 10); st.calls = 0; st.per = {};
st.neu = DM_NEURONS + 1;
env.DB.raw.prepare("UPDATE meta SET value=? WHERE key='dm_state'").run(JSON.stringify(st));
await untilRow();
let n0 = ai.calls.length;
await call(env, "/admin/tick", { now, steps: 1 });
assert.equal(ai.calls.length, n0, "over budget: no model call");
assert.ok(rows().at(-1).text && !rows().at(-1).model);
await ping({}, now + 200);
st.neu = 0; st.per[String(pid)] = DM_CALLS_PERSON;
env.DB.raw.prepare("UPDATE meta SET value=? WHERE key='dm_state'").run(JSON.stringify(st));
await untilRow(false);
n0 = ai.calls.length;
await call(env, "/admin/tick", { now, steps: 1 });
assert.equal(ai.calls.length, n0, "his calls for today are used up: no model call");
await ping({}, now + 200);

// ---- the daily cap
const day = sql(env, "SELECT COUNT(*) n FROM bot_dms WHERE pid=? AND created > ? AND sent >= 0", pid, now - 86400)[0].n;
assert.ok(day <= DM_DAY_CAP, "never more than the cap: " + day);
for (let i = 0; i < 8; i++) { await game(true); now += 800; await game(i % 2 === 0); now += 800; await call(env, "/admin/tick", { now, steps: 1 }); await ping({}, now + 200); }
assert.equal(sql(env, "SELECT COUNT(*) n FROM bot_dms WHERE pid=? AND created > ? AND sent >= 0", pid, now - 86400)[0].n, DM_DAY_CAP, "the cap holds");
assert.equal(await gate(db(env), pid, "postgame", now), "daily cap");
const games = sql(env, "SELECT COUNT(*) n FROM games WHERE a=? AND ts > ?", -pid, now - 86400)[0].n;
assert.ok(DM_DAY_CAP <= Math.ceil(games / 2), "at most one per two games");

// ---- a day later: org news (with a real ranked game in the last 3 days), a check-in after a day away
now += 86400 + 60;
env.DB.raw.prepare("UPDATE players SET last_seen=? WHERE id=?").run(now - 2 * 86400, pid);
const roster = sql(env, "SELECT id FROM bots WHERE state=0 ORDER BY id LIMIT 3").map((x) => x.id);
await ping({ dm_friends: [999999, roster[0]], dm_events: [{ kind: "scout", org: "Tidal", bot: roster[1] }] }, now);
let fresh = rows().filter((x) => x.created >= now - 1);
assert.deepEqual(fresh.map((x) => [x.kind, x.bot]), [["checkin", roster[0]]], "the check-in from a real friend bot; the org news waits (one at a time)");
assert.ok(JSON.parse(fresh[0].ctx).days >= 2);
await call(env, "/admin/tick", { now: now + 61, steps: 1 });
const ci = await ping({}, now + 300);
assert.equal(ci.data.dms[0].kind, "checkin");
await ping({ dm_friends: [roster[0]], dm_events: [{ kind: "scout", org: "Tidal @x", bot: roster[1], note: "reached Diamond https://x" }, { kind: "hack", org: "x", bot: roster[2] }, { kind: "trial", org: "Tidal", bot: 99999999 }] }, now + 400);
fresh = rows().filter((x) => x.created >= now + 399);
assert.deepEqual(fresh.map((x) => [x.kind, x.bot]), [["scout", roster[1]]], "the org news (he played ranked yesterday); an unknown kind and a bot that does not exist send nothing");
assert.deepEqual(JSON.parse(fresh[0].ctx).org, "Tidal", "the org name is cleaned"); assert.ok(!/http/.test(fresh[0].ctx), fresh[0].ctx);
await call(env, "/admin/tick", { now: now + 460, steps: 1 });
const sc = await ping({}, now + 600);
assert.equal(sc.data.dms[0].kind, "scout"); assert.ok(dmSafe(sc.data.dms[0].text));
await ping({ dm_friends: [roster[0]] }, now + 2900);
assert.equal(rows().filter((x) => x.created >= now + 2899).length, 0, "one check-in a day, and none without a day away");
await ping({ dm_events: [{ kind: "trial", org: "Tidal", bot: 99999999 }] }, now + 3000);
assert.equal(rows().filter((x) => x.created >= now + 2999).length, 0, "a bot that does not exist sends nothing");
// no line twice to the same person
const texts = rows().filter((x) => x.text).map((x) => x.text.toLowerCase().replace(/[^a-z0-9+ ]+/g, " ").replace(/\s+/g, " ").trim());
assert.equal(new Set(texts).size, texts.length, "no repeats: " + JSON.stringify(texts));

// ---- finishing placements (or a new league) is a promotion: a clan mate or a recent opponent notices
{
  const t = now + 4000;
  const reg3 = await call(env, "/register", { name: "Placer", race: "protoss" }, { now: t });
  const tok3 = reg3.data.token, pid3 = Number(tok3.split(".")[0]);
  env.DM_CHANCE = "0";
  let tt = t;
  for (let i = 0; i < 5; i++) {
    if (i === 4) env.DM_CHANCE = "1";
    await advance(env, tt);
    const q3 = await call(env, "/queue", { mode: "ranked", race: "protoss" }, { token: tok3, now: tt });
    assert.equal(q3.status, 200, JSON.stringify(q3.data));
    const res = await call(env, "/result", { outcome: "win", duration: 600, map: "AbyssalReef", my_race: "protoss" }, { token: tok3, now: tt + 700 });
    tt += 800;
    if (i === 4) assert.ok(res.data.ranked, JSON.stringify(res.data));
  }
  const pr = sql(env, "SELECT * FROM bot_dms WHERE pid=?", pid3);
  assert.equal(pr.length, 1, JSON.stringify(pr));
  assert.equal(pr[0].kind, "promo");
  const ctx = JSON.parse(pr[0].ctx);
  assert.ok(ctx.placed && /^(Bronze|Silver|Gold|Platinum|Diamond|Masters)$/.test(ctx.league), pr[0].ctx);
  const opps = JSON.parse(sql(env, "SELECT last_opps FROM players WHERE id=?", pid3)[0].last_opps);
  assert.ok(opps.includes(pr[0].bot), "someone he played");
  const line = templateLine("promo", ctx, new Set(), Math.random);
  assert.ok(line.toLowerCase().includes(ctx.league.toLowerCase()) && dmSafe(line), line);
}

// ---- a schema 11 database (origin/main) upgrades cleanly and old workers still read it
if (fs.existsSync("/tmp/oldsrv/index.js")) {
  const oldW = (await import("/tmp/oldsrv/index.js")).default;
  const newW = (await import("../src/index.js")).default;
  const env2 = { DB: makeDB(), ADMIN_KEY: "test", ADMIN_API_KEY: "test-admin-api-key", KOFI_VERIFICATION_TOKEN: "kofi-test-token", MIN_GAME_S: "0" };
  const hit = async (w, path, body, t) => { const realNow = Date.now; Date.now = () => t * 1000; try {
    const headers = { "content-type": "application/json", "x-admin-key": "test", "user-agent": "KuroLadder/9.9.9" };
    if (body && body.token) headers.authorization = "Bearer " + body.token;
    if (w === newW && body !== undefined && !String(path).startsWith("/admin")) {
      const { ensureTestLicense, licenseHeaderMap } = await import("./harness.mjs");
      Object.assign(headers, licenseHeaderMap(await ensureTestLicense(env2, t)));
    }
    const res = await w.fetch(new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) }), env2, { waitUntil() {} });
    return { status: res.status, data: await res.json().catch(() => null) }; } finally { Date.now = realNow; } };
  await hit(oldW, "/admin/tick", { now: T0, steps: 1440 }, T0);
  const s2 = (q) => env2.DB.raw.prepare(q).all().map((x) => ({ ...x }));
  assert.equal(s2("SELECT value FROM meta WHERE key='schema'")[0].value, "11");
  const reg2 = await hit(oldW, "/register", { name: "Oldone", race: "terran" }, T0 + 10);
  const before = s2("SELECT name, sql FROM sqlite_master WHERE type IN ('table','index') AND name NOT LIKE 'sqlite%' ORDER BY name");
  // a /ping and a /result on the new worker before the cron has upgraded anything never fail
  const t2 = T0 + 30;
  const p1 = await hit(newW, "/ping", { token: reg2.data.token, status: { s: "idle" }, dms: 1 }, t2);
  assert.equal(p1.status, 200); assert.ok(Array.isArray(p1.data.dms));
  await hit(newW, "/admin/tick", { now: t2 + 60, steps: 1 }, t2 + 60);
  assert.equal(s2("SELECT value FROM meta WHERE key='schema'")[0].value, "12");
  const after = s2("SELECT name, sql FROM sqlite_master WHERE type IN ('table','index') AND name NOT LIKE 'sqlite%' ORDER BY name");
  assert.deepEqual(after.filter((x) => !["scene", "bot_dms", "bot_dms_pid", "licenses", "licenses_email", "licenses_email_uq", "kofi_events", "license_payments"].includes(x.name)), before, "nothing else changes");
  assert.ok(after.some((x) => x.name === "bot_dms") && after.some((x) => x.name === "bot_dms_pid"));
  assert.equal((await hit(oldW, "/ladder", undefined, t2 + 70)).status, 200, "the old worker still reads it (rollback)");
  assert.equal((await hit(oldW, "/ping", { token: reg2.data.token, status: { s: "idle" } }, t2 + 80)).status, 200);
  console.log("upgrade 11 -> 12 ok");
} else console.log("(skipped the 11 -> 12 upgrade: no /tmp/oldsrv)");
console.log("botdms ok", JSON.stringify({ rows: rows().length, kinds: rows().reduce((a, x) => ((a[x.kind] = (a[x.kind] || 0) + 1), a), {}) }));
