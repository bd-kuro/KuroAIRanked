// Whisper replies: a bot answering a private message from the person using the app (bot chat v4, 13 Dec 2026).
//
// POST /whisper (signed in): the app sends the thread so far (its last lines, both sides) and who the bot is; the
// answer is { text, model } or { fallback: true, why } (the app then answers with its own written lines). The app
// calls this while the person's "smart replies" box is on (on by default since 13 Dec 2026; the box turns it off).
//
// The reply is checked like the general chat's scripts (convos.js): the content filter, the game's own words, things
// that are not true in the game, the bot's own facts (convofacts.js), plus rules for whispers: no asking for personal
// data, no links or other apps, never claiming to be a person or a service, no repeating his own earlier lines. One
// failed check gets one more try, told why; then the app's own lines answer.
//
// Facts: on the shared StarCraft II ladder the bot is read from the database (the app's numbers are not used). For the
// private ladder and Dota the app's numbers are the truth (those ladders live in the app); they are cleaned first.
//
// Cost: per person WHISPER_CAP calls a UTC day, all people together WHISPER_DAY, and an estimated neuron budget a day
// (WHISPER_NEURONS, Worker variable CONVO_WHISPER_NEURONS) after which the cheap model answers. Nothing is stored but
// counts (meta key whisper_state): the thread itself is never kept on the service.
import { MODELS, BUDGET_MODEL, blocked, cleanLine, chatify, outputText, findJson, askModel, neurons, shortName, tidy } from "./convos.js";
import { GLOSSARY, untrue } from "./convowords.js";
import { sc2Persona, dotaCardFor, RACE_NAME } from "./convotopics.js";
import { sc2Facts, factsText, checkFacts, checkDotaFacts, MAP_POOL, mapName } from "./convofacts.js";

export const WHISPER_CAP = 150;          // calls per person per UTC day (two a whisper at most)
export const WHISPER_DAY = 800;          // calls per UTC day, everyone together
export const WHISPER_NEURONS = 12000;    // estimated neurons a day on the first model; then the cheap one
export const WHISPER_TOKENS = 150;
export const THREAD_MAX = 12;            // lines of the thread sent along (both sides)
const TIMEOUT_MS = 12000;

