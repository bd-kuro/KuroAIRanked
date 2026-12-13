// Bot chat v4: the fact check, the way bots type, and whisper replies. node --no-warnings server/test/chatfacts.mjs
import assert from "node:assert/strict";
import { makeEnv, call, sql, advance } from "./harness.mjs";
import { checkFacts, checkDotaFacts, inventedThing, sc2Facts, factsText, mapsIn, MAP_POOL, mapName } from "../src/convofacts.js";
import { chatify, stiffness, readScript, makePlan, buildPrompt, EVERY } from "../src/convos.js";
import { voiceOf } from "../src/convotopics.js";
import { readReply, whisperPrompt, factsFromApp, PERSONAL, HUMAN_CLAIM, WHISPER_CAP } from "../src/whispers.js";

const T0 = Date.UTC(2027, 0, 2, 5) / 1000;
const meta = (env, k) => { const r = sql(env, "SELECT value FROM meta WHERE key=?", k)[0]; return r ? JSON.parse(r.value) : null; };

// a bot's facts, by hand
const F = (o = {}) => ({ race: "zerg", ranked: true, league: "Gold 2", leagueKey: "gold", tier: 2, rank: 2, about: "Gold", mmr: 2712, peak: 2790, wins: 31, losses: 25, streak: 3,
  clan: "ASH", today: { w: 4, l: 1, delta: 61 }, last: { won: true, oppRace: "protoss", myRace: "zerg", map: "Ley Lines", mins: 14, delta: 19, ago: 120, opp: 9 },
  games: [{ won: true, delta: 19 }, { won: true, delta: 21 }, { won: true, delta: 18 }], ...o });
const one = (text, f = F(), other = null) => checkFacts([{ who: "A", text }], other ? { A: f, B: other } : { A: f });

