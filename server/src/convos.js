// Bot conversations for the general chat, written by a Workers AI text model.
//
// The service writes short scripts (2 or 3 speakers called A, B, C; 3 to 9 lines) and keeps the newest KEEP per game
// in the meta table (no schema change). The app downloads them from GET /convos and plays them in its own general
// chat. Nothing a person typed is ever sent to the model.
//
// Version 3 (13 Dec 2026), because the chat read as one sneer about proxy barracks after another:
//  - Who talks: StarCraft II speakers are real bots of the shared ladder's roster, online at the time, each described
//    to the model by a persona card (race, league, style of play, manner, background, current streak). The script
//    carries the cast (bot id, name, race, league): the app gives each part to that bot, or on a PC without the shared
//    ladder to one of its own bots of the same race and league. Dota speakers are made-up personas (medal, role, heroes).
//  - What about: situations of different kinds (a question with a real answer, build talk, a game story, tilt, praise,
//    banter, small talk, looking for practice), never the same kind twice in a row; questions come with the facts of a
//    good answer (convotopics.js).
//  - Memory (meta key convo_mem): per game, the last situations, kinds, opening lines, lines and stock phrases
//    ("proxy", "skill issue", ...). Recent ones are named in the prompt to keep them out, and a script that uses a stock
//    phrase from the last REPEAT_HARD conversations, or reuses lines or phrases of recent ones, is thrown away.
//  - Checks after the model: the content filter, the game's own words (convowords.js vocabulary), things that are not
//    true in the game and speakers playing the wrong race (convowords.js sanity), repetition, and then a second,
//    cheap model as a judge: does every line follow the one before, is it true in the game, is each speaker in
//    character, does it end properly. A script that fails is written again once in the same tick, told why.
//
// Cost bounds: at most one round every EVERY seconds (one or two writing calls and as many judge calls), at most
// DAILY_CAP writing calls per UTC day, an estimated neuron budget per day after which the cheapest model in the list is
// used, a small output limit, and no calls at all once the window is full and no app has asked for IDLE_AFTER seconds.
// With no AI binding (the tests, or a deploy without it) nothing here does anything.
import { GLOSSARY, EXAMPLES, vocabulary, sanity, tropesIn, TROPES } from "./convowords.js";
import { sc2Persona, sc2Situation, SC2_KINDS, DOTA_KINDS, dotaSituation, pickKind } from "./convotopics.js";
import { sc2Facts, factsText, checkFacts, checkDotaFacts } from "./convofacts.js";

// Models (ids, shapes and prices from developers.cloudflare.com/workers-ai/models/<name>/ and .../platform/pricing/,
// read 12-13 Dec 2026). Neurons per million tokens: [input, output, cached input].
//   deepseek-v4.1-flash-1017  552B mixture of experts, 1M context, paid plan only. OpenAI shape; reasons first unless
//                             reasoning_effort is "none" (its documented off switch). 27,273 / 109,091 / 545.
//                             Far more world knowledge than the 4B-active gemma: it is the writer.
//   gemma-4-26b-a4b-it        26B, 4B active. chat_template_kwargs.enable_thinking=false. 9,091 / 27,273. Second
//                             writer, the writer once the day's budget is spent, and the judge.
//   glm-4.7-flash             5,500 / 36,400, same switch as gemma. Last resort.
// Not used: glm-5.3-flash (deprecated 20 Nov 2026, and its reasoning cannot be switched off), kimi-k2.6 (about four
// times the deepseek price for this job), granite-4.0-h-micro (3B: it gave Dota players League of Legends items).
// The service moves to the next model after FAILS_TO_SWITCH unusable answers in a row and goes back to the first one
// RETRY_FIRST seconds later. Worker variables: CONVO_MODEL (one id) overrides the list, CONVO_JUDGE ("off" or a
// model id) the judge, CONVO_NEURONS the daily budget.
export const MODELS = ["@cf/deepseek-ai/deepseek-v4.1-flash-1017", "@cf/google/gemma-4-26b-a4b-it", "@cf/zai-org/glm-4.7-flash"];
export const JUDGE = "@cf/google/gemma-4-26b-a4b-it";
const RATES = { "deepseek-v4.1-flash-1017": [27273, 109091, 545], "gemma-4-26b-a4b-it": [9091, 27273, 9091], "glm-4.7-flash": [5500, 36400, 5500],
  "granite-4.0-h-micro": [1542, 10158, 1542] };
const UNKNOWN_RATE = [30000, 120000, 30000];           // a model not in the table is counted as a dear one
const CHAT_COMPLETIONS = /gemma-4|qwen3|glm-|gpt-oss|deepseek|kimi/;     // models that take and answer in the OpenAI shape and reason first unless told not to
const EFFORT_OFF = /deepseek-v4/;                      // ... switched off with reasoning_effort: "none" (the others: enable_thinking: false)