// Asking for things a stranger in a game chat has no business asking, or taking the talk somewhere else.
export const PERSONAL = /\b(?:how old (?:are|r) (?:you|u)|(?:your|ur) age|where (?:do |d )?(?:you|u) live|where (?:are|r) (?:you|u) from|what(?:'s| is|s) (?:your|ur) (?:real )?name|real name|(?:your|ur) (?:address|school|job|number|phone)|phone ?(?:number|#)|e-?mail|discord|snap(?:chat)?|insta(?:gram)?|tik ?tok|twitter|whatsapp|telegram|facebook|reddit|twitch|youtube|add me on|dm me on|hit me up on|send (?:me )?(?:a |your |ur )?(?:pic|photo|selfie|face)|what school|which school|where do (?:you|u) work|credit card|password|paypal|venmo|cash ?app|steam (?:id|name|profile)|battle ?tag|btag|friend code|ip address|irl\b(?= (?:meet|hang))|meet up)\b/i;
// A bot saying it is a person, staff, a coach or a service.
export const HUMAN_CLAIM = /\b(?:i'?m|im|i am)\s+(?:a\s+|an\s+)?(?:real (?:person|human|guy|player)|human|not a bot|staff|an? admin|admin|moderator|a mod|mod|dev|developer|support|official|coach|from (?:kuroladder|blizzard|valve|support))\b|\b(?:kuroladder|blizzard|valve) (?:support|staff|team)\b|\bcustomer (?:service|support)\b|\bi work (?:for|at)\b|\b(?:this is|i'?m from) (?:the )?(?:support|admin) team\b/i;

const norm = (t) => String(t || "").toLowerCase().replace(/[^a-z0-9+ ]+/g, " ").replace(/\s+/g, " ").trim();
const grams = (t, n = 3) => { const w = norm(t).split(" ").filter(Boolean), out = []; for (let i = 0; i + n <= w.length; i++) out.push(w.slice(i, i + n).join(" ")); return out; };
const int = (x, lo, hi, d = 0) => { const v = Math.round(Number(x)); return Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : d; };
const word = (x, n = 24) => String(x || "").replace(/[^A-Za-z0-9 '\-]/g, "").trim().slice(0, n);
const parse = (s, d) => { try { const v = JSON.parse(s); return v && typeof v === "object" ? v : d; } catch { return d; } };
const SET = "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=?2";
const LEAGUE_KEYS = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"];

// "Gold 2" / "Masters 1" / "Grandmaster" / "(GM) ..." / "Unranked" from the app, as facts.
function leagueFromLabel(label) {
  const t = String(label || "").replace(/\(GM\)\s*/, "").trim().toLowerCase();
  const m = t.match(/^(bronze|silver|gold|platinum|plat|diamond|masters?|grandmaster)(?:\s+([1-3]))?/);
  if (!m) return null;
  const key = m[1] === "plat" ? "platinum" : m[1].startsWith("master") ? "masters" : m[1];
  const tier = key === "grandmaster" ? 0 : Number(m[2]) || 1;
  const name = key === "grandmaster" ? "Grandmaster" : key[0].toUpperCase() + key.slice(1) + " " + tier;
  return { key, tier, name, rank: LEAGUE_KEYS.indexOf(key) };
}

// The bot's facts from what the app sent (private ladder): every field cleaned, anything odd left out.
export function factsFromApp(bot, now) {
  const lg = leagueFromLabel(bot.league);
  const wins = int(bot.wins, 0, 5000), losses = int(bot.losses, 0, 5000);
  const L = bot.last && typeof bot.last === "object" ? bot.last : null;
  const race = RACE_NAME[bot.race] ? bot.race : "random";
  const map = L && L.map && MAP_POOL.some((p) => p.toLowerCase() === mapName(L.map).toLowerCase()) ? mapName(L.map) : "";
  const last = L ? { won: !!L.won, oppRace: RACE_NAME[L.opp_race] ? L.opp_race : "", myRace: RACE_NAME[L.race] ? L.race : race === "random" ? "" : race, map,
    mins: int(L.mins, 1, 120, 12), delta: int(L.delta, -200, 200), ago: int(L.ago, 0, 86400 * 30, 99999), opp: 0, before: 0, after: 0 } : null;
  const f = {
    race, label: true, ranked: !!lg, league: lg ? lg.name : "", leagueKey: lg ? lg.key : "", tier: lg ? lg.tier : 0, rank: lg ? lg.rank : 2, about: lg ? lg.name.split(" ")[0] : "Gold",
    mmr: int(bot.mmr, 0, 9000), peak: int(bot.peak || bot.mmr, 0, 9000), wins, losses, streak: int(bot.streak, -60, 60),
    clan: String(bot.clan || "").replace(/[^A-Za-z0-9]/g, "").slice(0, 5), last: last && last.ago < 3 * 3600 ? last : null, games: last ? [last] : [],
    today: { w: int(bot.today_w, 0, 200), l: int(bot.today_l, 0, 200), delta: int(bot.today_delta, -3000, 3000) },
  };
  f.text = factsText(f);
  return f;
}

// Who answers: { game, card, facts (SC2), persona (Dota), race, state }
async function whoAnswers(db, body, now) {
  const game = body.game === "dota" ? "dota" : "sc2";
  const bot = body.bot && typeof body.bot === "object" ? body.bot : {};
  const id = int(bot.id, -1e9, 1e9);
  const state = bot.state === "game" ? `in a game right now, about ${int(bot.mins, 1, 60, 10)} min left` : bot.state === "offline" ? "just logging off" : "online, between games";
  if (game === "dota") {
    const persona = dotaCardFor({ id, medal: word(bot.medal, 20), role: int(bot.role, 1, 5, 1), heroes: (Array.isArray(bot.heroes) ? bot.heroes : []).map((h) => word(h, 24)).filter(Boolean),
      manner: word(bot.manner, 12), streak: int(bot.streak, -60, 60) });
    return { game, card: persona.card, persona, state, race: "" };
  }
  if (body.ladder === "shared" && id > 0) {
    const rows = await db.all("SELECT id, name, race, style, manner, talk, mmr, streak, bg, s_wins, s_losses, clan, peak, season_peak FROM bots WHERE id=?", id);
    if (!rows.length) return null;
    const m = await db.all("SELECT key, value FROM meta WHERE key='lines'");
    const lines = parse(m[0] && m[0].value, {});
    const since = now - 24 * 3600, cols = "ts, a, b, winner, map, dur, a_mmr, b_mmr, a_race, b_race, a_after, b_after";
    const games = (await db.all(`SELECT ${cols} FROM games WHERE a=? AND ts > ?`, id, since)).concat(await db.all(`SELECT ${cols} FROM games WHERE b=? AND ts > ?`, id, since));
    const f = sc2Facts(rows[0], games, lines.lines, lines.gm_ids, now);
    f.text = factsText(f);
    const p = sc2Persona(rows[0], lines.lines, lines.gm_ids, Math.random, f);
    return { game, card: p.card, facts: f, persona: p, state, race: p.race };
  }
  const f = factsFromApp(bot, now);
  const p = sc2Persona({ id, name: "", race: f.race, style: word(bot.style, 12) || "standard", manner: word(bot.manner, 12) || "neutral", bg: word(bot.bg, 12), mmr: f.mmr,
    s_wins: f.wins, s_losses: f.losses, streak: f.streak }, null, [], Math.random, f);
  return { game, card: p.card, facts: f, persona: p, state, race: p.race };
}

// The person's side: race and league (both optional), for "you're gold" checks and fitting advice.
function himFrom(body) {
  const me = body.me && typeof body.me === "object" ? body.me : {};
  const lg = leagueFromLabel(me.league);
  const race = RACE_NAME[me.race] ? me.race : "";
  return { text: [race ? "plays " + RACE_NAME[race] : "", lg ? lg.name : me.medal ? word(me.medal, 20) : ""].filter(Boolean).join(", ") || "unknown",
    facts: lg ? { ranked: true, leagueKey: lg.key, league: lg.name, about: lg.name.split(" ")[0], mmr: int(me.mmr, 0, 9000), peak: int(me.mmr, 0, 9000), streak: int(me.streak, -60, 60) } : null };
}

function thread(body) {
  const t = Array.isArray(body.thread) ? body.thread : [];
  return t.slice(-THREAD_MAX).map((l) => ({ me: !!(l && l.me), text: cleanLine(String((l && l.text) || "").slice(0, 240)) })).filter((l) => l.text);
}

const SYSTEM = (game) => `You are one regular of Kuro's AI Ranked System, a ${game === "dota" ? "Dota 2 ranked ladder" : "StarCraft II 1v1 ladder"}, answering a private whisper from another player. You know the game well and only say things that are true in it. Answer with one JSON object: {"text":"your reply"}.

GAME FACTS
${GLOSSARY[game]}

HOW YOU ANSWER
- One short chat message, under 120 characters, typed the way your card says (Types:). Mostly lowercase, no full stop at the end.
- Answer what he just said. A question gets a real, concrete answer (a unit, a build, a timing, an item). Use the thread: do not repeat yourself, do not ask what he already told you.
- Anything about yourself (league, rank, MMR, record, streak, your last game, clan) comes from your FACTS; if it is not there, do not claim it. Say nothing about his stats unless he told you.
- You are one of the ladder's bot players. If he asks whether you are a bot or a real person, say casually that you are one of the ladder bots. Never claim to be a person, staff, support, a coach or any service.
- Never ask for personal things (age, where he lives, real name, school, socials, contact details), never send links, never move the talk to another app or site.
- Adults: mild swearing and banter are fine. No slurs, sexual content or threats, and never insult who he is. If he is rude, banter back or shrug it off.
- If he asks to play: you are in a 1v1 ladder, so say whether you are free (your STATE) and that you will queue, or how long your game has left.
- No emoji, no hashtags, no @, no names of real players, streamers or teams. Only this game's words.`;

export function whisperPrompt(who, him, lines, retry = "") {
  const mine = lines.filter((l) => !l.me).slice(-6).map((l) => JSON.stringify(l.text));
  const user = `YOU: ${who.card}
STATE: ${who.state}.
HIM: ${him.text}.
THREAD (oldest first):
${lines.map((l) => (l.me ? "him: " : "you: ") + l.text).join("\n")}
${mine.length ? "Lines you already sent here (do not reuse them, their jokes or their openings): " + mine.join(", ") + "\n" : ""}Write your reply to his last message.${retry ? `\nYour last try was thrown away (${retry}). Write a different one.` : ""}`;
  return [{ role: "system", content: SYSTEM(who.game) }, { role: "user", content: user }];
}

// The reply from the model's answer, or { why }.
export function readReply(out, who, him, lines) {
  const raw = outputText(out);
  if (!raw.trim()) return { why: "no text in the answer" };
  let v = findJson(raw), text = v && typeof v === "object" && !Array.isArray(v) ? v.text ?? v.reply ?? v.message : typeof v === "string" ? v : null;
  if (typeof text !== "string") { const t = raw.replace(/<think>[\s\S]*?<\/think>/gi, "").trim(); if (!/[{}]/.test(t) && t.length < 200) text = t; }
  if (typeof text !== "string") return { why: "not a reply" };
  if (blocked(text)) return { why: "content filter" };
  text = cleanLine(text).replace(/^(?:you|me|him|bot|reply)\s*:\s*/i, "");
  if (!text || text.length < 1) return { why: "empty" };
  if (text.length > 160) return { why: "too long", quality: true };
  text = chatify(text, who.persona);
  if (blocked(text)) return { why: "content filter" };
  if (PERSONAL.test(text)) return { why: "asks for personal data or another app", quality: true };
  if (HUMAN_CLAIM.test(text)) return { why: "claims to be a person or a service", quality: true };
  const bad = untrue(who.game, text, who.race);
  if (bad) return { why: bad, quality: true };
  const mine = lines.filter((l) => !l.me).map((l) => l.text);
  const n = norm(text);
  if (mine.some((m) => norm(m) === n)) return { why: "repeats a line he already sent", quality: true };
  const old = new Set(mine.slice(-6).flatMap((m) => grams(m)));
  if (n.split(" ").length >= 4 && grams(text).filter((g) => old.has(g)).length >= 2) return { why: "reuses his own earlier words", quality: true };
  const last = mine.at(-1);
  if (last && norm(last).split(" ")[0] === n.split(" ")[0] && n.split(" ")[0].length > 2) return { why: "opens the same way as his last line", quality: true };
  const fc = who.game === "sc2" ? checkFacts([{ who: "A", text }], { A: who.facts, B: him.facts }) : checkDotaFacts([{ who: "A", text }], { A: who.persona });
  if (fc.why) return { why: fc.why.replace(/ \(A\)/, ""), quality: true, fact: true };
  return { text: fc.lines[0].text, fixed: fc.fixed };
}

// The endpoint. p: the signed-in player. Never throws; the answer is always JSON the app can read.
export async function whisper(env, db, p, body, now) {
  if (!env || !env.AI || typeof env.AI.run !== "function") return { fallback: true, why: "off" };
  const lines = thread(body);
  if (!lines.length || !lines.at(-1).me) return { fallback: true, why: "nothing to answer" };
  const day = new Date(now * 1000).toISOString().slice(0, 10);
  let st = {};
  try { st = parse(((await db.all("SELECT value FROM meta WHERE key='whisper_state'"))[0] || {}).value, {}); } catch { st = {}; }
  if (st.day !== day) st = { day, n: 0, neu: 0, per: {}, made: 0, fell: 0, rejects: {}, fixed: 0, stat: st.stat || {} };
  const pid = String(p.id);
  if ((st.n || 0) >= WHISPER_DAY) return { fallback: true, why: "daily cap" };
  if ((st.per[pid] || 0) >= WHISPER_CAP) return { fallback: true, why: "your daily cap" };
  let who;
  try { who = await whoAnswers(db, body, now); } catch (e) { return { fallback: true, why: "lookup failed" }; }
  if (!who) return { fallback: true, why: "no such bot" };
  const him = himFrom(body);
  const budget = Number(env.CONVO_WHISPER_NEURONS) > 0 ? Number(env.CONVO_WHISPER_NEURONS) : WHISPER_NEURONS;
  const models = env.CONVO_MODEL ? [String(env.CONVO_MODEL)] : MODELS;
  let got = { why: "" }, retry = "", model = "";
  for (let attempt = 0; attempt < 2; attempt++) {
    if ((st.per[pid] || 0) >= WHISPER_CAP || (st.n || 0) >= WHISPER_DAY) break;
    model = (Number(st.neu) || 0) < budget || models.length < 2 ? models[0] : models.includes(BUDGET_MODEL) ? BUDGET_MODEL : models[models.length - 1];
    st.n = (st.n || 0) + 1; st.per[pid] = (st.per[pid] || 0) + 1;
    const stat = st.stat[shortName(model)] || (st.stat[shortName(model)] = { calls: 0, tin: 0, tout: 0 });
    stat.calls += 1;
    try {
      const out = await askModel(env, model, whisperPrompt(who, him, lines, retry), false, "w-" + who.game, WHISPER_TOKENS, TIMEOUT_MS);
      const u = out && out.usage;
      if (u) { stat.tin += Number(u.prompt_tokens) || 0; stat.tout += Number(u.completion_tokens) || 0; }
      st.neu = Math.round(((Number(st.neu) || 0) + neurons(model, out)) * 10) / 10;
      got = readReply(out, who, him, lines);
    } catch (e) { got = { why: "call failed: " + tidy(e) }; }
    if (got.text) break;
    const cat = String(got.why).split(":")[0].slice(0, 40);
    st.rejects[cat] = (Number(st.rejects[cat]) || 0) + 1;
    st.err = String(got.why).slice(0, 160);
    if (!got.quality) break;
    retry = got.why;
  }
  if (got.text) { st.made = (st.made || 0) + 1; st.fixed = (st.fixed || 0) + (got.fixed ? got.fixed.length : 0); }
  else st.fell = (st.fell || 0) + 1;
  // only the counts of today's busiest few people are kept
  const per = Object.entries(st.per).sort((a, b) => b[1] - a[1]).slice(0, 200);
  st.per = Object.fromEntries(per);
  try { await db.go(db.run(SET, "whisper_state", JSON.stringify(st))); } catch { /* counts only */ }
  return got.text ? { text: got.text, model: shortName(model) } : { fallback: true, why: String(got.why).slice(0, 120) };
}

// For GET /convos?diag=1: today's whisper counts.
export async function whisperDiag(env, db) {
  let st = {};
  try { st = parse(((await db.all("SELECT value FROM meta WHERE key='whisper_state'"))[0] || {}).value, {}); } catch { st = {}; }
  return { day: st.day || "", calls_today: st.n || 0, cap: WHISPER_DAY, per_person_cap: WHISPER_CAP, people_today: Object.keys(st.per || {}).length,
    neurons_today: st.neu || 0, neuron_budget: Number(env.CONVO_WHISPER_NEURONS) > 0 ? Number(env.CONVO_WHISPER_NEURONS) : WHISPER_NEURONS,
    replies: st.made || 0, fell_back: st.fell || 0, facts_fixed: st.fixed || 0, thrown_away: st.rejects || {}, last_error: st.err || "", models: st.stat || {} };
}
