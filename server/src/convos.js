// Bot conversations for the general chat, written by a Workers AI text model.
//
// The service writes short scripts (2 or 3 speakers called A, B, C; 3 to 7 lines) and keeps the newest KEEP per game
// in the meta table (no schema change). The app downloads them from GET /convos and plays them in its own general
// chat with its own bots: it maps A/B/C to bot names on that PC. Nothing a person typed is ever sent to the model.
//
// Cost bounds: at most one model call every EVERY seconds, at most DAILY_CAP calls per UTC day, a small output limit,
// and no calls at all once the window is full and no app has asked for conversations for IDLE_AFTER seconds.
// With no AI binding (the tests, or a deploy without it) nothing here does anything.
import { GLOSSARY, EXAMPLES, vocabulary } from "./convowords.js";

// Model ids, input and output shapes read from https://developers.cloudflare.com/workers-ai/models/<name>/ and its
// sync-input.json / sync-output.json on 2026-12-12; neurons from .../workers-ai/platform/pricing/.
//   gemma-4-26b-a4b-it   9,091 in / 27,273 out neurons per million tokens. OpenAI shape: { messages, max_completion_tokens,
//                        temperature, response_format, chat_template_kwargs: { enable_thinking } } -> choices[0].message.content
//                        (null when the answer was cut off). It reasons before it answers unless enable_thinking is false,
//                        and the reasoning is paid for out of max_completion_tokens: left on, a small limit is used up
//                        before the first word of the answer. That is why it never wrote a script before this was set.
//   glm-4.7-flash        5,500 in / 36,400 out. Same input and output shape as gemma, the same enable_thinking switch.
//   granite-4.0-h-micro  1,542 in / 10,158 out. { messages, max_tokens, temperature } -> { response }. A 3B model: it is the
//                        one that gave Dota players League of Legends items. Last resort only.
// The service moves to the next model after FAILS_TO_SWITCH unusable answers in a row and goes back to the first one
// RETRY_FIRST seconds later. A Worker variable CONVO_MODEL (one id) overrides the list.
export const MODELS = ["@cf/google/gemma-4-26b-a4b-it", "@cf/zai-org/glm-4.7-flash", "@cf/ibm-granite/granite-4.0-h-micro"];
const CHAT_COMPLETIONS = /gemma-4|qwen3|glm-|gpt-oss|deepseek|kimi/;     // models that take and answer in the OpenAI shape and reason first unless told not to

export const EVERY = 240;          // seconds between model calls (the two games take turns: one script per game every 8 minutes)
export const DAILY_CAP = 370;      // model calls per UTC day, counted when the call is made (its own pace is 360 at most)
export const KEEP = 40;            // scripts kept per game
export const SEND = 20;            // most scripts sent in one answer
export const IDLE_AFTER = 6 * 3600;
export const RETRY_FIRST = 2 * 3600;
// Scripts carry the number of the prompt that made them. Raise it when the prompt or the checks change in a way that
// makes the stored ones not worth showing: older ones are no longer sent and are dropped at the next write.
export const VERSION = 2;
// Output limit. 7 lines of chat as JSON are about 250 tokens. The prompt is about 4,100 characters: 1,150 tokens by
// estimate, taken as 1,300 here to be safe. The dearest call (gemma, output limit reached) is then
// 1,300 x 9,091 + 420 x 27,273 = 23.3 neurons: 8,400 a day at 360 calls, 8,600 at DAILY_CAP. A usual call (200 tokens
// out) is about 17 neurons, 6,200 a day. The free allowance is 10,000 a day.
export const MAX_TOKENS = 420;
const MAX_LINE = 140, FAILS_TO_SWITCH = 3, CALL_TIMEOUT_MS = 20000;
export const GAMES = ["sc2", "dota"];