export const EVERY = 240;          // seconds between rounds (the two games take turns: one script per game every 8 minutes)
export const DAILY_CAP = 600;      // writing calls per UTC day, counted when the call is made (one round a tick: 360 rounds, a few with a second try)
export const NEURON_BUDGET = 30000;  // estimated neurons a day (10,000 free, the rest $0.011 per 1,000: about $0.22 a day at most)
export const KEEP = 40;            // scripts kept per game
export const SEND = 20;            // most scripts sent in one answer
export const IDLE_AFTER = 6 * 3600;
export const RETRY_FIRST = 2 * 3600;
export const MAX_LINES = 9;        // older apps play 3 to 7 lines and ask without max: they are only sent scripts that short
export const OLD_APP_LINES = 7;
export const ATTEMPTS = 2;         // writing calls per round: a script the checks throw away is written again once
export const REPEAT_HARD = 3;      // a stock phrase used in one of the last 3 conversations of the game throws a script away
// Scripts carry the number of the prompt that made them. Raise it when the prompt or the checks change in a way that
// makes the stored ones not worth showing: older ones are no longer sent and are dropped at the next write.
export const VERSION = 4;
// Output limit: a plan sentence and 9 lines as JSON are about 380 tokens. The prompt is about 8,000 characters,
// some 2,300 tokens. A round on deepseek: 2,300 x 27,273 + 380 x 109,091 = 104 neurons, plus a judge call on gemma
// (about 1,000 tokens in, 60 out: 11 neurons). 360 rounds would be 41,000 neurons; the budget stops deepseek at
// NEURON_BUDGET and gemma writes the rest of the day at about 35 neurons a round.
export const MAX_TOKENS = 560;
const JUDGE_TOKENS = 120;
const MAX_LINE = 140, FAILS_TO_SWITCH = 3, CALL_TIMEOUT_MS = 30000, JUDGE_TIMEOUT_MS = 15000;
export const GAMES = ["sc2", "dota"];

const DOTA_TOPICS = [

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
  ];
export const topicCount = (game) => (game === "dota" ? DOTA_TOPICS.length : game === "sc2" ? Object.keys(SC2_KINDS).length : 0);

// ------------------------------------------------------------------ the prompt
const GAME_NAME = { sc2: "StarCraft II 1v1 ladder (Legacy of the Void, the current units only)", dota: "Dota 2 ranked ladder" };
const OTHER_GAMES = { sc2: "Dota, League of Legends or any other game", dota: "League of Legends, StarCraft or any other game" };
const OWN_UNITS = {
  sc2: "Everyone only has his own race's units and buildings: a Zerg says 'my lings', never 'my marines'. The opponent in a story has his race's units only.",
  dota: "Heroes buy items that make sense for their role; a support does not farm a Battle Fury.",
};
// The same for every call of a game, and first: the part a model can keep cached between calls.
function systemText(game) {
  return `You write short conversations for the general chat channel of Kuro's AI Ranked System, a ${GAME_NAME[game]}. The people are regulars of the ladder, adults who have played a lot. You know the game well and only say things that are true in it. You answer with one JSON object and nothing else.

GAME FACTS (use these names; anything you mention must be real in this game)
${GLOSSARY[game]}

HOW REAL LADDER CHAT READS
- People typing fast between games: mostly lowercase, no full stop at the end, short lines (2 to 12 words is normal, never over 100 characters), some lines only "gg", "lol", "fair", "rip".
- Each person types the way his card says (Types:), and sounds like his league and manner. Low ranks ask basic things and get things a bit wrong; high ranks are short and precise.
- Every line answers or reacts to the line right before it, or plainly to an earlier one. A question gets a real, concrete answer (a unit, a building, a timing, what to scout, what to build), not a vague one.
- Specific beats generic: "lost 9 drones to an oracle" beats "got cheesed". Use the real game words people use (${game === "sc2" ? "rax, cc, ling, bane, chrono, inject, wall, third, supply block" : "bkb, rosh, tp, stack, pull, deward, rax, buyback"}).
- Adults: mild swearing (shit, damn, fuck, hell), salt, cockiness and banter are fine. Roast someone's play, never who he is. At most one real put-down per conversation; helpful, proud, amazed and funny lines are as common as salty ones.
- FACTS on a card are the truth about that person (league, MMR, record, streak, his last game, clan). A number or claim about a person comes from his FACTS or is left out: never make up a league, an MMR, a streak, a record, a result, a map or a clan.
- It ends on a natural closer: a decision, thanks, a joke, someone queueing. Never in the middle of a point.
- Never: names of real players, streamers, casters or teams; calling each other by name or with @; slurs, hate, sexual content, threats, links, personal data, emoji, hashtags; words from ${OTHER_GAMES[game]}; invented units, heroes, items or mechanics; writerly words (indeed, truly, folks, my friend, absolutely). Patches only in general terms.${game === "sc2" ? " This ladder is always 1v1: no teammates." : ""}`;
}
const shuffle = (a, rand) => { const b = a.slice(); for (let i = b.length - 1; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); [b[i], b[j]] = [b[j], b[i]]; } return b; };
const castText = (cast) => cast.map((p, i) => `${"ABC"[i]} = ${p.card}`).join("\n");

