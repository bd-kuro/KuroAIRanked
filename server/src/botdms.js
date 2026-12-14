// Bots whispering a person first (13 Dec 2026): a bot he just beat or lost to says gg, is salty or asks for a rematch;
// a clan mate or a recent opponent notices a promotion or a win streak; a player of the org whose scouts are watching
// him (the app's orgs, sent along with /ping) tells him; a bot on his friends list checks in after a day or more away.
//
// Every trigger is a real event the service can see or check: a ranked game it rated (/result), his league and streak
// after it, the gap since his last /ping, a ranked game in the last 3 days for an org's interest. Nothing is made up
// to have something to say.
//
// Flow: the trigger writes a row in bot_dms with no text (and only when the caps allow it); the cron writes the text
// (the model, checked like a whisper reply: content filter, game words, the bot's facts, no personal-data asks, no
// links, never claiming to be a person or staff, no line the person already got), or a written line filled with the
// real numbers when the model is off, over its small budget, or keeps failing the checks; /ping hands the text to the
// app (only to apps that ask with dms:1, never while he is in a game, at most two at a time).
//
// Caps: DM_DAY_CAP a person per 24 hours, one per DM_GAMES_PER ranked games for the game ones, one a day each for
// check-ins and org messages, one waiting at a time. Model: DM_CALLS_DAY / DM_CALLS_PERSON calls a UTC day and an
// estimated neuron budget (DM_NEURONS, Worker variable CONVO_DM_NEURONS) of its own, apart from the general chat's
// and the whisper replies'. Counts live in meta key dm_state; rows older than 14 days are pruned by the nightly job.
import { MODELS, blocked, cleanLine, chatify, outputText, findJson, askModel, neurons, shortName, tidy } from "./convos.js";
import { GLOSSARY, untrue } from "./convowords.js";
import { sc2Persona, leagueOf, RACE_NAME } from "./convotopics.js";
import { sc2Facts, factsText, checkFacts, mapName } from "./convofacts.js";
import { PERSONAL, HUMAN_CLAIM, readReply } from "./whispers.js";