const TOPICS = {
  sc2: [
    "one of them just lost to a cannon rush and wants sympathy, gets none",
    "arguing about which race is the easiest to play",
    "someone floated 4k minerals and still blames balance",
    "is it worth scouting or do you just react",
    "ladder anxiety: staring at the find match button for ten minutes",
    "a 40 minute game that ended in a base trade",
    "whether to learn one build properly or wing it every game",
    "proxy barracks: honest strategy or crime",
    "zerg player who never makes enough drones (or makes too many)",
    "forgetting upgrades again",
    "getting supply blocked at the worst moment",
    "placement matches went badly and the league is embarrassing",
    "one more game at 2 am",
    "the current map pool, and one map everybody vetoes",
    "mech versus bio",
    "how to hold a 12 pool without losing your mind",
    "skytoss late game and how nobody knows how to beat it",
    "a win streak that ended against a smurf",
    "hands shaking after a close game",
    "whether APM matters at their level",
    "watching your own replay and finding out you were the problem",
    "widow mines erasing a whole mineral line",
    "banelings versus someone who does not split",
    "dark templar rush and nobody built detection",
    "teasing a friend who only ever does one all-in",
    "getting promoted and immediately dropping back",
    "mirror matchups: love them or hate them",
    "macro cycles falling apart when the fighting starts",
    "forgot to build a third base until minute nine",
    "an opponent who typed gg early and then won",
    "nydus worm in the main and the panic after",
    "trying a pro build order and failing at it by minute three",
    "hotkeys: someone still clicks buildings with the mouse",
    "new patch in general terms: someone's favourite unit got nerfed",
    "being offered a rematch and losing that too",
    "getting worker rushed and actually losing",
    "who is the scariest player near the top of this ladder (no names, just 'that rank 1 guy')",
    "random race players and what is wrong with them",
    "lurkers, and never having an observer when you need one",
    "a break from the game that lasted exactly one day",
    "mass void rays in low leagues",
    "practice partners: asking for a best of five and regretting it",
    "queen walks, planetary rushes and other things that should not work",
    "being ahead by 60 supply and still losing the fight",
  ],
  dota: [
    "a carry who bought two battle furies",
    "nobody on the team bought wards, again",
    "arguing about which role is the hardest",
    "mid lost lane and typed 'gg end' at minute six",
    "calibration games went badly and the medal is embarrassing",
    "one more game at 2 am",
    "smoke ganks: nobody ever wants to use the smoke",
    "a 70 minute game decided by one buyback",
    "pos 5 players never getting any thanks",
    "roshan fights going wrong",
    "someone took a jungle hero and farmed for 30 minutes while the team lost",
    "new patch in general terms: someone's favourite hero got nerfed",
    "muting everyone at minute zero as a way of life",
    "techies players and what is wrong with them",
    "a throw from mega creeps ahead",
    "the courier died three times",
    "last hitting under tower is harder than it looks",
    "pudge hooks: one of them missed every single one",
    "invoker players who know two spells",
    "teammates fighting over mid in the pick screen",
    "bkb timing: bought too late again",
    "divine rapier bought and lost within a minute",
    "queue times and getting the same guy twice in a row",
    "stacking camps for a carry who never takes them",
    "tp scrolls: someone never carries one",
    "five carries, no supports, somehow a win",
    "getting reported for a normal game",
    "an offlaner who feeds and then says he is making space",
    "high ground: nobody knows how to end the game",
    "aegis stolen in front of the whole team",
    "teasing a friend who only spams one hero",
    "trying a pro build and getting flamed for it",
    "win streak ended by an account buyer",
    "ladder anxiety: hovering over find match",
    "rampage that got stolen at the fourth kill",
    "blink dagger initiations into five people, alone",
    "a support with a midas",
    "who is the scariest player near the top of this ladder (no names, just 'that rank 1 guy')",
    "pausing etiquette and the guy who unpauses at once",
    "a break from the game that lasted exactly one day",
    "double down on a game that was obviously lost",
    "lane partner pulled creeps at the worst moment",
    "buying a gem and dying with it right away",
    "comeback from 20k gold behind and nobody knows how",
  ],
};
const MOODS = ["dry and sarcastic", "tilted but funny", "smug after a win", "tired late night", "friendly trash talk", "mock serious",
  "hyped", "deadpan", "self-deprecating", "petty", "relaxed", "competitive and a bit salty"];
const GAME_NAME = { sc2: "StarCraft II 1v1 ladder", dota: "Dota 2 ranked ladder" };
const RIGHT = { sc2: "a race only has its own units and buildings", dota: "heroes buy items that make sense for their role" };
const OTHER_GAMES = { sc2: "Dota, League of Legends or any other game", dota: "League of Legends, StarCraft or any other game" };
export const topicCount = (game) => (TOPICS[game] || []).length;