// plan: { kind, id, text, tone, min, max, cast: [persona...] }; mem: what the game's last conversations used;
// retry: why the last try was thrown away ("" on a first try).
export function buildPrompt(game, plan, mem = {}, retry = "", rand = Math.random) {
  const shown = shuffle(EXAMPLES[game], rand).slice(0, 3).map((e) =>
    `Cast:\n${Object.entries(e.cast).map(([k, v]) => k + " = " + v).join("\n")}\nSituation: ${e.situation}\n${JSON.stringify({ plan: e.situation, lines: e.lines })}`).join("\n\n");
  const n = plan.cast.length, names = n === 3 ? "A, B and C" : "A and B";
  const avoid = recentTropes(mem, 6).filter((t) => !situationTropes(game, plan).includes(t));
  const openers = (mem.openers || []).slice(-4);
  const min = Math.min(plan.min, MAX_LINES), max = Math.min(plan.max, MAX_LINES);
  const user = `EXAMPLES (for the voice and the shape only: do not reuse their lines, jokes or situations)

${shown}

NOW WRITE A NEW ONE
Cast:
${castText(plan.cast)}
Situation: ${plan.text}
Tone: ${plan.tone}.
Length: ${min} to ${max} lines. ${names} ${n === 3 ? "all speak" : "both speak"}; not in a fixed order.${avoid.length ? `
Do not use these, the last few conversations did: ${avoid.join(", ")}.` : ""}${openers.length ? `
Recent conversations opened with: ${openers.map((o) => JSON.stringify(o)).join(", ")}. Open differently.` : ""}${retry ? `
Your last try was thrown away (${retry}). Write a different one that avoids that.` : ""}
Answer with JSON only: {"plan":"one short sentence: what happens","lines":[{"who":"A","text":"..."},{"who":"B","text":"..."}]}`;
  return [{ role: "system", content: systemText(game) }, { role: "user", content: user }];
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

export function findJson(text) {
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

// How each speaker types (convotopics.js voiceOf): a script's lines are brought in line with it. Nothing here changes
// what a line says: the case of the first letter, a full stop at the end, apostrophes, you/your.
export function chatify(text, p) {
  let t = String(text || "");
  const habits = (p && p.voice && p.voice.habits) || [];
  const has = (re) => habits.some((h) => re.test(h));
  if (has(/lowercase/)) t = t.split(" ").map((w) => (/^[A-Z0-9+]{2,}[!?.,]*$/.test(w) ? w : w.toLowerCase())).join(" ");
  else if (!p || p.manner !== "tryhard") t = t.replace(/^([A-Z])(?=[a-z])/, (c) => c.toLowerCase());
  if (has(/apostrophes/)) t = t.replace(/\b(i|don|can|didn|isn|that|it|doesn|wasn|you|they|aren|couldn|shouldn|wouldn|haven|what|there)'(m|t|s|re|ve)\b/gi, "$1$2");
  if (has(/writes u and ur/)) t = t.replace(/\byou\b/g, "u").replace(/\byour\b/g, "ur");
  t = t.replace(/(?<![.!?])\.$/, "").trim();
  return t || String(text || "");
}
// Lines that read like an essay instead of a chat.
const STIFF = /\b(?:indeed|furthermore|moreover|additionally|nevertheless|truly|delve|fellow|folks|great question|happy to help|let me know|feel free|keep in mind|it'?s important to|in conclusion|absolutely|certainly|wholeheartedly|kudos|my friend|buddy|my good sir|gentlemen|ladies)\b|^(?:ah|oh|well|greetings|hey there)\s*[,!]|\bclassic \w+ moment\b|;/i;
export function stiffness(lines) {
  for (const l of lines) { const m = l.text.match(STIFF); if (m) return "reads like written text, not chat: " + m[0].trim().slice(0, 20); }
  const mean = lines.reduce((s, l) => s + l.text.length, 0) / Math.max(1, lines.length);
  if (mean > 72) return "lines too long for chat";
  if (lines.filter((l) => /!/.test(l.text)).length > Math.max(2, lines.length / 2)) return "too many exclamation marks";
  return "";
}

// From whatever the model returned to { lines } (a clean script) or { why } (the reason it is not usable, for the
// diagnostics). With a game, the script also has to be about that game and no other (convowords.js vocabulary) and
// true in it (sanity). With a plan, the speakers are the plan's cast: a label that is not in it throws the script away,
// a cast member who never speaks is dropped from it, and the labels stay as they are (they are the cast's keys).
// `quality` is set when the script could be read but a check threw it away (those are worth a second try).
export function readScript(out, game, plan) {
  const raw = outputText(out);
  if (!raw.trim()) {
    const c = out && out.choices && out.choices[0], cut = c && c.finish_reason === "length";
    return { why: "no text in the answer" + (cut ? " (output limit reached before any text: is the model reasoning?)" : c && c.finish_reason ? " (finish " + String(c.finish_reason).slice(0, 20) + ")" : "") };
  }
  let v = findJson(raw);
  if (v === undefined || v === null) return { why: "not a script" };
  if (typeof v === "string") v = findJson(v);
  let arr = Array.isArray(v) ? v : v && (v.lines || v.conversation || v.messages || v.chat || v.dialogue);
  if (!Array.isArray(arr) || arr.length < 3 || arr.length > 14) return { why: "not a script of 3 to 14 lines" };
  const labels = plan ? "ABC".slice(0, plan.cast.length) : "ABC";
  const lines = [];
  for (const item of arr) {
    if (!item || typeof item !== "object") return { why: "a line is not an object" };
    const label = String(item.who ?? item.speaker ?? item.name ?? item.role ?? "").trim().toUpperCase().replace(/^(PLAYER|SPEAKER|USER)\s*/, "");
    const rawText = item.text ?? item.line ?? item.message ?? item.content;
    if (typeof rawText !== "string" || label.length !== 1 || !labels.includes(label)) return { why: "a speaker is not " + labels.split("").join(", "), quality: !!plan && /^[ABC]$/.test(label) };   // C in a two-person cast is worth a second try
    if (blocked(rawText)) return { why: "a line tripped the content filter" };
    const text = cleanLine(rawText);
    if (blocked(text)) return { why: "a line tripped the content filter" };
    if (text.length < 2) continue;
    lines.push({ who: label, text });
  }
  const cut = lines.slice(0, MAX_LINES);
  if (cut.length < 3) return { why: "fewer than 3 usable lines" };
  const used = [...new Set(cut.map((l) => l.who))].sort();
  if (used.length < 2) return { why: "one speaker only" };                                       // a conversation needs two people
  if (new Set(cut.map((l) => l.text.toLowerCase())).size < cut.length) return { why: "a repeated line", quality: true };   // the model repeating itself
  const wrong = game ? vocabulary(game, cut) : "";
  if (wrong) return { why: wrong, quality: true };
  if (game) {
    const races = plan && game === "sc2" ? Object.fromEntries(plan.cast.map((p, i) => ["ABC"[i], p.race])) : {};
    const bad = sanity(game, cut, races);
    if (bad) return { why: bad, quality: true };
  }
  if (plan) {
    // the way each one types, then: does it read like chat, and is every claim about a speaker true
    const typed = cut.map((l) => ({ who: l.who, text: chatify(l.text, plan.cast["ABC".indexOf(l.who)]) }));
    const stiff = stiffness(typed);
    if (stiff) return { why: stiff, quality: true };
    if (game) {
      const facts = Object.fromEntries(plan.cast.map((p, i) => ["ABC"[i], game === "sc2" ? (p && p.facts) || null : p]));
      const fc = game === "sc2" ? checkFacts(typed, facts) : checkDotaFacts(typed, facts);
      if (fc.why) return { why: fc.why, quality: true, fact: true };
      return { lines: fc.lines, speakers: used, fixed: fc.fixed };
    }
    return { lines: typed, speakers: used };
  }
  const rename = Object.fromEntries(used.map((w, i) => [w, "ABC"[i]]));                 // no cast: A and C only are called A and B
  return { lines: cut.map((l) => ({ who: rename[l.who], text: l.text })), speakers: used };
}
export const parseScript = (out, game, plan) => readScript(out, game, plan).lines || null;

// ------------------------------------------------------------------ memory: what the last conversations of a game used
// mem (per game): { topics: [situation ids], kinds: [...], tropes: [[stock phrase ids], ...] newest last,
// openers: [first lines], lines: [lines, normalised] }
const norm = (t) => String(t || "").toLowerCase().replace(/[^a-z0-9+ ]+/g, " ").replace(/\s+/g, " ").trim();
const grams = (t, n = 4) => { const w = norm(t).split(" ").filter(Boolean), out = []; for (let i = 0; i + n <= w.length; i++) out.push(w.slice(i, i + n).join(" ")); return out; };
function recentTropes(mem, k) { return [...new Set((mem.tropes || []).slice(-k).flat())]; }
// stock phrases the situation itself asks for (an answer about widow mine drops may say "widow mine")
function situationTropes(game, plan) { return tropesIn(game, [{ text: plan.text }]); }
const EXAMPLE_GRAMS = Object.fromEntries(GAMES.map((g) => [g, new Set(EXAMPLES[g].flatMap((e) => e.lines.flatMap((l) => grams(l.text))))]));
const EXAMPLE_LINES = Object.fromEntries(GAMES.map((g) => [g, new Set(EXAMPLES[g].flatMap((e) => e.lines.map((l) => norm(l.text))))]));

// "" when the script is new enough, otherwise why not.
export function repeats(game, lines, mem = {}, plan = null) {
  const hard = recentTropes(mem, REPEAT_HARD).filter((t) => !(plan ? situationTropes(game, plan) : []).includes(t));
  const soft = new Set((TROPES[game] || []).filter((t) => t.soft).map((t) => t.id));
  const used = tropesIn(game, lines).filter((t) => hard.includes(t) && !soft.has(t));
  if (used.length) return "repeats a stock phrase of a recent conversation: " + used[0];
  const seen = new Set(mem.lines || []);
  for (const l of lines) { const t = norm(l.text); if (t.length >= 12 && (seen.has(t) || EXAMPLE_LINES[game].has(t))) return "repeats a line: " + t.slice(0, 40); }
  const old = new Set((mem.lines || []).flatMap((t) => grams(t)));
  const shared = new Set(lines.flatMap((l) => grams(l.text)).filter((g) => old.has(g) || EXAMPLE_GRAMS[game].has(g)));
  if (shared.size >= 2) return "reuses phrases: " + [...shared][0];
  return "";
}
export function remember(game, mem, plan, lines) {
  const m = mem || {};
  m.topics = [...(m.topics || []), plan.id].slice(-24);
  m.kinds = [...(m.kinds || []), plan.kind].slice(-6);
  m.tropes = [...(m.tropes || []), tropesIn(game, lines)].slice(-8);
  m.openers = [...(m.openers || []), lines[0].text.slice(0, 60)].slice(-6);
  m.lines = [...(m.lines || []), ...lines.map((l) => norm(l.text)).filter((t) => t.length >= 8)].slice(-70);
  return m;
}

// ------------------------------------------------------------------ who talks, about what
const parse = (s, d) => { try { const v = JSON.parse(s); return v && typeof v === "object" ? v : d; } catch { return d; } };
const BOT_FIELDS = "id, name, race, style, manner, talk, mmr, streak, bg, s_wins, s_losses, clan, peak, season_peak";
const GAME_FIELDS = "ts, a, b, winner, map, dur, a_mmr, b_mmr, a_race, b_race, a_after, b_after";
export const FACT_HOURS = 24;      // games read for each candidate's FACTS (today's record, the last game)
// StarCraft II: bots of the roster who are online now (meta state.sessions), not in a game if there are enough of those,
// each with his FACTS from the bots table and his games of the last day (two reads on the games indexes).
async function sc2Bots(db, m, rand, now) {
  const st = parse(m.state, {}), lines = parse(m.lines, {});
  const busy = new Set((Array.isArray(st.live) ? st.live : []).flatMap((g) => [g && g.a, g && g.b]));
  let ids = Object.keys(st.sessions || {}).map(Number).filter((x) => x > 0);
  const free = ids.filter((x) => !busy.has(x));
  if (free.length >= 12) ids = free;
  ids = shuffle(ids, rand).slice(0, 60);
  let rows = [], games = [];
  try {
    if (ids.length) rows = await db.all(`SELECT ${BOT_FIELDS} FROM bots WHERE state=0 AND id IN (${ids.map(() => "?").join(",")})`, ...ids);
    if (rows.length < 6) rows = await db.all(`SELECT ${BOT_FIELDS} FROM bots WHERE state=0 ORDER BY random() LIMIT 60`);
  } catch { rows = []; }
  const got = rows.map((b) => b.id), since = now - FACT_HOURS * 3600;
  if (got.length) {
    try {
      const q = (col) => db.all(`SELECT ${GAME_FIELDS} FROM games WHERE ${col} IN (${got.map(() => "?").join(",")}) AND ts > ?`, ...got, since);
      const [ga, gb] = await Promise.all([q("a"), q("b")]);
      games = ga.concat(gb);
    } catch { games = []; }
  }
  return rows.map((b) => {
    const f = sc2Facts(b, games, lines.lines, lines.gm_ids, now);
    f.text = factsText(f);
    return sc2Persona(b, lines.lines, lines.gm_ids, rand, f);
  });
}
// The situation and its cast. A situation used in the last 24 conversations of the game is not used again.
export async function makePlan(game, db, m, mem, rand = Math.random, now = Date.now() / 1000) {
  const size = rand() < 0.35 ? 3 : 2;
  const bots = game === "sc2" ? await sc2Bots(db, m, rand, now) : null;
  if (game === "sc2" && bots.length < 2) return null;
  const recentKinds = (mem.kinds || []).slice();
  let fallback = null;
  for (let k = 0; k < 12; k++) {
    const kind = pickKind(game === "sc2" ? SC2_KINDS : DOTA_KINDS, recentKinds, rand);
    const plan = game === "sc2" ? sc2Situation(kind, bots, rand, size) : dotaSituation(kind, DOTA_TOPICS, rand, size);
    if (!plan) continue;
    if (!(mem.topics || []).includes(plan.id)) return plan;
    fallback = fallback || plan;
  }
  return fallback;
}
// What is stored with the script and sent to the app about each speaker.
function castOut(game, plan, speakers) {
  const out = {};
  plan.cast.forEach((p, i) => {
    const k = "ABC"[i];
    if (!speakers.includes(k)) return;
    out[k] = game === "sc2" ? { id: p.id, name: p.name, race: p.race, league: p.league } : { role: p.role, medal: p.medal };
  });
  return out;
}

// ------------------------------------------------------------------ the judge
// A second, cheap model reads the finished script with the cast and says whether it holds together.
export function judgePrompt(game, plan, lines) {
  const log = lines.map((l, i) => `${i + 1} ${l.who}: ${l.text}`).join("\n");
  const facts = game === "sc2"
    ? "everything said is possible in a StarCraft II 1v1 ladder game: units belong to the race of whoever has them, numbers are possible (supply at most 200, upgrades +1 to +3), fights and builds make sense, no teammates; and every claim about a speaker (league, MMR, streak, record, result of his last game) matches his FACTS"
    : "everything said is possible in Dota 2: real heroes and items, items that fit the hero, levels at most 30, sensible timings; and claims about a speaker (medal, role, streak) match his card";
  return [{ role: "system", content: "You check short chat logs written for a game community chat. You know the game well and you are strict but fair. Answer with one JSON object only." },
    { role: "user", content: `GAME: ${game === "sc2" ? "StarCraft II" : "Dota 2"}
WHO IS TALKING
${castText(plan.cast)}
WHAT SHOULD HAPPEN
${plan.text}
LOG
${log}

Check:
follows: every line makes sense as a reply to the lines before it; a question gets an answer or a fitting dodge; nobody changes the subject at random.
facts: ${facts}.
people: each speaker fits his card (his own race or role, a level of knowledge that fits his rank) and it reads like real people typing in a game chat, not written prose.
ending: the last line closes the exchange; it does not stop in the middle of a point.
Answer: {"follows":true,"facts":true,"people":true,"ending":true,"line":0,"why":""} with false for a check that fails, the number of the worst line, and a short reason.` }];
}
// { ok, why } ; ok is true when the judge could not be read (a judge that fails does not stop the chat)
export function readVerdict(out) {
  const v = findJson(outputText(out));
  if (!v || typeof v !== "object" || Array.isArray(v) || !["follows", "facts", "people", "ending"].some((k) => typeof v[k] === "boolean")) return { ok: true, unclear: true };
  const failed = ["follows", "facts", "people", "ending"].filter((k) => v[k] === false);
  const why = String(v.why || "").replace(/\s+/g, " ").slice(0, 120);
  return failed.length ? { ok: false, failed, why: "judge: " + failed.join(", ") + (v.line ? " (line " + Number(v.line) + ")" : "") + (why ? ": " + why : "") } : { ok: true };
}

// ------------------------------------------------------------------ the clock and the endpoint
async function readMeta(db, keys) {
  try {
    const rows = await db.all(`SELECT key, value FROM meta WHERE key IN (${keys.map(() => "?").join(",")})`, ...keys);
    return Object.fromEntries(rows.map((r) => [r.key, r.value]));
  } catch { return null; }                                                                // no database yet
}
const SET = "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=?2";

// What is sent to the model. `plain` leaves out JSON mode (kept as a second try for a model that rejects it; the
// parser does not need it). Reasoning is switched off for the models that have it: see the note at MODELS.
export function modelInput(model, messages, plain, maxTokens = MAX_TOKENS) {
  if (!CHAT_COMPLETIONS.test(model)) return { messages, max_tokens: maxTokens, temperature: 0.7 };
  const input = { messages, max_completion_tokens: maxTokens, temperature: maxTokens === JUDGE_TOKENS ? 0.1 : 0.9 };
  if (EFFORT_OFF.test(model)) input.reasoning_effort = "none";
  else input.chat_template_kwargs = { enable_thinking: false };
  if (!plain) input.response_format = { type: "json_object" };
  return input;
}
// The session header sends the calls of one game to the same model instance, so the shared start of the prompt can be
// served from the prefix cache (developers.cloudflare.com/workers-ai/features/prompt-caching).
export async function askModel(env, model, messages, plain, game, maxTokens = MAX_TOKENS, ms = CALL_TIMEOUT_MS) {
  let timer;
  const late = new Promise((_, no) => { timer = setTimeout(() => no(new Error("model timeout")), ms); });
  try {
    return await Promise.race([env.AI.run(model, modelInput(model, messages, plain, maxTokens), { extraHeaders: { "x-session-affinity": "kl-convos-" + game } }), late]);
  } finally { clearTimeout(timer); }
}
export const shortName = (model) => String(model).split("/").pop().slice(0, 40);
// error text that is safe to show to anybody: short, one line, no long ids or addresses
export const tidy = (e) => String((e && e.message) || e || "").replace(/\s+/g, " ").replace(/https?:\S+/g, "(link)").replace(/\b[0-9a-f]{16,}\b/gi, "(id)").slice(0, 160);
// estimated neurons of one call, from the usage the answer reports
export function neurons(model, out) {
  const u = out && out.usage;
  if (!u) return 0;
  const [rin, rout, rcache] = RATES[shortName(model)] || UNKNOWN_RATE;
  const tin = Number(u.prompt_tokens) || 0, tout = Number(u.completion_tokens) || 0;
  const cached = Math.min(tin, Number((u.prompt_tokens_details || {}).cached_tokens) || 0);
  return ((tin - cached) * rin + cached * rcache + tout * rout) / 1e6;
}
// the writer for this round: the current one of the list, or once the day's budget is spent gemma (cheap, and the
// better writer of the two cheap ones), or if the list has no gemma the cheapest of the list
export const BUDGET_MODEL = "@cf/google/gemma-4-26b-a4b-it";
function writerFor(models, st, budget) {
  const cur = models[(Number(st.mi) || 0) % models.length];
  if ((Number(st.neu) || 0) < budget || models.length < 2) return cur;
  if (models.includes(BUDGET_MODEL)) return BUDGET_MODEL;
  const price = (m) => { const r = RATES[shortName(m)] || UNKNOWN_RATE; return r[0] * 2300 + r[1] * 380; };
  return models.slice().sort((a, b) => price(a) - price(b))[0];
}
const quick = (x) => Math.round(x * 10) / 10;

// Called once a minute after the ladder's own tick. Returns what it did (for tests and logs); never throws.
export async function convoTick(env, now, db, rand = Math.random) {
  try {
    if (!env || !env.AI || typeof env.AI.run !== "function") return { did: "off" };
    const m = await readMeta(db, ["convo_state", "convos_sc2", "convos_dota", "convo_mem"]);
    if (!m) return { did: "off" };
    const st = parse(m.convo_state, {});
    if (now - (Number(st.last) || 0) < EVERY) return { did: "wait" };
    const day = new Date(now * 1000).toISOString().slice(0, 10);
    if (st.day !== day) { st.day = day; st.n = 0; st.neu = 0; st.facts = { fixed: 0, rejected: 0 }; }
    if ((st.n || 0) >= DAILY_CAP) return { did: "cap" };
    const turn = Number(st.turn) || 0;
    const game = GAMES[turn % GAMES.length];
    const have = { sc2: parse(m.convos_sc2, []), dota: parse(m.convos_dota, []) };
    const full = GAMES.every((g) => Array.isArray(have[g]) && have[g].filter((c) => c && c.v === VERSION).length >= KEEP);
    if (full && now - (Number(st.asked) || 0) > IDLE_AFTER) return { did: "idle" };      // nobody is reading them: spend nothing

    const memAll = parse(m.convo_mem, {}), mem = memAll[game] && typeof memAll[game] === "object" ? memAll[game] : (memAll[game] = {});
    const ladder = game === "sc2" ? (await readMeta(db, ["state", "lines"])) || {} : {};
    const plan = await makePlan(game, db, ladder, mem, rand, now);
    st.turn = turn + 1;
    if (!plan) { st.last = now; await db.go(db.run(SET, "convo_state", JSON.stringify(st))); return { did: "nobody", game }; }

    const models = env.CONVO_MODEL ? [String(env.CONVO_MODEL)] : MODELS;
    if ((Number(st.mi) || 0) % models.length !== 0 && now - (Number(st.sw) || 0) >= RETRY_FIRST) { st.mi = 0; st.fails = 0; }     // the best model gets another go
    const judgeModel = env.CONVO_JUDGE === undefined || env.CONVO_JUDGE === null || env.CONVO_JUDGE === "" ? JUDGE : /^(off|0|false|no)$/i.test(String(env.CONVO_JUDGE)) ? "" : String(env.CONVO_JUDGE);
    const budget = Number(env.CONVO_NEURONS) > 0 ? Number(env.CONVO_NEURONS) : NEURON_BUDGET;
    // the round is counted before the call, so a call that never comes back still counts against the cap
    Object.assign(st, { last: now, n: (st.n || 0) + 1 });
    await db.go(db.run(SET, "convo_state", JSON.stringify(st)));

    // per model, for GET /convos?diag=1: scripts made, answers dropped, tokens used, the last reason for a drop
    const stats = st.stat && typeof st.stat === "object" ? st.stat : (st.stat = {});
    for (const k of Object.keys(stats)) if (!models.some((x) => shortName(x) === k)) delete stats[k];
    const judgeStat = st.judge && typeof st.judge === "object" ? st.judge : (st.judge = { checked: 0, rejected: 0, unclear: 0 });
    const rejects = st.rejects && typeof st.rejects === "object" ? st.rejects : (st.rejects = {});
    const factStat = st.facts && typeof st.facts === "object" ? st.facts : (st.facts = { fixed: 0, rejected: 0 });
    let got = {}, retry = "", model = "", name = "", tries = 0;
    for (let attempt = 0; attempt < ATTEMPTS; attempt++) {
      if (attempt > 0) { if ((st.n || 0) >= DAILY_CAP) break; st.n += 1; }
      model = writerFor(models, st, budget); name = shortName(model); tries += 1;
      const mine = stats[name] || (stats[name] = { made: 0, dropped: 0, tin: 0, tout: 0 });
      const plain = !!(st.plain && st.plain[name]);
      let threw = false;
      try {
        const out = await askModel(env, model, buildPrompt(game, plan, mem, retry, rand), plain, game);
        const u = out && out.usage;
        if (u) { mine.tin += Number(u.prompt_tokens) || 0; mine.tout += Number(u.completion_tokens) || 0; }
        st.neu = quick((Number(st.neu) || 0) + neurons(model, out));
        got = readScript(out, game, plan);
        if (got.fixed && got.fixed.length) { factStat.fixed += got.fixed.length; factStat.last_fix = got.fixed.slice(-3).join("; ").slice(0, 160); }
        if (got.fact) { factStat.rejected += 1; factStat.why = String(got.why).slice(0, 160); }
      } catch (e) { threw = true; got = { why: "call failed: " + (tidy(e) || "no message") }; }
      if (got.lines) {
        const rep = repeats(game, got.lines, mem, plan);
        if (rep) got = { why: rep, quality: true };
      }
      if (got.lines && judgeModel) {
        try {
          const out = await askModel(env, judgeModel, judgePrompt(game, plan, got.lines), false, game + "-judge", JUDGE_TOKENS, JUDGE_TIMEOUT_MS);
          st.neu = quick((Number(st.neu) || 0) + neurons(judgeModel, out));
          const verdict = readVerdict(out);
          judgeStat.checked += 1;
          if (verdict.unclear) judgeStat.unclear += 1;
          // on the last try a script that only lacks a proper ending is kept
          if (!verdict.ok && !(attempt === ATTEMPTS - 1 && verdict.failed.length === 1 && verdict.failed[0] === "ending")) {
            judgeStat.rejected += 1; judgeStat.why = verdict.why; got = { why: verdict.why, quality: true };
          }
        } catch (e) { judgeStat.unclear += 1; judgeStat.err = tidy(e); }
      }
      if (got.lines) break;
      mine.dropped += 1; mine.err = got.why; mine.at = Math.floor(now); st.err = got.why;
      const cat = got.quality ? String(got.why).split(":")[0].replace(/\s*\([ABC]\)/, "").slice(0, 40) : "unusable";
      rejects[cat] = (Number(rejects[cat]) || 0) + 1;
      if (!got.quality) {
        // an unusable answer: counts towards moving to the next model, and is not tried again this round
        st.fails = (st.fails || 0) + 1;
        if (threw && CHAT_COMPLETIONS.test(model) && !/timeout/.test(got.why)) { st.plain = st.plain && typeof st.plain === "object" ? st.plain : {}; st.plain[name] = plain ? 0 : 1; }
        if (st.fails >= FAILS_TO_SWITCH && models.length > 1) { st.mi = ((Number(st.mi) || 0) + 1) % models.length; st.fails = 0; st.sw = Math.floor(now); }
        break;
      }
      retry = got.why;
    }
    if (!got.lines) {
      await db.go(db.run(SET, "convo_state", JSON.stringify(st)));
      return { did: "dropped", game, model, error: st.err, tries };
    }
    const lines = got.lines;
    st.fails = 0; st.seq = (Number(st.seq) || 0) + 1; delete st.err; stats[name].made += 1;
    const kept = (Array.isArray(have[game]) ? have[game] : []).filter((c) => c && c.v === VERSION);
    const convo = { id: st.seq, ts: Math.floor(now), topic: plan.id.slice(0, 80), kind: plan.kind, model: name, v: VERSION, lines, cast: castOut(game, plan, got.speakers) };
    const list = kept.concat([convo]).slice(-KEEP);
    remember(game, mem, plan, lines);
    await db.batch([db.run(SET, "convos_" + game, JSON.stringify(list)), db.run(SET, "convo_state", JSON.stringify(st)), db.run(SET, "convo_mem", JSON.stringify(memAll))]);
    return { did: "made", game, model, id: st.seq, lines: lines.length, tries };
  } catch (e) {
    return { did: "error", error: String(e && e.message).slice(0, 120) };
  }
}

// GET /convos?game=sc2|dota&after=<id>[&max=<lines>]: the scripts newer than `after` (the newest SEND of them). Public
// and small. Newer apps send max=9 and get scripts up to that long, with a cast; older apps send no max and only
// get scripts of up to 7 lines (they throw longer ones away). Each script says which model wrote it. With &diag=1 the
// answer also has `diag`: which model is in use, the order, calls today, the estimated neurons, the judge's counts,
// why scripts were thrown away, and per model how many scripts it made and how many answers were dropped.
// Nothing in it is secret: model names, counts and short reasons.
export async function convosView(env, url, now, db) {
  const game = GAMES.includes(url.searchParams.get("game")) ? url.searchParams.get("game") : "sc2";
  const after = Math.max(0, Math.floor(Number(url.searchParams.get("after")) || 0));
  const most = Math.max(OLD_APP_LINES, Math.min(MAX_LINES, Math.floor(Number(url.searchParams.get("max")) || OLD_APP_LINES)));
  const m = (await readMeta(db, ["convo_state", "convos_" + game])) || {};
  const list = parse(m["convos_" + game], []);
  const st = parse(m.convo_state, {});
  const all = Array.isArray(list) ? list : [];
  const convos = all.filter((c) => c && c.v === VERSION && c.id > after && Array.isArray(c.lines) && c.lines.length <= most).slice(-SEND);
  // remember that somebody is reading them (at most one write an hour), so an unused ladder makes no model calls
  if (env.AI && now - (Number(st.asked) || 0) > 3600) {
    try { st.asked = Math.floor(now); await db.go(db.run(SET, "convo_state", JSON.stringify(st))); } catch { /* next time */ }
  }
  const answer = { game, convos, latest: all.length ? all[all.length - 1].id : 0, every: EVERY * GAMES.length };
  if (url.searchParams.get("diag")) {
    const models = env.CONVO_MODEL ? [String(env.CONVO_MODEL)] : MODELS;
    const judge = env.CONVO_JUDGE === undefined || env.CONVO_JUDGE === null || env.CONVO_JUDGE === "" ? JUDGE : /^(off|0|false|no)$/i.test(String(env.CONVO_JUDGE)) ? "" : String(env.CONVO_JUDGE);
    answer.diag = {
      on: !!(env.AI && typeof env.AI.run === "function"), version: VERSION,
      model: shortName(models[(Number(st.mi) || 0) % models.length]), order: models.map(shortName),
      day: st.day || "", calls_today: Number(st.n) || 0, cap: DAILY_CAP, last_call: Number(st.last) || 0, scripts: Number(st.seq) || 0,
      neurons_today: Number(st.neu) || 0, neuron_budget: Number(env.CONVO_NEURONS) > 0 ? Number(env.CONVO_NEURONS) : NEURON_BUDGET,
      fails_in_a_row: Number(st.fails) || 0, last_error: typeof st.err === "string" ? st.err.slice(0, 200) : "",
      judge: { model: judge ? shortName(judge) : "off", ...(st.judge && typeof st.judge === "object" ? st.judge : {}) },
      thrown_away: st.rejects && typeof st.rejects === "object" ? st.rejects : {},
      facts: st.facts && typeof st.facts === "object" ? st.facts : { fixed: 0, rejected: 0 },
      models: st.stat && typeof st.stat === "object" ? st.stat : {},
    };
  }
  return answer;
}