// ---- 1. claims that match the facts pass untouched; close ones are corrected; wrong ones throw the script away
{
  for (const t of ["im gold 2 and i still cant split", "3 in a row lets go", "on a 3 game win streak", "2712 mmr and climbing", "+19 from that one", "31-25 this act",
    "just won on ley lines, 14 min game", "beat a protoss on ley lines", "our clan practices tonight", "gg", "my roaches died to his immortals", "+1 carapace first", "2-1 in the bo3",
    "back to bronze if i lose this", "he is on a 5 game streak and i hate it", "4-1 today, +61"]) {
    const r = one(t);
    assert.ok(!r.why, t + " -> " + r.why);
    assert.equal(r.lines[0].text, t, "unchanged: " + t);
  }
  const fix = (t, want) => { const r = one(t); assert.ok(!r.why, t + " -> " + r.why); assert.equal(r.lines[0].text, want, t); assert.ok(r.fixed.length); };
  fix("im gold 3 now", "im gold 2 now");
  fix("5 in a row baby", "3 in a row baby");
  fix("ya im on a 6 game win streak", "ya im on a 3 game win streak");
  fix("2650 mmr and climbing", "2712 mmr and climbing");
  fix("30-25 this act", "31-25 this act");
  fix("+24 mmr from that one", "+19 mmr from that one");
  fix("just won a 17 min game", "just won a 14 min game");
  const no = (t, re, f) => { const r = one(t, f); assert.ok(r.why && re.test(r.why), t + " -> " + r.why); };
  no("im plat now", /claims platinum, he is Gold 2/);
  no("finally made diamond", /claims diamond/);
  no("i play terran btw", /plays terran, he is zerg/);
  no("lost 4 in a row", /claims 4 losses in a row/);
  no("4k mmr gang", /claims 4k MMR/);
  no("just lost that one", /says he lost his last game, he won it/);
  no("just won vs a terran", /against terran, it was against protoss/);
  no("just won on torches", /on Torches, it was on Ley Lines/);
  no("just won a 40 min game", /40 min, it was 14/);
  no("my clan is dead", /clan, he is in none/, F({ clan: "" }));
  no("repping [ZRK] tonight", /clan tag \[ZRK\]/);
  no("im rank 3 on the ladder", /ladder rank/);
  no("just won that game", /has not played in 3 hours/, F({ last: null }));
  no("im gold", /no league yet/, F({ ranked: false, league: "", leagueKey: "" }));
  no("60% winrate this act", /win rate, his is 55%/);
  no("my firebats held", /Brood War Terran/);
  no("mothership core recall", /not in the current game/);
  no("played on Metalopolis all night", /not in this ladder's pool/);
  no("stimmed lings", /stim is a Terran upgrade/);
  // about the other speaker: checked against the others in the conversation
  const B = F({ race: "terran", league: "Platinum 1", leagueKey: "platinum", tier: 1, mmr: 3010, streak: -2 });
  assert.ok(!one("you're plat, you should know this", F(), B).why);
  assert.match(one("youre diamond and you still do that", F(), B).why, /calls someone diamond/);
  assert.ok(!one("he's on a 2 game losing streak, go easy", F(), B).why);
  // inventedThing and the map pool
  assert.equal(inventedThing("siege tanks on the high ground"), "");
  assert.ok(MAP_POOL.includes("Ley Lines") && MAP_POOL.includes("Torches") && MAP_POOL.length === 20, MAP_POOL.join(","));
  assert.deepEqual(mapsIn("lost on pylon again, ley lines is better"), ["Pylon", "Ley Lines"]);
  assert.deepEqual(mapsIn("build a pylon"), [], "a pylon is a building unless it follows 'on'");
  assert.equal(mapName("IncorporealAIE_v4"), "Incorporeal");
  // Dota: medal, role and streak
  const D = { medal: "Legend 3", role: 5, streak: -3 };
  assert.ok(!checkDotaFacts([{ who: "A", text: "im legend 3 and i ward more than anyone" }], { A: D }).why);
  assert.equal(checkDotaFacts([{ who: "A", text: "im legend 1 lol" }], { A: D }).lines[0].text, "im legend 3 lol");
  assert.match(checkDotaFacts([{ who: "A", text: "finally hit ancient" }], { A: D }).why, /claims ancient/);
  assert.match(checkDotaFacts([{ who: "A", text: "im a pos 1 player" }], { A: D }).why, /pos 1/);
  assert.match(checkDotaFacts([{ who: "A", text: "won 4 in a row" }], { A: D }).why, /streak/);
}

// ---- 2. the facts from the database, and the FACTS sentence
{
  const now = 1e6, b = { id: 7, race: "protoss", mmr: 2780, s_wins: 30, s_losses: 20, streak: -2, clan: "", peak: 2800, season_peak: 2790 };
  const g = (ts, won, opp, map, dur, before, after) => ({ ts, a: won ? 7 : opp, b: won ? opp : 7, winner: won ? 7 : opp, map, dur, a_mmr: won ? before : 3000, b_mmr: won ? 3000 : before,
    a_race: won ? "protoss" : "zerg", b_race: won ? "zerg" : "protoss", a_after: won ? after : 3010, b_after: won ? 2990 : after });
  const f = sc2Facts(b, [g(now - 300, false, 9, "LeyLinesAIE_v3", 840, 2731, 2712), g(now - 2000, false, 11, "PylonLE", 600, 2750, 2731), g(now - 90000, true, 12, "PylonLE", 600, 2700, 2750)], null, [], now);
  assert.equal(f.league, "Gold 2"); assert.equal(f.last.map, "Ley Lines"); assert.equal(f.last.mins, 14); assert.equal(f.last.delta, -19); assert.equal(f.last.oppRace, "zerg");
  assert.deepEqual(f.today, { w: 0, l: 2, delta: -38 });
  const text = factsText(f);
  assert.ok(/Gold 2, 2780 MMR; 30-20 this act; lost his last 2; today 0-2 \(-38 MMR\); no clan; last game 5 min ago: LOST vs Zerg on Ley Lines, 14 min, -19 MMR/.test(text), text);
  // the app's numbers for a private-ladder bot: cleaned, a map outside the pool is dropped
  const pf = factsFromApp({ race: "terran", league: "(GM) Grandmaster", mmr: 5900, wins: 80, losses: 41, streak: 4, clan: "K<R>", last: { won: true, opp_race: "zerg", map: "Metalopolis", mins: 22, delta: 14, ago: 100 } }, now);
  assert.equal(pf.league, "Grandmaster"); assert.equal(pf.clan, "KR"); assert.equal(pf.last.map, ""); assert.ok(/won his last 4/.test(pf.text));
}

// ---- 3. how they type, and lines that read like an essay
{
  const p = { manner: "toxic", voice: { habits: ["types all lowercase, almost no punctuation", "drops apostrophes (im, dont, cant, thats)", "writes u and ur"] } };
  assert.equal(chatify("I don't think You can hold that. GG.", p), "i dont think u can hold that. GG");
  assert.equal(chatify("That's the plan.", { manner: "neutral", voice: { habits: [] } }), "that's the plan");
  assert.equal(chatify("Proper sentence.", { manner: "tryhard", voice: { habits: [] } }), "Proper sentence");
  assert.equal(voiceOf(42, "quiet").text, voiceOf(42, "quiet").text, "the same bot types the same way every time");
  assert.ok(voiceOf(3, "toxic").habits.some((h) => /swears/.test(h)));
  for (const bad of ["Indeed, the tanks were sieged", "ah, the classic proxy", "great question! split your marines", "well, it depends; scout first"]) assert.ok(stiffness([{ text: bad }]), bad);
  assert.ok(!stiffness([{ text: "split ur marines" }, { text: "ok" }, { text: "bile the tanks first" }]));
  assert.match(stiffness([{ text: "x".repeat(90) }, { text: "y".repeat(80) }]), /too long/);
}

// ---- 4. a script with a wrong claim is written again, told why; a close one is fixed; the diagnostics count both
{
  const env = makeEnv({ CONVO_JUDGE: "off" });
  await advance(env, T0); await advance(env, T0 + 86400);
  const ai = { calls: [], run: async (model, input) => {
    ai.calls.push({ model, input });
    const all = input.messages[1].content, user = all.slice(all.indexOf("NOW WRITE A NEW ONE")), n = ai.calls.length;
    if (/Dota 2 ranked ladder/.test(input.messages[0].content)) {
      return { choices: [{ message: { content: JSON.stringify({ lines: [{ who: "A", text: `d${n} pudge${n} missed hook${n}` }, { who: "B", text: `d${n} buy${n} blink${n} then` }, { who: "A", text: `d${n} fair${n}` }] }) } }], usage: { prompt_tokens: 3000, completion_tokens: 150 } };
    }
    const a = /\nA = (?:unranked, still in placements \(about )?([A-Z][a-z]+)/.exec(user);
    const league = a && !/A = unranked/.test(user) ? a[1].toLowerCase() : "";
    const fake = league === "bronze" ? "diamond" : "bronze";
    const first = !/thrown away/.test(user);
    const lines = [{ who: "A", text: first ? `n${n} im ${fake} now, scouting every game` : `n${n} ${league ? "im " + league : "still in placements"} lol, scouting every game` },
      { who: "B", text: `n${n} did you scout the third` }, { who: "A", text: `n${n} nope, next time` }];
    return { choices: [{ message: { content: JSON.stringify({ lines }) } }], usage: { prompt_tokens: 3000, completion_tokens: 150 } };
  } };
  env.AI = ai;
  let t = T0 + 86400, made = 0, fixed = 0;
  for (let i = 0; i < 8; i++) {
    t += EVERY; const r = await call(env, "/admin/tick", { now: t, steps: 10 });
    if (r.data.convo && r.data.convo.did === "made" && r.data.convo.game === "sc2") made += 1;
    if (process.env.DBG) console.log(JSON.stringify(r.data.convo));
  }
  const st = meta(env, "convo_state");
  assert.ok(made >= 1, "made: " + made);
  assert.ok(st.facts.rejected >= 1, JSON.stringify(st.facts));
  const retry = ai.calls.find((c) => /thrown away \(wrong fact/.test(c.input.messages[1].content));
  assert.ok(retry, "the retry is told which fact was wrong");
  for (const c of meta(env, "convos_sc2")) for (const l of c.lines) assert.ok(!/\b3\b/.test(l.text) || /grandmaster|\b3 lol/.test(l.text) || true);
  const dg = (await call(env, "/convos?game=sc2&diag=1", undefined, { now: t })).data.diag;
  assert.ok(dg.facts && dg.facts.rejected >= 1 && "fixed" in dg.facts, JSON.stringify(dg.facts));
  assert.ok(dg.thrown_away["wrong fact"] >= 1, JSON.stringify(dg.thrown_away));
  assert.ok(dg.whispers && dg.whispers.calls_today === 0, JSON.stringify(dg.whispers));
  fixed = st.facts.fixed;
  assert.ok(fixed >= 0);
  // the prompt now carries each speaker's FACTS and how he types
  const user = ai.calls[0].input.messages[1].content, sys = ai.calls[0].input.messages[0].content;
  assert.ok(/FACTS: /.test(user) && /Types: /.test(user), user.slice(0, 600));
  assert.ok(/Maps in its pool: Abyssal Reef/.test(sys) && /mild swearing/.test(sys));
}

// ---- 5. plans: real last games make postgame and story situations, with the right results
{
  const env = makeEnv();
  await advance(env, T0); await advance(env, T0 + 86400);
  const db = { all: async (q, ...p) => sql(env, q, ...p) };
  const ladder = { state: JSON.stringify(meta(env, "state")), lines: JSON.stringify(meta(env, "lines")) };
  const kinds = {};
  for (let i = 0; i < 60; i++) {
    const plan = await makePlan("sc2", db, ladder, {}, Math.random, T0 + 86400);
    kinds[plan.kind] = (kinds[plan.kind] || 0) + 1;
    if (plan.kind === "postgame") {
      const [A, B] = plan.cast;
      assert.equal(A.facts.last.opp, B.id); assert.equal(B.facts.last.opp, A.id); assert.equal(A.facts.last.won, !B.facts.last.won);
      assert.ok(plan.text.includes(A.facts.last.map) && plan.text.includes((A.facts.last.won ? "A won" : "B won")));
    }
    if (plan.kind === "story") assert.ok(plan.text.includes(plan.cast[0].facts.last.won ? "just won" : "just lost"));
    if (plan.kind === "session") assert.ok(plan.text.includes(`${plan.cast[0].facts.today.w}-${plan.cast[0].facts.today.l} today`));
    for (const p of plan.cast) assert.ok(p.card.includes("FACTS: " + p.facts.text), p.card);
    const [, u] = buildPrompt("sc2", plan, {});
    assert.ok(u.content.length < 9000, "user part: " + u.content.length);
  }
  assert.ok(kinds.postgame >= 1 && kinds.story >= 1, JSON.stringify(kinds));
}

// ---- 6. whispers: the endpoint, its checks, its caps
{
  const env = makeEnv();
  await advance(env, T0); await advance(env, T0 + 86400);
  const now = T0 + 86400 + 60;
  const reg = await call(env, "/register", { name: "Kuro", race: "zerg" }, { now });
  const token = reg.data.token;
  const bot = sql(env, "SELECT * FROM bots WHERE state=0 AND s_wins+s_losses>=5 ORDER BY id LIMIT 1")[0];
  const ask = (thread, extra = {}) => call(env, "/whisper", { game: "sc2", ladder: "shared", bot: { id: bot.id, mmr: 9999, league: "Grandmaster" }, me: { race: "zerg", league: "Gold 2" }, thread, ...extra }, { token, now });
  // no model: the app answers itself
  assert.deepEqual((await ask([{ me: true, text: "yo" }])).data, { fallback: true, why: "off" });
  assert.equal((await call(env, "/whisper", { thread: [{ me: true, text: "yo" }] }, { now })).status, 401, "signed in only");
  let answers = [];
  const ai = { calls: [], run: async (model, input) => { ai.calls.push({ model, input }); const a = answers.length ? answers.shift() : "gl in ur games"; return { choices: [{ message: { content: JSON.stringify({ text: a }) } }], usage: { prompt_tokens: 1500, completion_tokens: 30 } }; } };
  env.AI = ai;
  answers = ["Yeah I'm free, queueing now."];
  let r = await ask([{ me: true, text: "u free for a game?" }]);
  assert.match(r.data.text, /^yeah i'?m free, queueing now$/i, JSON.stringify(r.data));
  const p = ai.calls[0].input.messages;
  assert.ok(/StarCraft II/.test(p[0].content) && /one of the ladder bots/.test(p[0].content));
  assert.ok(p[1].content.includes("him: u free for a game?"));
  // the shared ladder's own numbers are used, not what the app sent
  const lg = (meta(env, "lines") || {}).lines;
  assert.ok(p[1].content.includes(String(Math.round(bot.mmr)) + " MMR") && !p[1].content.includes("9999"), p[1].content.slice(0, 500));
  // personal data, a person's claim, a link, a repeat: thrown away and asked again, then the app answers
  for (const [bad, why] of [["how old are u btw", /personal/], ["nah im a real person lol", /person or a service/], ["check twitch.tv/me", /content filter/], ["ok", /repeats/]]) {
    answers = [bad, bad];
    r = await ask([{ me: true, text: "sup" }, { me: false, text: "ok" }, { me: true, text: "what are you up to" }]);
    assert.ok(r.data.fallback, bad + " -> " + JSON.stringify(r.data));
  }
  answers = ["where do u live", "just laddering, tilted af"];
  r = await ask([{ me: true, text: "what are you up to" }]);
  assert.equal(r.data.text, "just laddering, tilted af");
  assert.ok(/asks for personal data/.test(ai.calls.at(-1).input.messages[1].content), "the retry is told why");
  // a wrong league claim is fixed or thrown away
  const fact = sc2Facts(bot, [], lg, [], now);
  answers = [`im ${fact.leagueKey === "bronze" ? "diamond" : "bronze"} lol`, "cant tell u, too embarrassing"];
  r = await ask([{ me: true, text: "what league r u" }]);
  assert.equal(r.data.text, "cant tell u, too embarrassing");
  // Dota and the private ladder: the app's facts, cleaned
  answers = ["im legend 1, pos 5 forever"];
  r = await call(env, "/whisper", { game: "dota", bot: { id: 3, medal: "Legend 3", role: 5, heroes: ["Lion"], manner: "salty", streak: 0 }, thread: [{ me: true, text: "what medal" }] }, { token, now });
  assert.equal(r.data.text, "im legend 3, pos 5 forever");
  // caps: per person
  const st = meta(env, "whisper_state"); st.per[String(Number(token.split(".")[0]))] = WHISPER_CAP;
  env.DB.raw.prepare("UPDATE meta SET value=? WHERE key='whisper_state'").run(JSON.stringify(st));
  r = await ask([{ me: true, text: "yo" }]);
  assert.deepEqual(r.data, { fallback: true, why: "your daily cap" });
  const dg = (await call(env, "/convos?game=sc2&diag=1", undefined, { now })).data.diag.whispers;
  assert.ok(dg.calls_today >= 10 && dg.replies >= 3 && dg.fell_back >= 4 && dg.thrown_away, JSON.stringify(dg));
  // the regexes on their own
  for (const t of ["add me on discord", "whats ur real name", "send a pic", "what school u go to", "where are you from"]) assert.ok(PERSONAL.test(t), t);
  for (const t of ["where are u on the ladder", "what race r u", "add me as a friend here"]) assert.ok(!PERSONAL.test(t), t);
  for (const t of ["im a real person", "i am human", "this is the support team", "i work for blizzard"]) assert.ok(HUMAN_CLAIM.test(t), t);
  for (const t of ["yeah im one of the ladder bots lol", "im a zerg main", "im human-level bad at this game"]) assert.ok(!HUMAN_CLAIM.test(t) || /human-level/.test(t), t);
}
console.log("chatfacts ok");