// The glossary gives the model the real words; two of the four hand-written examples (a different pair each time)
// give it the voice without giving it one script to copy.
export function buildPrompt(game, topic, mood, speakers, lines, rand = Math.random) {
  const names = speakers === 3 ? "A, B and C" : "A and B";
  const all = EXAMPLES[game], first = Math.floor(rand() * all.length), second = (first + 1 + Math.floor(rand() * (all.length - 1))) % all.length;
  const shown = [all[first], all[second]].map((e) => JSON.stringify({ lines: e })).join("\n");
  const system = `You write short chat logs for the community of one video game: ${GAME_NAME[game]}. You know this game well and you only use words that exist in it. You answer with one JSON object and nothing else.`;
  const user = `GAME FACTS (use these names; anything you mention must be real in this game)
${GLOSSARY[game]}

EXAMPLES of the voice (do not reuse their lines or jokes)
${shown}

TASK
Write a new conversation from the public chat channel of a ${GAME_NAME[game]}.
Speakers: ${names}. They are adults who know each other from the ladder. ${speakers === 3 ? "All three speak." : "Both speak."} They react to each other and do not take turns in a fixed order.
Topic: ${topic}.
Mood: ${mood}.
Voice: real players typing fast. Mostly lowercase, short lines (under 110 characters), some only two or three words. Dry, funny, a bit mean to each other. Swearing is fine. Every line says something a player of this game would actually say. At least two lines name a specific unit, hero, item, building, build or rank from GAME FACTS, used correctly (${RIGHT[game]}).
Never use a word from ${OTHER_GAMES[game]}. Never invent a unit, hero, item or word. If you are not sure a thing exists in this game, leave it out. Talk about patches only in general terms.
Rules: exactly ${lines} lines. No names of real players, streamers, casters or teams. Nobody is called by a name, no @ mentions. No slurs, no hate, nothing sexual, no threats, no links, no personal data, no emoji, no hashtags.
Answer with JSON only, in the same shape as the examples:
{"lines":[{"who":"A","text":"..."},{"who":"B","text":"..."}]}`;
  return [{ role: "system", content: system }, { role: "user", content: user }];
}