export const DM_SCHEMA = [
  // pid: the player; bot: the bot who writes; text NULL = not written yet; sent: when /ping handed it over (0 = not yet,
  // -1 = went stale before he could get it, -2 = nothing left to say that he had not already been told)
  `CREATE TABLE IF NOT EXISTS bot_dms (id INTEGER PRIMARY KEY AUTOINCREMENT, pid INTEGER, bot INTEGER, kind TEXT, ctx TEXT DEFAULT '{}',
    text TEXT, model TEXT DEFAULT '', created REAL, due REAL, sent REAL DEFAULT 0)`,
  "CREATE INDEX IF NOT EXISTS bot_dms_pid ON bot_dms(pid, id)",
];
export const DM_KINDS = ["postgame", "promo", "streak", "scout", "trial", "checkin"];
export const GAME_KINDS = ["postgame", "promo", "streak"];
export const DM_DAY_CAP = 8;             // whispers a person gets from bots on their own, per 24 hours
export const DM_GAMES_PER = 2;           // ranked games between two that come from games
export const DM_STALE = 3 * 3600;        // not handed over by then: dropped ("gg" a day later reads wrong)
export const DM_CALLS_DAY = 120;         // model calls a UTC day, everyone together
export const DM_CALLS_PERSON = 16;       // ... per person (two tries for each of DM_DAY_CAP)
export const DM_NEURONS = 2000;          // estimated neurons a day; past it the written lines answer
export const DM_TOKENS = 120;
export const DM_PER_TICK = 4;            // written per cron minute
export const DM_PER_PING = 2;
export const KEEP_DAYS = 14;
export const STREAKS = [3, 5, 7, 10, 15, 20];
// how often an event turns into a whisper (the caps come on top); DM_CHANCE (a Worker variable) overrides it in tests
export const CHANCE = { postgame: 0.4, promo: 0.9, streak: 0.7, scout: 1, trial: 1, checkin: 0.8 };
const TIMEOUT_MS = 12000;
const SET = "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=?2";
const parse = (s, d) => { try { const v = JSON.parse(s); return v && typeof v === "object" ? v : d; } catch { return d; } };
const norm = (t) => String(t || "").toLowerCase().replace(/[^a-z0-9+ ]+/g, " ").replace(/\s+/g, " ").trim();
const int = (x, lo, hi, d = 0) => { const v = Math.round(Number(x)); return Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : d; };
// an org name from the app: letters, digits, spaces and a few marks, nothing that can be a link or a handle
export const cleanOrg = (s) => String(s || "").replace(/https?:\S*|www\.\S*|@\S*/gi, "").replace(/[^A-Za-z0-9 '&.\-]/g, "").replace(/\s+/g, " ").trim().slice(0, 28);
const cleanNote = (s) => String(s || "").replace(/https?:\S*|www\.\S*|@\S*/gi, "").replace(/[^A-Za-z0-9 ,;:%+().'#\-–−]/g, "").replace(/\s+/g, " ").trim().slice(0, 200);
const chance = (env, kind) => (env && env.DM_CHANCE !== undefined && env.DM_CHANCE !== "" ? Number(env.DM_CHANCE) : CHANCE[kind] ?? 0);

// ------------------------------------------------------------------ written lines (the model is off or over budget)
// {x} is a real number or name from the event; a line with something unknown is skipped.
export const TEMPLATES = {
  postgame_won: ["gg", "gg wp, that was a fun one", "ggs, you almost had me there", "gg. {map} was close", "gg, {mins} min of sweating"],    // the bot won
  postgame_lost: ["gg, you got me on {map}", "gg wp. rematch sometime?", "ok that one hurt. gg", "gg, i want that one back", "how did i lose that. gg",
    "gg. queue me again later, i need revenge"],
  postgame_lost_salty: ["gg i guess. that was so dumb", "lmao gg, i threw that so hard", "{map} is cursed. rematch?", "gg. i hate this game sometimes",
    "ok gg, but i'm getting that back"],
  promo: ["saw you hit {league}, grats", "{league} now? nice climb", "grats on {league}", "{league}, nice. told you you'd get there"],
  promo_clan: ["[{tag}] has a {league} now, grats", "grats on {league}, clan's proud lol", "{league}?? carrying the clan now"],
  placed: ["placed {league}, not bad at all", "{league} after placements, nice start"],
  streak: ["{streak} in a row?? save some for the rest of us", "{streak} straight wins, who are you", "{streak} game streak, nice", "{streak} in a row, don't stop now"],
  streak_clan: ["{streak} in a row, [{tag}] is eating tonight", "{streak} straight, clan chat is talking about you"],
  scout: ["heard the {org} scouts are watching your games. they're legit", "{org} keeps bringing you up lol. keep playing like that",
    "you're on the {org} radar btw. heard it in our practice chat"],
  trial: ["saw {org} offered you a trial. take it, it's a good spot", "{org} trial? gl, just play your games", "you got the {org} trial? nice, see you in practice"],
  checkin: ["yo, haven't seen you on in a while", "you alive? ladder's been weird without you", "back? been a minute", "yo, been {days} days. queueing tonight?"],
};

export function templateLine(kind, ctx, used, rand = Math.random) {
  const key = kind === "postgame" ? (ctx.won ? (ctx.salty ? "postgame_lost_salty" : "postgame_lost") : "postgame_won")
    : kind === "promo" ? (ctx.placed ? "placed" : ctx.tag ? "promo_clan" : "promo") : kind === "streak" ? (ctx.tag ? "streak_clan" : "streak") : kind;
  const vals = { map: ctx.map || "", mins: ctx.mins || "", league: ctx.league || "", tag: ctx.tag || "", streak: ctx.streak || "", org: ctx.org || "",
    days: ctx.days >= 2 ? ctx.days : "" };
  const out = [];
  for (const t of [...(TEMPLATES[key] || []), ...(key !== kind ? TEMPLATES[kind] || [] : [])]) {
    let ok = true;
    const line = t.replace(/\{(\w+)\}/g, (_, k) => { const v = vals[k]; if (v === "" || v === undefined || v === null) ok = false; return String(v); });
    if (ok && !used.has(norm(line))) out.push(line);
  }
  return out.length ? out[Math.floor(rand() * out.length)] : "";
}

// ------------------------------------------------------------------ the caps
// "" when a whisper of this kind may be started now, else why not.
export async function gate(db, pid, kind, now) {
  const [open, day, same] = await db.batch([
    db.run("SELECT COUNT(*) AS n FROM bot_dms WHERE pid=?1 AND sent=0 AND created > ?2", pid, now - DM_STALE),
    db.run("SELECT COUNT(*) AS n, MAX(created) AS last FROM bot_dms WHERE pid=?1 AND created > ?2 AND sent >= 0", pid, now - 86400),
    db.run("SELECT COUNT(*) AS n FROM bot_dms WHERE pid=?1 AND kind=?2 AND created > ?3 AND sent >= 0", pid, kind, now - 86400),
  ]);
  if (open.results[0].n > 0) return "one is waiting";
  if (day.results[0].n >= DM_DAY_CAP) return "daily cap";
  if (!GAME_KINDS.includes(kind)) return same.results[0].n >= 1 ? "one a day" : "";
  const lastAny = (await db.all("SELECT MAX(created) AS last FROM bot_dms WHERE pid=?1 AND sent >= 0", pid))[0];
  const since = Math.max(Number(lastAny && lastAny.last) || 0, now - 86400);
  const g = (await db.all("SELECT COUNT(*) AS n FROM games WHERE a=?1 AND ts > ?2", -pid, since))[0];
  return (Number(g && g.n) || 0) >= DM_GAMES_PER ? "" : "too soon after the last";
}

async function insert(db, pid, bot, kind, ctx, now, due) {
  await db.go(db.run("INSERT INTO bot_dms (pid, bot, kind, ctx, text, created, due, sent) VALUES (?1, ?2, ?3, ?4, NULL, ?5, ?6, 0)",
    pid, bot, kind, JSON.stringify(ctx), now, due));
}

const linesOf = async (db) => parse(((await db.all("SELECT value FROM meta WHERE key='lines'"))[0] || {}).value, {});

// A bot of his clan who has played in the last two days, or null; and the clan's tag. The clan tables may not exist yet.
async function clanMate(db, pid, now, not, rand) {
  try {
    const rows = await db.all(`SELECT m.who AS id, c.tag FROM clan_members m JOIN clans c ON c.id=m.clan_id JOIN bots b ON b.id=m.who
        WHERE m.clan_id=(SELECT clan_id FROM clan_members WHERE who=?1) AND m.who > 0 AND m.who != ?2 AND b.state=0 AND b.last_played > ?3 LIMIT 30`,
      -pid, not, now - 2 * 86400);
    return rows.length ? rows[Math.floor(rand() * rows.length)] : null;
  } catch { return null; }
}

// ------------------------------------------------------------------ triggers
// After a ranked game against a bot was rated (/result). ev: { pid, bot (row after the game), won, map, dur, before, after,
// placementDone, ranked, streak, lastOpps }. Returns the kind started, or why not. Never throws.
export async function dmAfterGame(env, db, ev, now, rand = Math.random) {
  try {
    const lines = (await linesOf(db)).lines;
    const was = leagueOf(ev.before, lines, false), is = leagueOf(ev.after, lines, false);
    let kind = "postgame";
    if (ev.placementDone && ev.ranked) kind = "promo";
    else if (ev.ranked && ev.won && is.rank > was.rank) kind = "promo";
    else if (ev.won && STREAKS.includes(ev.streak)) kind = "streak";
    if (rand() >= chance(env, kind)) return "not this time";
    const why = await gate(db, ev.pid, kind, now);
    if (why) return why;
    const mins = Math.max(1, Math.round((Number(ev.dur) || 0) / 60));
    let bot = ev.bot.id, ctx = { won: !!ev.won, map: mapName(ev.map || "") || "", mins, opp: true };
    if (kind === "postgame") {
      ctx.salty = /toxic|salty|tilted/.test(String(ev.bot.manner || "")) && ev.won;
      ctx.bot_mmr_delta = Math.round((Number(ev.botAfter) || 0) - (Number(ev.botBefore) || 0));
    } else {
      // a clan mate notices; else someone he played lately; else the bot of this game
      const mate = await clanMate(db, ev.pid, now, -1, rand);
      const recent = (ev.lastOpps || []).map(Number).filter((x) => x > 0 && x !== ev.bot.id);
      if (mate) { bot = mate.id; ctx = { tag: String(mate.tag || "").slice(0, 5), opp: false }; }
      else if (recent.length) {
        const rows = await db.all(`SELECT id FROM bots WHERE state=0 AND id IN (${recent.slice(-6).map(() => "?").join(",")})`, ...recent.slice(-6));
        if (rows.length) { bot = rows[Math.floor(rand() * rows.length)].id; ctx = { opp: false, played: true }; }
      }
      if (kind === "promo") { ctx.league = is.name.split(" ")[0]; ctx.placed = !!ev.placementDone; }
      else ctx.streak = ev.streak;
    }
    await insert(db, ev.pid, bot, kind, ctx, now, now + 20 + rand() * 70);
    return kind;
  } catch (e) { return "failed: " + tidy(e); }
}

// From /ping: a friend bot checking in after a day or more away (the gap is the service's own last_seen), and the
// org messages the app sends (its orgs live on the PC; the service checks the bot is real and that he really played
// ranked in the last 3 days). Returns what was started. Never throws.
export async function dmFromPing(env, db, p, body, now, rand = Math.random) {
  const out = [];
  try {
    const away = now - (Number(p.last_seen) || 0);
    const friends = (Array.isArray(body.dm_friends) ? body.dm_friends : []).map((x) => int(x, 0, 1e9)).filter((x) => x > 0).slice(0, 40);
    if (Number(p.last_seen) > 0 && away >= 86400 && friends.length && rand() < chance(env, "checkin") && !(await gate(db, p.id, "checkin", now))) {
      const rows = await db.all(`SELECT id FROM bots WHERE state=0 AND id IN (${friends.map(() => "?").join(",")})`, ...friends);
      if (rows.length) {
        await insert(db, p.id, rows[Math.floor(rand() * rows.length)].id, "checkin", { days: Math.floor(away / 86400) }, now, now + 40 + rand() * 140);
        out.push("checkin");
      }
    }
    for (const e of (Array.isArray(body.dm_events) ? body.dm_events : []).slice(0, 3)) {
      if (!e || typeof e !== "object" || !["scout", "trial"].includes(e.kind)) continue;
      const org = cleanOrg(e.org), bot = int(e.bot, 0, 1e9);
      if (!org || !bot) continue;
      const played = await db.all("SELECT 1 AS x FROM games WHERE a=?1 AND ts > ?2 LIMIT 1", -p.id, now - 3 * 86400);
      if (!played.length) continue;
      const b = await db.all("SELECT id FROM bots WHERE id=?1 AND state=0", bot);
      if (!b.length || rand() >= chance(env, e.kind) || (await gate(db, p.id, e.kind, now))) continue;
      await insert(db, p.id, bot, e.kind, { org, note: cleanNote(e.note), squad: e.squad === "main" ? "main" : "academy" }, now, now + 30 + rand() * 120);
      out.push(e.kind);
    }
  } catch (e) { out.push("failed: " + tidy(e)); }
  return out;
}

// ------------------------------------------------------------------ writing them
const DM_SYSTEM = `You are one regular of Kuro's AI Ranked System, a StarCraft II 1v1 ladder, sending another player a private whisper first, because of something that really just happened (EVENT). You know the game well and only say things that are true in it. Answer with one JSON object: {"text":"your whisper"}.

GAME FACTS
${GLOSSARY.sc2}

HOW YOU WRITE
- One short chat message, under 110 characters, typed the way your card says (Types:). Mostly lowercase, no full stop at the end.
- It is about the EVENT and nothing else: a gg, some salt or a rematch ask after a game; noticing a promotion or a streak; checking in on a friend; mentioning your org's interest in him as a player of that org (you are a player, not staff: promise nothing).
- Anything about yourself (league, MMR, record, streak, your last game, clan) comes from your FACTS; numbers about him only from the EVENT.
- You are one of the ladder's bot players. Never claim to be a person, staff, support, a coach, an admin or any service.
- Never ask for personal things (age, where he lives, real name, school, socials, contact details), never send links, never move the talk to another app or site.
- Adults: mild swearing and banter are fine. No slurs, sexual content or threats, and never insult who he is.
- No emoji, no hashtags, no @, no names of real players, streamers or teams. Only this game's words.`;

function eventText(row, ctx, botFacts) {
  if (row.kind === "postgame") {
    return ctx.won ? `you just LOST a ranked game to him on ${ctx.map || "this map"} (${ctx.mins} min).${ctx.salty ? " You are a salty loser: banter, a bit of salt, or demand a rematch." : " Say gg, ask for a rematch, or admit what went wrong."}`
      : `you just BEAT him in a ranked game on ${ctx.map || "this map"} (${ctx.mins} min). Say gg, be a good winner or tease him a little.`;
  }
  if (row.kind === "promo") return `he was just ${ctx.placed ? "placed" : "promoted"} into ${ctx.league}${ctx.tag ? ` and he is in your clan [${ctx.tag}]` : ctx.played ? "; you played him recently" : ""}. Congratulate or banter.`;
  if (row.kind === "streak") return `he just won ${ctx.streak} ranked games in a row${ctx.tag ? ` and he is in your clan [${ctx.tag}]` : ctx.played ? "; you played him recently" : ""}.`;
  if (row.kind === "scout") return `you play for the org ${ctx.org}. Its scouts have been watching his games (${ctx.note || "a good climb"}). Tell him casually.`;
  if (row.kind === "trial") return `you play for the org ${ctx.org}. It just offered him a 5-day ${ctx.squad === "main" ? "place on the main roster" : "academy trial"} (${ctx.note || "his results"}). Encourage him casually.`;
  return `he is on your friends list and has not been on the ladder for ${ctx.days || 1} day${ctx.days > 1 ? "s" : ""}. Check in casually.`;
}

function dmPrompt(who, him, row, ctx, mine, retry = "") {
  const user = `YOU: ${who.card}
HIM: ${him.text}.
EVENT: ${eventText(row, ctx, who.facts)}
${mine.length ? "Lines he already got from bots (do not reuse them, their jokes or their openings): " + mine.slice(-8).map((t) => JSON.stringify(t)).join(", ") + "\n" : ""}Write your whisper.${retry ? `\nYour last try was thrown away (${retry}). Write a different one.` : ""}`;
  return [{ role: "system", content: DM_SYSTEM }, { role: "user", content: user }];
}

async function readState(db, day) {
  let st = {};
  try { st = parse(((await db.all("SELECT value FROM meta WHERE key='dm_state'"))[0] || {}).value, {}); } catch { st = {}; }
  if (st.day !== day) st = { day, calls: 0, neu: 0, per: {}, model: 0, written: 0, dropped: 0, rejects: {}, stat: st.stat || {}, err: st.err || "" };
  return st;
}

// The text of one waiting row: the model's (checked), else a written line. Returns { text, model } or { text: "" }.
async function writeOne(env, db, row, now, st, rand) {
  const ctx = parse(row.ctx, {});
  const used = new Set((await db.all("SELECT text FROM bot_dms WHERE pid=?1 AND text IS NOT NULL AND text != '' ORDER BY id DESC LIMIT 60", row.pid)).map((r) => norm(r.text)));
  const fallback = () => ({ text: templateLine(row.kind, ctx, used, rand), model: "" });
  const budget = Number(env.CONVO_DM_NEURONS) > 0 ? Number(env.CONVO_DM_NEURONS) : DM_NEURONS;
  const pid = String(row.pid);
  if (!env.AI || typeof env.AI.run !== "function" || (Number(st.neu) || 0) >= budget || (st.calls || 0) >= DM_CALLS_DAY) return fallback();
  const [brows, prows] = await db.batch([
    db.run("SELECT id, name, race, style, manner, talk, mmr, streak, bg, s_wins, s_losses, clan, peak, season_peak FROM bots WHERE id=?1", row.bot),
    db.run("SELECT id, race, mmr, peak, season_peak, s_wins, s_losses, streak FROM players WHERE id=?1", row.pid),
  ]);
  if (!brows.results.length || !prows.results.length) return fallback();
  const lines = await linesOf(db);
  const since = now - 24 * 3600, cols = "ts, a, b, winner, map, dur, a_mmr, b_mmr, a_race, b_race, a_after, b_after";
  const gamesOf = async (id) => (await db.all(`SELECT ${cols} FROM games WHERE a=?1 AND ts > ?2`, id, since)).concat(await db.all(`SELECT ${cols} FROM games WHERE b=?1 AND ts > ?2`, id, since));
  const bf = sc2Facts(brows.results[0], await gamesOf(row.bot), lines.lines, lines.gm_ids, now);
  bf.text = factsText(bf);
  const persona = sc2Persona(brows.results[0], lines.lines, lines.gm_ids, rand, bf);
  const pr = { ...prows.results[0], id: -row.pid };
  const hf = sc2Facts(pr, await gamesOf(-row.pid), lines.lines, [], now);
  const who = { game: "sc2", card: persona.card, facts: bf, persona, race: persona.race };
  const him = { text: [RACE_NAME[pr.race] ? "plays " + RACE_NAME[pr.race] : "", hf.ranked ? hf.league : "in placements"].filter(Boolean).join(", "), facts: hf.ranked ? hf : null };
  // the thread with this bot so far, as the service knows it (its own earlier whispers to him), for the repeat checks
  const mineSame = (await db.all("SELECT text FROM bot_dms WHERE pid=?1 AND bot=?2 AND text IS NOT NULL AND text != '' ORDER BY id DESC LIMIT 6", row.pid, row.bot)).map((r) => r.text).reverse();
  const allMine = (await db.all("SELECT text FROM bot_dms WHERE pid=?1 AND text IS NOT NULL AND text != '' ORDER BY id DESC LIMIT 8", row.pid)).map((r) => r.text).reverse();
  let retry = "";
  for (let attempt = 0; attempt < 2; attempt++) {
    if ((st.per[pid] || 0) >= DM_CALLS_PERSON || (st.calls || 0) >= DM_CALLS_DAY || (Number(st.neu) || 0) >= budget) break;
    const model = env.CONVO_MODEL ? String(env.CONVO_MODEL) : MODELS[0];
    st.calls = (st.calls || 0) + 1; st.per[pid] = (st.per[pid] || 0) + 1;
    const stat = st.stat[shortName(model)] || (st.stat[shortName(model)] = { calls: 0, tin: 0, tout: 0 });
    stat.calls += 1;
    let got;
    try {
      const out = await askModel(env, model, dmPrompt(who, him, row, ctx, allMine, retry), false, "dm-sc2", DM_TOKENS, TIMEOUT_MS);
      const u = out && out.usage;
      if (u) { stat.tin += Number(u.prompt_tokens) || 0; stat.tout += Number(u.completion_tokens) || 0; }
      st.neu = Math.round(((Number(st.neu) || 0) + neurons(model, out)) * 10) / 10;
      // readReply needs a last line from him; the checks only look at the bot's own lines
      got = readReply(out, who, him, [...mineSame.map((t) => ({ me: false, text: t })), { me: true, text: "." }]);
      if (got.text && used.has(norm(got.text))) got = { why: "he already got that line", quality: true };
      if (got.text && got.text.length > 130) got = { why: "too long", quality: true };
    } catch (e) { got = { why: "call failed: " + tidy(e) }; }
    if (got.text) { st.model = (st.model || 0) + 1; return { text: got.text, model: shortName(model) }; }
    const cat = String(got.why).split(":")[0].slice(0, 40);
    st.rejects[cat] = (Number(st.rejects[cat]) || 0) + 1;
    st.err = String(got.why).slice(0, 160);
    if (!got.quality) break;
    retry = got.why;
  }
  return fallback();
}

// Lines the service itself never sends, whoever wrote them (the written ones are checked too, as a guard).
export function dmSafe(text) {
  return !!text && !blocked(text) && !PERSONAL.test(text) && !HUMAN_CLAIM.test(text) && !/https?:|www\.|@\w/i.test(text) && !untrue("sc2", text, "");
}

// The cron: write the waiting rows. Never throws (a database without the table just does nothing).
export async function dmTick(env, now, db, rand = Math.random) {
  try {
    const rows = await db.all("SELECT * FROM bot_dms WHERE text IS NULL AND sent=0 AND created > ?1 ORDER BY id LIMIT ?2", now - DM_STALE, DM_PER_TICK);
    if (!rows.length) return { wrote: 0 };
    const st = await readState(db, new Date(now * 1000).toISOString().slice(0, 10));
    let wrote = 0;
    for (const row of rows) {
      let r = await writeOne(env, db, row, now, st, rand);
      if (r.text && !dmSafe(r.text)) { st.rejects.unsafe = (st.rejects.unsafe || 0) + 1; r = { text: "", model: "" }; }
      if (r.text && !r.model) st.written = (st.written || 0) + 1;
      if (!r.text) st.dropped = (st.dropped || 0) + 1;
      await db.go(db.run("UPDATE bot_dms SET text=?1, model=?2, sent=CASE WHEN ?1='' THEN -2 ELSE sent END WHERE id=?3", r.text || "", r.model || "", row.id));
      wrote += 1;
    }
    st.per = Object.fromEntries(Object.entries(st.per).sort((a, b) => b[1] - a[1]).slice(0, 200));
    await db.go(db.run(SET, "dm_state", JSON.stringify(st)));
    return { wrote };
  } catch (e) { return { wrote: 0, error: tidy(e) }; }
}

// /ping with dms:1: what is ready for him, never while he is in a game. Rows the cron has not reached in two minutes
// get a written line here. Returns [{ id, bot, name, kind, text, ts }]. Never throws.
export async function dmDeliver(env, db, p, body, now, busy, rand = Math.random) {
  try {
    await db.go(db.run("UPDATE bot_dms SET sent=-1 WHERE pid=?1 AND sent=0 AND created <= ?2", p.id, now - DM_STALE));
    if (busy) return [];
    const late = await db.all("SELECT * FROM bot_dms WHERE pid=?1 AND sent=0 AND text IS NULL AND created < ?2 ORDER BY id LIMIT 2", p.id, now - 120);
    for (const row of late) {
      const used = new Set((await db.all("SELECT text FROM bot_dms WHERE pid=?1 AND text IS NOT NULL AND text != '' ORDER BY id DESC LIMIT 60", p.id)).map((r) => norm(r.text)));
      const t = templateLine(row.kind, parse(row.ctx, {}), used, rand);
      await db.go(db.run("UPDATE bot_dms SET text=?1, sent=CASE WHEN ?1='' THEN -2 ELSE sent END WHERE id=?2", dmSafe(t) ? t : "", row.id));
    }
    const ready = await db.all(`SELECT d.id, d.bot, d.kind, d.text, d.created, b.name FROM bot_dms d LEFT JOIN bots b ON b.id=d.bot
        WHERE d.pid=?1 AND d.sent=0 AND d.text IS NOT NULL AND d.text != '' AND d.due <= ?2 ORDER BY d.id LIMIT ?3`, p.id, now, DM_PER_PING);
    if (!ready.length) return [];
    await db.go(db.run(`UPDATE bot_dms SET sent=?1 WHERE id IN (${ready.map(() => "?").join(",")})`, now, ...ready.map((r) => r.id)));
    return ready.map((r) => ({ id: r.id, bot: r.bot, name: r.name || "", kind: r.kind, text: r.text, ts: Math.floor(r.created) }));
  } catch (e) { return []; }
}

// For GET /convos?diag=1
export async function dmDiag(env, db) {
  let st = {}, counts = [];
  try { st = parse(((await db.all("SELECT value FROM meta WHERE key='dm_state'"))[0] || {}).value, {}); } catch { st = {}; }
  try { counts = await db.all("SELECT kind, COUNT(*) AS n, SUM(sent > 0) AS sent FROM bot_dms WHERE created > ?1 GROUP BY kind", Date.now() / 1000 - 86400); } catch { counts = []; }
  return { day: st.day || "", calls_today: st.calls || 0, cap: DM_CALLS_DAY, per_person_cap: DM_CALLS_PERSON, neurons_today: st.neu || 0,
    neuron_budget: Number(env.CONVO_DM_NEURONS) > 0 ? Number(env.CONVO_DM_NEURONS) : DM_NEURONS, by_model: st.model || 0, written_lines: st.written || 0,
    dropped: st.dropped || 0, thrown_away: st.rejects || {}, last_error: st.err || "", models: st.stat || {},
    last_24h: Object.fromEntries(counts.map((c) => [c.kind, { started: c.n, sent: c.sent || 0 }])), day_cap_per_person: DM_DAY_CAP };
}