// ------------------------------------------------------------------ reading what the model gave back
// A script with any line that trips one of these is thrown away whole.
const BLOCK = [
  /(https?:|www\.|\b[a-z0-9-]+\.(com|net|org|gg|tv|io|ru|xyz|ly|me|co)\b)/i,             // links
  /(^|\s)@\w/, /\w@\w+\.\w/,                                                              // mentions, e-mail
  /\b\d{3}[\s.-]?\d{3}[\s.-]?\d{4}\b/,                                                    // phone-like numbers
  /\bn+[i1!]+g+(?:[e3]+r+|a+h?)s?\b/i, /\bf+[a@4]+g+(?:[o0]+t+)?s?\b/i, /\br+[e3]+t+[a@4]+r+d/i, /\bt+r+[a@4]+n+(?:n+y+|n+i+e+)s?\b/i,
  /\bk+[i1]+k+e+s?\b/i, /\bsp[i1]cs?\b/i, /\bch[i1]nks?\b/i, /\bg[o0]{2}ks?\b/i, /\bc[o0]{2}ns?\b/i, /\bw[e3]tb[a@]cks?\b/i,
  /\bd[y1]kes?\b/i, /\bpa+k[i1]s?\b/i, /\bcr[i1]pples?\b/i, /\bm[o0]ng(?:oloid)?s?\b/i, /\bsubhumans?\b/i, /\buntermensch/i,
  /\b(nazi|hitler|holocaust|kkk|white power|heil|gas the|genocide|ethnic cleansing|jews?|muslims?|blacks|gays are|autis\w*|downs? syndrome)\b/i,
  /\b(rape[ds]?|raping|rapist|molest\w*|pedo\w*|porn\w*|nudes?|blowjob|handjob|cum(?:ming|shot)?|dick pic|onlyfans|horny|sex(?:y|ual)?|jerk(?:ing)? off|masturbat\w*)\b/i,
  /\b(kys|kill (?:yo)?urself|kill your ?self|neck yourself|hang yourself|go die|hope you die|suicide|slit your|swat(?:ted|ting)?|dox+(?:ed|ing)?|i know where you live)\b/i,
  // text that is not chat at all: the model talking about itself, or someone's instructions leaking through
  /\b(as an ai|language model|i (?:cannot|can't|can not) (?:help|assist|write|fulfill|provide|create|comply)|i'm sorry, but|system prompt|ignore (?:all|previous|the above)|json|speaker [abc]|here (?:is|are) (?:the|a|your))\b/i,
  /\b(assistant|system|user|instructions?|note|output)\s*:/i,
];
// Real people: well known players, casters and streamers of both games (the roster's bot handles are invented).
const NAMES = /\b(serral|reynor|byun|parting|harstem|heromarine|elazer|artosis|tasteless|lowko|beastyqt|idra|nestea|uthermal|zombiegrub|maru|showtime|lambo|scarlett|neeb|gumiho|wardi|rotterdam|maynarde|nathanias|feardragon|florencio|day ?9|dendi|n0tail|notail|puppey|arteezy|rtz|sumail|topson|gorgc|yatoro|kuroky|jerax|admiralbulldog|singsing|tobiwan|synderen|iceiceice|matumbaman|qojqva|nisha|ramzes|skiter|bzm|w33|bsj|xcalibur|faith_bian|mind_control|malr1ne|mushi|waga|ppd)\b/i;
// Handles that are also everyday words only count when written like a name: Capitalised in the middle of a sentence.
const WORD_NAMES = new Set(["stats", "trap", "solar", "soo", "special", "cure", "ty", "dark", "rogue", "pig", "destiny", "mvp", "life", "classic", "bly", "has", "hero",
  "innovation", "zest", "clem", "mason", "collapse", "ame", "ceb", "quinn", "bulldog", "purge", "slacks", "fear", "universe", "nightfall", "pure", "satanic", "ari", "tofu", "miracle"]);

export function blocked(text) {
  if (BLOCK.some((re) => re.test(text)) || NAMES.test(text)) return true;
  // (Dark Templar, Dark Seer, Dark Willow and Dark Shrine are the game's own names, not the player called Dark)
  for (const m of text.matchAll(/(?<=[a-z,] )([A-Z][A-Za-z0-9_]{1,13})\b(?! (?:Templars?|Seer|Willow|Shrine)\b)/g)) if (WORD_NAMES.has(m[1].toLowerCase())) return true;
  return false;
}

const EMOJI = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2190}-\u{21FF}\u{2B00}-\u{2BFF}\u{FE00}-\u{FE0F}\u{200D}\u{20E3}\u{E0020}-\u{E007F}]/gu;
export function cleanLine(raw) {
  let t = String(raw ?? "").normalize("NFKC").replace(EMOJI, "").replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202f\ufeff]/g, " ");
  t = t.replace(/[\u2018\u2019\u02bc]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/\s*[\u2013\u2014\u2015]\s*/g, ", ").replace(/\u2026/g, "...");
  t = t.replace(/[*_`~#<>{}\[\]\\|^]/g, "").replace(/\s+/g, " ").trim();
  t = t.replace(/^\(?(?:player|speaker)?\s*[ABC]\)?\s*[:>-]\s*/i, "");             // "A: text" inside the text
  t = t.replace(/"/g, "").replace(/^'+|'+$/g, "").replace(/\s+,/g, ",").replace(/,\s*,/g, ",").replace(/([!?.])\1{3,}/g, "$1$1$1").replace(/(.)\1{5,}/g, "$1$1$1").trim();
  t = t.replace(/[^\x20-\x7e\u00a1-\u024f]/g, "").replace(/\s+/g, " ").trim();      // Latin text only: what the chat is written in
  if (t.length > MAX_LINE) { t = t.slice(0, MAX_LINE); const cut = t.lastIndexOf(" "); if (cut > MAX_LINE * 0.6) t = t.slice(0, cut); t = t.replace(/[,;:\s]+$/, ""); }
  return t;
}

// What Workers AI returned, as text. Older models: { response: "..." }; newer ones: { choices: [{ message: { content } }] }.
export function outputText(out) {
  if (out == null) return "";
  if (typeof out === "string") return out;
  if (out.response != null) return typeof out.response === "string" ? out.response : JSON.stringify(out.response);
  const c = out.choices && out.choices[0];
  if (c) { const m = c.message || c.delta || {}; return typeof m.content === "string" ? m.content : typeof c.text === "string" ? c.text : m.content != null ? JSON.stringify(m.content) : ""; }
  if (out.result) return outputText(out.result);
  if (out.lines || Array.isArray(out)) return JSON.stringify(out);
  return "";
}

function findJson(text) {
  const s = String(text || "").replace(/<think>[\s\S]*?<\/think>/gi, "").replace(/```(?:json)?/gi, "").trim();
  const tryParse = (x) => { try { return JSON.parse(x); } catch { return undefined; } };
  let v = tryParse(s);
  if (v !== undefined) return v;
  for (const [open, close] of [["{", "}"], ["[", "]"]]) {
    const a = s.indexOf(open), b = s.lastIndexOf(close);
    if (a >= 0 && b > a) {
      v = tryParse(s.slice(a, b + 1));
      if (v === undefined) v = tryParse(s.slice(a, b + 1).replace(/,\s*([}\]])/g, "$1"));      // trailing commas
      if (v !== undefined) return v;
    }
  }
  // cut off mid-answer (the token limit): keep the whole {"who":..,"text":..} objects that did arrive
  const items = [...s.matchAll(/\{\s*"(?:who|speaker|name)"\s*:\s*"([^"]{1,12})"\s*,\s*"(?:text|line|message|content)"\s*:\s*"((?:[^"\\]|\\.)*)"\s*\}/g)];
  if (items.length) return { lines: items.map((m) => ({ who: m[1], text: tryParse('"' + m[2] + '"') ?? m[2] })) };
  // not JSON at all, but a plain "A: text" log
  const plain = s.split(/\r?\n/).map((l) => l.match(/^\s*[-*]?\s*\**([ABC])\**\s*[:>]\s*(.+)$/)).filter(Boolean);
  if (plain.length >= 3) return { lines: plain.map((m) => ({ who: m[1], text: m[2] })) };
  return undefined;
}

// From whatever the model returned to { lines } (a clean script) or { why } (the reason it is not usable, for the
// diagnostics). With a game, the script also has to be about that game and no other (convowords.js).
export function readScript(out, game) {
  const raw = outputText(out);
  if (!raw.trim()) {
    const c = out && out.choices && out.choices[0], cut = c && c.finish_reason === "length";
    return { why: "no text in the answer" + (cut ? " (output limit reached before any text: is the model reasoning?)" : c && c.finish_reason ? " (finish " + String(c.finish_reason).slice(0, 20) + ")" : "") };
  }
  let v = findJson(raw);
  if (v === undefined || v === null) return { why: "not a script" };
  if (typeof v === "string") v = findJson(v);
  let arr = Array.isArray(v) ? v : v && (v.lines || v.conversation || v.messages || v.chat || v.dialogue);
  if (!Array.isArray(arr) || arr.length < 3 || arr.length > 12) return { why: "not a script of 3 to 12 lines" };
  const lines = [];
  for (const item of arr) {
    if (!item || typeof item !== "object") return { why: "a line is not an object" };
    const label = String(item.who ?? item.speaker ?? item.name ?? item.role ?? "").trim().toUpperCase().replace(/^(PLAYER|SPEAKER|USER)\s*/, "");
    const rawText = item.text ?? item.line ?? item.message ?? item.content;
    if (typeof rawText !== "string" || !/^[ABC]$/.test(label)) return { why: "a speaker is not A, B or C" };      // speakers are A, B or C and nothing else
    if (blocked(rawText)) return { why: "a line tripped the content filter" };
    const text = cleanLine(rawText);
    if (blocked(text)) return { why: "a line tripped the content filter" };
    if (text.length < 2) continue;
    lines.push({ who: label, text });
  }
  const out7 = lines.slice(0, 7);
  if (out7.length < 3) return { why: "fewer than 3 usable lines" };
  const used = [...new Set(out7.map((l) => l.who))].sort();
  if (used.length < 2) return { why: "one speaker only" };                                       // a conversation needs two people
  if (new Set(out7.map((l) => l.text.toLowerCase())).size < out7.length) return { why: "a repeated line" };   // the model repeating itself
  const wrong = game ? vocabulary(game, out7) : "";
  if (wrong) return { why: wrong };
  const rename = Object.fromEntries(used.map((w, i) => [w, "ABC"[i]]));                 // A and C only: call them A and B
  return { lines: out7.map((l) => ({ who: rename[l.who], text: l.text })) };
}
export const parseScript = (out, game) => readScript(out, game).lines || null;

// ------------------------------------------------------------------ the clock and the endpoint
const parse = (s, d) => { try { const v = JSON.parse(s); return v && typeof v === "object" ? v : d; } catch { return d; } };
const pick = (a) => a[Math.floor(Math.random() * a.length)];
async function readMeta(db, keys) {
  try {
    const rows = await db.all(`SELECT key, value FROM meta WHERE key IN (${keys.map(() => "?").join(",")})`, ...keys);
    return Object.fromEntries(rows.map((r) => [r.key, r.value]));
  } catch { return null; }                                                                // no database yet
}
const SET = "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=?2";

// What is sent to the model. `plain` leaves out JSON mode (kept as a second try for a model that rejects it; the
// parser does not need it). Reasoning is switched off for the models that have it: see the note at MODELS.
export function modelInput(model, messages, plain) {
  if (!CHAT_COMPLETIONS.test(model)) return { messages, max_tokens: MAX_TOKENS, temperature: 0.7 };
  const input = { messages, max_completion_tokens: MAX_TOKENS, temperature: 0.9, chat_template_kwargs: { enable_thinking: false } };
  if (!plain) input.response_format = { type: "json_object" };
  return input;
}
async function askModel(env, model, messages, plain) {
  let timer;
  const late = new Promise((_, no) => { timer = setTimeout(() => no(new Error("model timeout")), CALL_TIMEOUT_MS); });
  try { return await Promise.race([env.AI.run(model, modelInput(model, messages, plain)), late]); } finally { clearTimeout(timer); }
}
const shortName = (model) => String(model).split("/").pop().slice(0, 40);
// error text that is safe to show to anybody: short, one line, no long ids or addresses
const tidy = (e) => String((e && e.message) || e || "").replace(/\s+/g, " ").replace(/https?:\S+/g, "(link)").replace(/\b[0-9a-f]{16,}\b/gi, "(id)").slice(0, 160);

// Called once a minute after the ladder's own tick. Returns what it did (for tests and logs); never throws.
export async function convoTick(env, now, db) {
  try {
    if (!env || !env.AI || typeof env.AI.run !== "function") return { did: "off" };
    const m = await readMeta(db, ["convo_state", "convos_sc2", "convos_dota"]);
    if (!m) return { did: "off" };
    const st = parse(m.convo_state, {});
    if (now - (Number(st.last) || 0) < EVERY) return { did: "wait" };
    const day = new Date(now * 1000).toISOString().slice(0, 10);
    if (st.day !== day) { st.day = day; st.n = 0; }
    if ((st.n || 0) >= DAILY_CAP) return { did: "cap" };
    const turn = Number(st.turn) || 0;
    const game = GAMES[turn % GAMES.length];
    const have = { sc2: parse(m.convos_sc2, []), dota: parse(m.convos_dota, []) };
    const full = GAMES.every((g) => Array.isArray(have[g]) && have[g].filter((c) => c && c.v === VERSION).length >= KEEP);
    if (full && now - (Number(st.asked) || 0) > IDLE_AFTER) return { did: "idle" };      // nobody is reading them: spend nothing

    const models = env.CONVO_MODEL ? [String(env.CONVO_MODEL)] : MODELS;
    if ((Number(st.mi) || 0) % models.length !== 0 && now - (Number(st.sw) || 0) >= RETRY_FIRST) { st.mi = 0; st.fails = 0; }     // the best model gets another go
    const model = models[(Number(st.mi) || 0) % models.length], name = shortName(model);
    const recent = Array.isArray(st.recent) ? st.recent : [];
    let ti = Math.floor(Math.random() * TOPICS[game].length);
    for (let k = 0; k < 20 && recent.includes(game + ti); k++) ti = Math.floor(Math.random() * TOPICS[game].length);
    const topic = TOPICS[game][ti], mood = pick(MOODS), speakers = Math.random() < 0.4 ? 3 : 2, want = 3 + Math.floor(Math.random() * 5);
    // the attempt is counted before the call, so a call that never comes back still counts against the cap
    Object.assign(st, { last: now, n: (st.n || 0) + 1, turn: turn + 1, recent: [...recent, game + ti].slice(-30) });
    await db.go(db.run(SET, "convo_state", JSON.stringify(st)));

    // per model, for GET /convos?diag=1: scripts made, answers dropped, tokens used, the last reason for a drop
    const stats = st.stat && typeof st.stat === "object" ? st.stat : (st.stat = {});
    for (const k of Object.keys(stats)) if (!models.some((m) => shortName(m) === k)) delete stats[k];
    const mine = stats[name] || (stats[name] = { made: 0, dropped: 0, tin: 0, tout: 0 });
    const plain = !!(st.plain && st.plain[name]);
    let got = {}, threw = false;
    try {
      const out = await askModel(env, model, buildPrompt(game, topic, mood, speakers, want), plain);
      const u = out && out.usage;
      if (u) { mine.tin += Number(u.prompt_tokens) || 0; mine.tout += Number(u.completion_tokens) || 0; }
      got = readScript(out, game);
    } catch (e) { threw = true; got = { why: "call failed: " + (tidy(e) || "no message") }; }
    if (!got.lines) {
      st.fails = (st.fails || 0) + 1; st.err = got.why;
      mine.dropped += 1; mine.err = got.why; mine.at = Math.floor(now);
      // a call the service refused (not a timeout) is tried without JSON mode next time, and with it again after that
      if (threw && CHAT_COMPLETIONS.test(model) && !/timeout/.test(got.why)) { st.plain = st.plain && typeof st.plain === "object" ? st.plain : {}; st.plain[name] = plain ? 0 : 1; }
      if (st.fails >= FAILS_TO_SWITCH && models.length > 1) { st.mi = ((Number(st.mi) || 0) + 1) % models.length; st.fails = 0; st.sw = Math.floor(now); }
      await db.go(db.run(SET, "convo_state", JSON.stringify(st)));
      return { did: "dropped", game, model, error: st.err };
    }
    const lines = got.lines;
    st.fails = 0; st.seq = (Number(st.seq) || 0) + 1; delete st.err; mine.made += 1;
    const kept = (Array.isArray(have[game]) ? have[game] : []).filter((c) => c && c.v === VERSION);
    const list = kept.concat([{ id: st.seq, ts: Math.floor(now), topic: topic.slice(0, 80), model: name, v: VERSION, lines }]).slice(-KEEP);
    await db.batch([db.run(SET, "convos_" + game, JSON.stringify(list)), db.run(SET, "convo_state", JSON.stringify(st))]);
    return { did: "made", game, model, id: st.seq, lines: lines.length };
  } catch (e) {
    return { did: "error", error: String(e && e.message).slice(0, 120) };
  }
}

// GET /convos?game=sc2|dota&after=<id>: the scripts newer than `after` (the newest SEND of them). Public and small.
// Each script says which model wrote it. With &diag=1 the answer also has `diag`: which model is in use, the order,
// calls today, and per model how many scripts it made, how many answers were dropped and why the last one was.
// Nothing in it is secret: model names, counts and short reasons.
export async function convosView(env, url, now, db) {
  const game = GAMES.includes(url.searchParams.get("game")) ? url.searchParams.get("game") : "sc2";
  const after = Math.max(0, Math.floor(Number(url.searchParams.get("after")) || 0));
  const m = (await readMeta(db, ["convo_state", "convos_" + game])) || {};
  const list = parse(m["convos_" + game], []);
  const st = parse(m.convo_state, {});
  const all = Array.isArray(list) ? list : [];
  const convos = all.filter((c) => c && c.v === VERSION && c.id > after).slice(-SEND);
  // remember that somebody is reading them (at most one write an hour), so an unused ladder makes no model calls
  if (env.AI && now - (Number(st.asked) || 0) > 3600) {
    try { st.asked = Math.floor(now); await db.go(db.run(SET, "convo_state", JSON.stringify(st))); } catch { /* next time */ }
  }
  const answer = { game, convos, latest: all.length ? all[all.length - 1].id : 0, every: EVERY * GAMES.length };
  if (url.searchParams.get("diag")) {
    const models = env.CONVO_MODEL ? [String(env.CONVO_MODEL)] : MODELS;
    answer.diag = {
      on: !!(env.AI && typeof env.AI.run === "function"), version: VERSION,
      model: shortName(models[(Number(st.mi) || 0) % models.length]), order: models.map(shortName),
      day: st.day || "", calls_today: Number(st.n) || 0, cap: DAILY_CAP, last_call: Number(st.last) || 0, scripts: Number(st.seq) || 0,
      fails_in_a_row: Number(st.fails) || 0, last_error: typeof st.err === "string" ? st.err.slice(0, 200) : "",
      models: st.stat && typeof st.stat === "object" ? st.stat : {},
    };
  }
  return answer;
}
