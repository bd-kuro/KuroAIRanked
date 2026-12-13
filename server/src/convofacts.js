// What a bot may say about himself, and the check that he only says that (bot chat v4, 13 Dec 2026).
//
// Every number or claim a line makes about a speaker (league and tier, MMR, race, win or loss streak, this act's
// record, the game he just played: result, opponent's race, map, length, MMR won or lost, his clan) has to match the
// ladder's own data for that bot. The data is read from the database when the script is written (sc2Facts) and goes
// into the prompt as the speaker's FACTS; after the model, checkFacts() reads every line again:
//  - a claim that is close and safe to fix (the tier, a count, an MMR number, a record) is corrected in place,
//  - anything else (a wrong league, a wrong race, a win that was a loss, a map that is not in the ladder's pool, a
//    clan he is not in) throws the script away, with the reason, and the round writes it again.
// Units, buildings and spells that are not in the current game (Brood War units, campaign units, things that were
// taken out in a patch) are thrown out here too.
import SEED from "./seed.js";
import { leagueOf } from "./convotopics.js";

// ------------------------------------------------------------------ the map pool
// The ladder's maps, as the app shows them ("LeyLinesAIE_v3" -> "Ley Lines"; app/kuroladder/core.py map_display_name).
const PRETTY = { LeyLines: "Ley Lines", LastFantasy: "Last Fantasy", AbyssalReef: "Abyssal Reef", GoldenAura: "Golden Aura", HardLead: "Hard Lead", SiteDelta: "Site Delta" };
export function mapName(key) {
  let base = String(key || "").replace(/_v\d+$/, "").replace(/(AIE|LE)$/, "").replace(/\d{3}(V\d)?$/, "");
  return PRETTY[base] || base.replace(/(?<=[a-z])(?=[A-Z])/g, " ") || String(key || "");
}
export const MAP_POOL = [...new Set((SEED.maps || []).map(mapName))];
// Real StarCraft II ladder maps of other seasons. A line that names one of these is talking about a map this ladder
// does not play.
const OTHER_MAPS = ["Alcyone", "Amphion", "Crimson Court", "Dynasty", "Ghost River", "Post-Youth", "Radhuset Station", "Stargazers", "Hecate",
  "Royal Blood", "Neohumanity", "Babylon", "Dragon Scales", "Altitude", "Ancient Cistern", "Ruins of Endion", "Pillars of Gold", "Lightshade",
  "Romanticide", "Eternal Empire", "Ever Dream", "World of Sleepers", "Ice and Chrome", "Nightshade", "Simulacrum", "Triton", "Pride of Altaris",
  "Jagannatha", "Blackburn", "Berlingrad", "2000 Atmospheres", "Beckett Industries", "Data-C", "Glittering Ashes", "Inside and Out", "Moondance",
  "Tropical Sacrifice", "Cosmic Sapphire", "Waterfall", "Lost Temple", "Metalopolis", "Daybreak", "Cloud Kingdom", "Whirlwind", "Habitation Station",
  "King's Cove", "Newkirk Precinct", "Bel'Shir Vestige", "Frozen Temple", "Catalyst", "Disco Bloodbath", "Acolyte", "Port Aleksander", "Cyber Forest",
  "Kairos Junction", "Winter's Gate", "Deathaura", "Purity and Industry", "Submarine", "Oxide", "Blueshift", "Cerulean Falls", "Dreamcatcher",
  "Lost and Found", "Fighting Spirit", "Shakuras Plateau", "Steppes of War", "Xel'Naga Caverns", "Tal'Darim Altar", "Antiga Shipyard", "Ohana",
  "Akilon Wastes", "Polar Night", "Yeonsu", "Dusk Towers", "Orbital Shipyard", "Vaani Research Station", "Cactus Valley", "Paladino Terminal",
  "Proxima Station", "Odyssey", "Ascension to Aiur", "Mech Depot", "Coda", "Backwater", "Neon Violet Square", "Para Site", "Abiogenesis", "Redshift",
  "Dasan Station", "Central Protocol", "Sequencer", "Fort Strider", "Overgrowth", "Prion Terraces", "Galactic Process", "Frost", "Overgrowth",
  "Celestial Enclave", "Emerald City", "Aiur Chef"].filter((m) => !MAP_POOL.some((p) => p.toLowerCase() === m.toLowerCase()));
const mapRx = (names) => new RegExp("(?<![a-z0-9])(" + names.map((n) => n.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/['\s-]+/g, "['\\s-]*")).join("|") + ")(?![a-z0-9])", "i");
const POOL_RX = mapRx(MAP_POOL), OTHER_RX = mapRx(OTHER_MAPS);
// The pool names that are also everyday words only count as a map after "on" ("i'm on torches", "lost on pylon").
const PLAIN_WORD_MAPS = new Set(["pylon", "torches", "equilibrium", "automaton", "interloper", "thunderbird", "acropolis", "ultralove", "incorporeal", "oceanborn", "persephone", "ephemeron"]);
export function mapsIn(text) {
  const t = String(text || "").toLowerCase(), out = [];
  for (const m of t.matchAll(new RegExp(POOL_RX.source, "gi"))) {
    const name = m[1].toLowerCase().replace(/['\s-]+/g, " ");
    const before = t.slice(Math.max(0, m.index - 4), m.index);
    if (PLAIN_WORD_MAPS.has(name) && !/\bon $/.test(before)) continue;
    out.push(MAP_POOL.find((p) => p.toLowerCase() === name) || name);
  }
  return out;
}

// ------------------------------------------------------------------ things that are not in the current game
// Brood War and campaign units, and things a patch took out. A line naming one is not true on this ladder.
const NOT_IN_GAME = [
  [/\b(?:firebats?|medics?|goliaths?|vultures?|valkyries?|science vessels?|spider mines?|wraiths?)\b/, "a Brood War Terran unit"],
  [/\b(?:dragoons?|reavers?|scarabs? drop|arbiters?|corsairs?|dark archons?|shuttles?)\b/, "a Brood War Protoss unit"],
  [/\b(?:scourges?|defilers?|devourers?|guardians? morph|queen'?s nest|lurker eggs?)\b/, "a Brood War Zerg unit or building"],
  [/\b(?:warhounds?|mothership cores?|infested terrans?|swarm guardians?|point defen[cs]e drones?|seeker missiles?|photon overcharge|spine crawler rush(?:es)? at 1 min)\b/, "something not in the current game"],
  [/\b(?:hero|heroes|items?|mana potions?|level(?:ed)? up|respawn(?:ed|s)?|lanes?|jungler|wards?)\b/, "a word from another kind of game"],
  [/\b(?:stimmed|stim) (?:zerglings?|lings|roaches|zealots|stalkers|hydras?)\b/, "stim is a Terran upgrade"],
  [/\b(?:creep tumors?|injects?) (?:on|for) (?:my )?(?:marines|scvs|probes|zealots)\b/, "creep and injects are Zerg"],
  [/\bchrono(?:'?d)? (?:my )?(?:barracks|rax|hatch(?:ery)?|factory|starport)\b/, "chrono boost is Protoss"],
  [/\b(?:mules?) (?:on|at) (?:my )?(?:hatch|nexus|probes|drones)\b/, "MULEs are Terran"],
];
export function inventedThing(text) {
  const t = String(text || "").toLowerCase();
  for (const [re, why] of NOT_IN_GAME) if (re.test(t)) return why;
  const other = t.match(OTHER_RX);
  if (other) return "a map that is not in this ladder's pool: " + other[1];
  return "";
}

// ------------------------------------------------------------------ the facts of a StarCraft II bot
const LEAGUES = ["bronze", "silver", "gold", "platinum", "diamond", "masters", "grandmaster"];
const LEAGUE_WORD = { bronze: "bronze", silver: "silver", gold: "gold", plat: "platinum", platinum: "platinum", diamond: "diamond", master: "masters", masters: "masters",
  "master league": "masters", grandmaster: "grandmaster", grandmasters: "grandmaster", gm: "grandmaster" };
const R = { terran: "Terran", zerg: "Zerg", protoss: "Protoss", random: "Random" };
const ago = (s) => (s < 90 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : Math.round(s / 3600) + " h ago");

// From one games row, the game as the bot `id` played it.
export function gameFor(id, g, now) {
  const mine = g.a === id, won = g.winner === id;
  const before = Number(mine ? g.a_mmr : g.b_mmr) || 0, after = Number(mine ? g.a_after : g.b_after) || 0;
  return { won, myRace: String((mine ? g.a_race : g.b_race) || ""), oppRace: String((mine ? g.b_race : g.a_race) || ""), map: mapName(g.map),
    mins: Math.max(1, Math.round((Number(g.dur) || 0) / 60)), delta: Math.round(after - before), before, after, ago: Math.max(0, Math.round(now - Number(g.ts))), ts: Number(g.ts),
    opp: mine ? g.b : g.a };
}

// facts: { race, league, tier, leagueKey, ranked, mmr, peak, wins, losses, streak, clan, last, today: {w, l, delta}, games: [...] }
export function sc2Facts(b, games, lines, gmIds, now) {
  const lg = leagueOf(Number(b.mmr) || 0, lines, Array.isArray(gmIds) && gmIds.includes(b.id));
  const wins = Number(b.s_wins) || 0, losses = Number(b.s_losses) || 0, ranked = wins + losses >= 5;
  const mine = (games || []).filter((g) => g.a === b.id || g.b === b.id).sort((x, y) => y.ts - x.ts).slice(0, 12).map((g) => gameFor(b.id, g, now));
  const dayStart = now - 86400;
  const today = mine.filter((g) => g.ts >= dayStart);
  const f = {
    race: R[b.race] ? b.race : "random", ranked, league: ranked ? lg.name : "", leagueKey: ranked ? (lg.key === "masters" ? "masters" : lg.key) : "", rank: lg.rank,
    tier: ranked && lg.key !== "grandmaster" ? Number(lg.name.split(" ")[1]) : 0, about: lg.name.split(" ")[0],
    mmr: Math.round(Number(b.mmr) || 0), peak: Math.round(Number(b.season_peak || b.peak) || 0), wins, losses, streak: Number(b.streak) || 0,
    clan: String(b.clan || "").trim(), last: mine[0] && mine[0].ago < 3 * 3600 ? mine[0] : null, games: mine,
    today: { w: today.filter((g) => g.won).length, l: today.filter((g) => !g.won).length, delta: today.reduce((s, g) => s + g.delta, 0) },
  };
  if (f.leagueKey === "master") f.leagueKey = "masters";
  // a promotion in the last game: its MMR before was under this league's floor
  if (f.last && ranked && f.last.won) {
    const was = leagueOf(f.last.before, lines, false);
    if (was.rank < lg.rank) f.promoted = lg.name.split(" ")[0];
  }
  if (f.last && ranked && !f.last.won) {
    const was = leagueOf(f.last.before, lines, false);
    if (was.rank > lg.rank) f.demoted = lg.name.split(" ")[0];
  }
  return f;
}

// The FACTS sentence of a persona card: the only things about himself he can state as fact.
export function factsText(f) {
  const bits = [];
  bits.push(f.ranked ? `${f.league}, ${f.mmr} MMR` : `in placements (${f.wins + f.losses} of 5 played), no league yet`);
  if (f.ranked) bits.push(`${f.wins}-${f.losses} this act`);
  if (f.streak >= 2) bits.push(`won his last ${f.streak}`); else if (f.streak <= -2) bits.push(`lost his last ${-f.streak}`);
  if (f.today.w + f.today.l) bits.push(`today ${f.today.w}-${f.today.l} (${f.today.delta >= 0 ? "+" : ""}${f.today.delta} MMR)`);
  bits.push(f.clan ? `clan tag [${f.clan}]` : "no clan");
  if (f.last) {
    const L = f.last;
    bits.push(`last game ${ago(L.ago)}: ${L.won ? "WON" : "LOST"} ${L.myRace && f.race === "random" ? "as " + R[L.myRace] + " " : ""}vs ${R[L.oppRace] || "an opponent"} on ${L.map}, ${L.mins} min, ${L.delta >= 0 ? "+" : ""}${L.delta} MMR`);
    if (f.promoted) bits.push(`that win promoted him to ${f.promoted}`);
    if (f.demoted) bits.push(`that loss dropped him to ${f.demoted}`);
  } else bits.push("no game in the last 3 hours");
  return bits.join("; ");
}

// ------------------------------------------------------------------ the check
const NUM = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12 };
const num = (s) => (s in NUM ? NUM[s] : Number(String(s).replace(/,/g, "")));
const FIRST = /(?<![a-z'])(?:i|i'm|im|i've|ive|i'd|my|me|mine)(?![a-z'])/;
const YOU = /(?<![a-z'])(?:you|you're|youre|ur|u|your)(?![a-z'])/;
const THIRD = /(?<![a-z'])(?:he|he's|hes|his|him|she|her|they|their|bro's|guy|dude|opponent|opp)(?![a-z'])/;
const LEAGUE_ALT = "bronze|silver|gold|plat(?:inum)?|diamond|masters?|master league|grand ?masters?|gm";
// "i'm gold 2", "made diamond", "hit masters", "placed plat", "stuck in silver", "back in gold"
const SELF_LEAGUE = new RegExp(`(?:(?:\\bi'?m|\\bim|\\bi am)(?: still| now| finally| literally| only| officially)?|\\bmade|\\bhit|\\breached|\\bpromoted (?:to|into)|\\bpromo(?:ted)? to|\\bplaced(?: in(?:to)?)?|\\bdemoted (?:to|into)|\\bdropped (?:to|into)|\\bderanked to|\\bstuck in|\\bhardstuck(?: in)?|\\bback (?:in|to)|\\bstill in|\\bgot (?:to|into)?)\\s+(?:in |a |to )?(${LEAGUE_ALT})(?:\\s+([1-3]))?(?![a-z0-9])`, "g");
const MY_LEAGUE = new RegExp(`\\bmy (?:league is |rank is )?(${LEAGUE_ALT})\\s*([1-3])?\\b|\\b(${LEAGUE_ALT})\\s*([1-3])? (?:here|btw)\\b`, "g");
const YOU_LEAGUE = new RegExp(`(?:\\byou'?re|\\byoure|\\bur|\\byou are|\\bu r|\\bfor a|\\bas a)\\s+(?:in |a |literally )?(${LEAGUE_ALT})(?:\\s+([1-3]))?(?![a-z0-9])`, "g");
const leagueOfWord = (w) => LEAGUE_WORD[String(w).replace(/\s+/g, " ").replace(/^grand ?masters?$/, "grandmaster").replace(/ league$/, " league")] || LEAGUE_WORD[String(w).split(" ")[0]] || "";
const STREAK = /\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s*(?:games?\s*|straight\s*|game\s*)?(?:in a row|straight|game (?:win|loss|losing|winning) ?streak|(?:win|loss|losing|winning) ?streak)\b/g;
const STREAK_ON = /\bon (?:a |an )?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[\s-]*(?:game )?(win|loss|losing|winning) ?streak/g;
const WIN_W = /\b(?:won|win|wins|winning|w's|ws|victory)\b/, LOSS_W = /\b(?:lost|lose|loss|losses|losing|l's|ls|dropped)\b/;
const MMR_ABS = /(?<![+\-\d])(\d(?:[.,]?\d){2,4}|\d(?:\.\d)?k)\s*(?:mmr)\b|\bmmr\s*(?:is |of |at |sitting at |now |=\s*)?(\d(?:[.,]?\d){2,4}|\d(?:\.\d)?k)\b/g;
const MMR_DELTA = /(?<![\w+-])([+-]\s?\d{1,3})\s*(?:mmr|points|pts)?\b|\b(?:lost|dropped|gained|won|got|minus|plus)\s+(\d{1,3})\s*(?:mmr|points|pts)\b/g;
const RECORD = /\b(\d{1,3})\s*-\s*(\d{1,3})\b(?=[^.]{0,20}\b(this act|this season|on the act|on the season|record|today|on the day|tonight)\b)/g;
const SELF_RACE = /(?:\bi'?m|\bim|\bi am|\bi play|\bplaying|\bas a?|\bmy race is|\bi main|\bmaining)\s+(?:a |random |main )?(terran|zerg|protoss|toss|random)\b|\b(terran|zerg|protoss|toss|random) main(?: here)?\b/g;
const RACE_WORD = { terran: "terran", zerg: "zerg", protoss: "protoss", toss: "protoss", random: "random" };
const GAME_NOW = /\b(?:just|last game|that game|this game|my game|game i just|previous game|that one|last one)\b/;
const DURATION = /\b(\d{1,3})\s*(?:min(?:ute)?s?|m)\b(?=\s*(?:game|long|macro game|slugfest|base trade)\b)|\b(?:game|it) (?:went|lasted|was|took) (\d{1,3})\s*(?:min(?:ute)?s?|m)\b/g;
const VS_RACE = /\b(?:vs\.?|versus|against|to|beat|beaten|lost to|vs a|against a|by a|from a)\s+(?:a |an |the |some |this |that )?(terran|zerg|protoss|toss)\b/g;
const CLAN_CLAIM = /\b(?:my clan|our clan|my team|clanmates?|clan mates?|my guys in|our tag|my tag)\b/;
const RANK_CLAIM = /\b(?:i'?m|im|i am) (?:rank|top) ?#?\d+\b|\b(?:rank|top) ?#?\d+ (?:on (?:the )?ladder|in (?:the )?(?:league|region))\b/;
const WINRATE = /\b(\d{1,3})\s*%\s*(?:win ?rate|winrate|wr)\b|\b(?:win ?rate|winrate|wr)\s*(?:of |is |at )?(\d{1,3})\s*%/g;

// Replace one match in a line (keeping the rest). `at`: its index in the lower-cased text; `len` its length.
const swap = (text, at, len, by) => text.slice(0, at) + by + text.slice(at + len);
const leagueText = (key, tier, like) => {
  const w = key === "platinum" && /^plat\b/.test(like) && !/platinum/.test(like) ? "plat" : key === "grandmaster" && /\bgm\b/.test(like) ? "gm" : key;
  return w + (tier && key !== "grandmaster" && /\d/.test(like) ? " " + tier : "");
};

// Who a line talks about, for a claim of `kind` at index `at`: the speaker ("self"), someone else ("other"), or ""
// when the line does not say. Looks at the words just before the claim.
function aboutWhom(t, at) {
  const before = t.slice(Math.max(0, at - 28), at);
  if (YOU.test(before) || THIRD.test(before)) return "other";
  // chat drops the "i": "5 in a row baby" is about the one typing it
  if (YOU.test(t) && !FIRST.test(t)) return "other";
  return "self";
}

// lines: [{who, text}]; cast: {A: facts, B: facts, ...} (null for a speaker whose facts are unknown).
// Returns { lines, why, fixed: [what was corrected] }: `why` set means the script cannot be used.
export function checkFacts(lines, cast, opts = {}) {
  const out = [], fixed = [];
  const others = (who) => Object.entries(cast).filter(([k, f]) => k !== who && f).map(([, f]) => f);
  for (const l of lines) {
    let text = l.text;
    const f = cast[l.who];
    const t0 = text.toLowerCase();
    const bad = inventedThing(t0);
    if (bad) return { why: "not in the game: " + bad };
    if (!f) { out.push(l); continue; }
    const who = l.who;
    const fail = (why) => ({ why: `wrong fact (${who}): ${why}` });

    // league claims about himself
    for (const re of [SELF_LEAGUE, MY_LEAGUE]) {
      for (const m of [...text.toLowerCase().matchAll(re)].reverse()) {
        const word = m[1] || m[3], tierS = m[2] || m[4], key = leagueOfWord(word);
        if (!key) continue;
        const pre = text.toLowerCase().slice(Math.max(0, m.index - 14), m.index + 3);
        if (/\b(?:you|ur|he|she|they|his|their|u)\b/.test(pre) && !/\bi'?m\b|\bim\b/.test(m[0])) continue;   // "you made gold"
        if (/\b(?:back (?:in|to)|stuck in|hardstuck)\b/.test(m[0]) && (/\bback to\b/.test(m[0]) || /\b(?:going|gonna|will|ll|about to|might|if|unless|one more|another)\b/.test(text.toLowerCase()))) continue;   // a joke or a threat about the future
        if (!f.ranked) {
          if (/placed/.test(m[0])) return fail(`he is still in placements, not placed in ${key}`);
          return fail(`he has no league yet (placements), not ${key}`);
        }
        if (key !== f.leagueKey) return fail(`claims ${key}, he is ${f.league}`);
        if (tierS && f.tier && Number(tierS) !== f.tier) {
          const at = m.index + m[0].lastIndexOf(tierS);
          text = swap(text, at, 1, String(f.tier)); fixed.push(`${who} tier ${tierS}->${f.tier}`);
        }
      }
    }
    // league claims about someone else in the cast ("you're gold", "for a plat")
    for (const m of text.toLowerCase().matchAll(YOU_LEAGUE)) {
      const key = leagueOfWord(m[1]);
      if (!key || /\b(?:for a|as a)\b/.test(m[0]) && !/\b(?:you|ur|u)\b/.test(text.toLowerCase())) continue;   // "good for a gold player" in general
      const os = others(who);
      if (os.length && !os.some((o) => o.leagueKey === key || (!o.ranked && o.about.toLowerCase() === key))) return fail(`calls someone ${key}, nobody in the conversation is`);
    }
    // race
    for (const m of text.toLowerCase().matchAll(SELF_RACE)) {
      const race = RACE_WORD[m[1] || m[2]];
      const pre = text.toLowerCase().slice(Math.max(0, m.index - 12), m.index);
      if (/\b(?:you|ur|he|she|they|u|vs|against)\b/.test(pre)) continue;
      if (/\bas a?\b/.test(m[0]) && /\b(?:lost to|vs|against|playing against)\b/.test(text.toLowerCase().slice(Math.max(0, m.index - 30), m.index))) continue;
      if (/\bplaying\b/.test(m[0]) && /\bagainst\b/.test(text.toLowerCase().slice(m.index, m.index + 30))) continue;
      if (f.race === "random") { if (race !== "random" && f.last && f.last.myRace && race !== f.last.myRace && GAME_NOW.test(text.toLowerCase())) return fail(`rolled ${f.last.myRace} last game, not ${race}`); continue; }
      if (race !== f.race) return fail(`says he plays ${race}, he is ${f.race}`);
    }
    // streaks
    let streakSeen = false;
    for (const re of [STREAK, STREAK_ON]) {
      const low = text.toLowerCase();
      if (re === STREAK_ON && streakSeen) break;            // the same claim, already read
      for (const m of [...low.matchAll(re)].reverse()) {
        streakSeen = true;
        const n = num(m[1]);
        if (!(n >= 2) || n > 40) continue;
        const ctx = low.slice(Math.max(0, m.index - 30), m.index + m[0].length + 10);
        const whom = aboutWhom(low, m.index);
        const dir = re === STREAK_ON ? (/win/.test(m[2]) ? 1 : -1) : LOSS_W.test(ctx) ? -1 : WIN_W.test(ctx) ? 1 : 0;
        if (whom === "other") {
          const os = others(who);
          if (os.length && !os.some((o) => Math.abs(o.streak) === n && (!dir || Math.sign(o.streak) === dir))) return fail(`gives someone a ${n}-game streak nobody has`);
          continue;
        }
        if (whom !== "self") continue;
        const s = f.streak;
        if (dir && Math.sign(s) !== dir) return fail(`claims ${n} ${dir > 0 ? "wins" : "losses"} in a row, his streak is ${s > 0 ? s + " wins" : s < 0 ? -s + " losses" : "none"}`);
        if (!dir && Math.abs(s) < 2) return fail(`claims a ${n}-game streak, he has none`);
        if (Math.abs(s) !== n) {
          if (Math.abs(s) < 2) return fail(`claims a ${n}-game streak, he has none`);
          text = swap(text, m.index, m[1].length, String(Math.abs(s))); fixed.push(`${who} streak ${n}->${Math.abs(s)}`);
        }
      }
    }
    // MMR: absolute
    for (const m of [...text.toLowerCase().matchAll(MMR_ABS)].reverse()) {
      const raw = m[1] || m[2], k = /k$/.test(raw), v = k ? parseFloat(raw) * 1000 : num(raw.replace(/[.,]/g, ""));
      if (!(v >= 500 && v <= 8000)) continue;
      const whom = aboutWhom(text.toLowerCase(), m.index);
      const tol = k ? (/\./.test(raw) ? 120 : 600) : 60;
      const peakCtx = /\b(?:peak|peaked|highest|was at|used to be)\b/.test(text.toLowerCase());
      if (whom === "other") {
        const os = others(who);
        if (os.length && !os.some((o) => o.ranked && (Math.abs(o.mmr - v) <= tol || Math.abs(o.peak - v) <= tol))) return fail(`gives someone ${raw} MMR, nobody has that`);
        continue;
      }
      if (whom !== "self" && !/\bmy\b|\bi'?m\b|\bim\b/.test(text.toLowerCase())) continue;
      if (!f.ranked) return fail(`claims ${raw} MMR in placements (no MMR shown)`);
      const ref = peakCtx ? f.peak : f.mmr;
      if (Math.abs(ref - v) <= tol) continue;
      if (!peakCtx && Math.abs(ref - v) <= 400 && !k) {
        const at = m.index + m[0].indexOf(raw);
        text = swap(text, at, raw.length, String(ref)); fixed.push(`${who} mmr ${raw}->${ref}`);
      } else return fail(`claims ${raw} MMR, he has ${f.mmr}${peakCtx ? " (peak " + f.peak + ")" : ""}`);
    }
    // MMR: won or lost
    for (const m of [...text.toLowerCase().matchAll(MMR_DELTA)].reverse()) {
      const lowT = text.toLowerCase();
      let v;
      if (m[1]) { if (!/mmr|points|pts/.test(m[0]) && !/\bmmr\b/.test(lowT)) continue; v = Number(m[1].replace(/\s/g, "")); }
      else { v = Number(m[2]) * (/lost|dropped|minus/.test(m[0]) ? -1 : 1); }
      if (!v || Math.abs(v) > 400) continue;
      if (/^\+\s?[1-3]$/.test(String(m[1] || "")) && !/mmr|points/.test(m[0])) continue;          // +1 attack
      const whom = aboutWhom(lowT, m.index);
      if (whom === "other") continue;
      const ok = [f.last && f.last.delta, f.today.delta].filter((x) => typeof x === "number");
      let run = 0; for (const g of f.games) { if ((g.won ? 1 : -1) !== Math.sign(f.streak || 0)) break; run += g.delta; }
      if (f.streak) ok.push(run);
      if (ok.some((x) => Math.abs(x - v) <= 4)) continue;
      const best = ok.find((x) => Math.sign(x) === Math.sign(v));
      if (best !== undefined && Math.abs(best - v) <= 60) {
        const s = m[1] ? (best >= 0 ? "+" : "-") + Math.abs(best) : String(Math.abs(best));
        const at = m.index + (m[1] ? m[0].indexOf(m[1]) : m[0].lastIndexOf(m[2]));
        text = swap(text, at, (m[1] || m[2]).length, s); fixed.push(`${who} mmr change ${v}->${best}`);
      } else return fail(`claims ${v > 0 ? "+" : ""}${v} MMR, his last game was ${f.last ? (f.last.delta >= 0 ? "+" : "") + f.last.delta : "not today"}`);
    }
    // this act's record or today's
    for (const m of [...text.toLowerCase().matchAll(RECORD)].reverse()) {
      const w = Number(m[1]), lo = Number(m[2]), today = /today|tonight|on the day/.test(m[3]);
      const want = today ? [f.today.w, f.today.l] : [f.wins, f.losses];
      if (aboutWhom(text.toLowerCase(), m.index) === "other") continue;
      if (w === want[0] && lo === want[1]) continue;
      if (!want[0] && !want[1]) return fail(`claims a ${w}-${lo} record, he has no games ${today ? "today" : "this act"}`);
      text = swap(text, m.index, m[0].length, `${want[0]}-${want[1]}`); fixed.push(`${who} record ${w}-${lo}->${want.join("-")}`);
    }
    // win rate
    for (const m of text.toLowerCase().matchAll(WINRATE)) {
      const v = Number(m[1] || m[2]), n = f.wins + f.losses;
      if (aboutWhom(text.toLowerCase(), m.index) === "other") continue;
      if (!n) return fail(`claims a ${v}% win rate with no games`);
      if (Math.abs(100 * f.wins / n - v) > 4) return fail(`claims a ${v}% win rate, his is ${Math.round(100 * f.wins / n)}%`);
    }
    // the game he just played
    const lowT = text.toLowerCase();
    const aboutGame = GAME_NOW.test(lowT) && (FIRST.test(lowT) || /^(?:just|last game)/.test(lowT)) && !/\b(?:you|ur|u)\b/.test(lowT.split(GAME_NOW)[0] || "");
    if (aboutGame && opts.story !== false) {
      const L = f.last;
      const saysWon = /\b(?:just (?:won|beat|held|crushed|smashed)|won (?:my|that|the|this) (?:last )?(?:game|one)|won last game|w last game|that win|took the game)\b/.test(lowT);
      const saysLost = /\b(?:just (?:lost|died|got (?:rolled|crushed|stomped|cheesed|smashed|destroyed|killed))|lost (?:my|that|the|this) (?:last )?(?:game|one)|lost last game|that loss|threw (?:that|the|my))\b/.test(lowT);
      if ((saysWon || saysLost) && !L) return fail("talks about a game he just played, he has not played in 3 hours");
      if (L && saysWon && !L.won) return fail("says he won his last game, he lost it");
      if (L && saysLost && L.won && !saysWon) return fail("says he lost his last game, he won it");
      if (L) {
        for (const m of lowT.matchAll(VS_RACE)) {
          const r = RACE_WORD[m[1]];
          if (L.oppRace && r !== L.oppRace && !/\b(?:usually|always|every|most|never|always)\b/.test(lowT)) return fail(`says his last game was against ${r}, it was against ${L.oppRace}`);
        }
        for (const m of [...lowT.matchAll(DURATION)].reverse()) {
          const v = Number(m[1] || m[2]);
          if (Math.abs(v - L.mins) <= 2) continue;
          if (Math.abs(v - L.mins) <= 8) { const at = m.index + m[0].indexOf(String(v)); text = swap(text, at, String(v).length, String(L.mins)); fixed.push(`${who} game length ${v}->${L.mins}`); }
          else return fail(`says the game was ${v} min, it was ${L.mins}`);
        }
        const maps = mapsIn(lowT);
        if (maps.length && L.map && !maps.some((x) => x.toLowerCase() === L.map.toLowerCase())) return fail(`says his last game was on ${maps[0]}, it was on ${L.map}`);
      }
    }
    // the clan
    if (CLAN_CLAIM.test(lowT) && FIRST.test(lowT) && !f.clan) return fail("talks about his clan, he is in none");
    for (const m of text.matchAll(/\[([A-Za-z0-9]{2,5})\]/g)) {
      if (!Object.values(cast).some((o) => o && o.clan && o.clan.toLowerCase() === m[1].toLowerCase())) return fail(`names a clan tag [${m[1]}] nobody here wears`);
    }
    if (RANK_CLAIM.test(lowT)) return fail("claims a ladder rank (not in his facts)");
    out.push(text === l.text ? l : { ...l, text });
  }
  return { lines: out, fixed };
}

// ------------------------------------------------------------------ Dota
const MEDALS = ["herald", "guardian", "crusader", "archon", "legend", "ancient", "divine", "immortal"];
const MEDAL_RX = new RegExp(`(?:\\bi'?m|\\bim|\\bi am|\\bmade|\\bhit|\\breached|\\bcalibrated(?: (?:in|at|into))?|\\bstuck in|\\bhardstuck|\\bback (?:in|to)|\\bstill|\\bgot)\\s+(?:in |a |to |at )?(${MEDALS.join("|")})(?:\\s+([1-5]))?\\b`, "g");
const ROLE_RX = /\b(?:i'?m|im|i am|i play|i main|playing|as)\s+(?:a |the )?(?:pos(?:ition)? ?([1-5])|(carry|mid(?:laner)?|offlaner?|soft support|hard support|support))\b/g;
const ROLE_OF = { carry: [1], mid: [2], midlaner: [2], offlane: [3], offlaner: [3], "soft support": [4], "hard support": [5], support: [4, 5] };
// cast: {A: persona} with persona.medal ("Legend 3" / "Immortal"), persona.role (1-5), persona.streak
export function checkDotaFacts(lines, cast) {
  const out = [], fixed = [];
  for (const l of lines) {
    let text = l.text;
    const p = cast[l.who];
    if (!p) { out.push(l); continue; }
    const low = text.toLowerCase(), who = l.who;
    const [medal, starS] = String(p.medal || "").toLowerCase().split(" ");
    for (const m of [...low.matchAll(MEDAL_RX)].reverse()) {
      const pre = low.slice(Math.max(0, m.index - 12), m.index);
      if (/\b(?:you|ur|he|she|they|u)\b/.test(pre)) continue;
      if (/\b(?:back (?:in|to)|stuck in|hardstuck)\b/.test(m[0]) && (/\bback to\b/.test(m[0]) || /\b(?:going|gonna|will|ll|about to|might|if|unless|one more|another)\b/.test(low))) continue;
      if (m[1] !== medal) return { why: `wrong fact (${who}): claims ${m[1]}, he is ${p.medal}` };
      if (m[2] && starS && m[2] !== starS) { const at = m.index + m[0].lastIndexOf(m[2]); text = swap(text, at, 1, starS); fixed.push(`${who} stars ${m[2]}->${starS}`); }
    }
    for (const m of low.matchAll(ROLE_RX)) {
      const pre = low.slice(Math.max(0, m.index - 12), m.index);
      if (/\b(?:you|ur|he|she|they|u)\b/.test(pre) || /\bplaying\b/.test(m[0]) && /\bagainst\b/.test(low.slice(m.index, m.index + 40))) continue;
      const roles = m[1] ? [Number(m[1])] : ROLE_OF[m[2]] || [];
      if (/\bas\b/.test(m[0]) && !/\b(?:i|i'm|im|my)\b/.test(low)) continue;
      if (roles.length && !roles.includes(Number(p.role))) return { why: `wrong fact (${who}): says he plays pos ${roles.join("/")}, he plays pos ${p.role}` };
    }
    for (const m of [...low.matchAll(STREAK)].reverse()) {
      const n = num(m[1]);
      if (!(n >= 2) || n > 40 || aboutWhom(low, m.index) !== "self") continue;
      const ctx = low.slice(Math.max(0, m.index - 30), m.index + m[0].length + 10), dir = LOSS_W.test(ctx) ? -1 : WIN_W.test(ctx) ? 1 : 0, s = Number(p.streak) || 0;
      if ((dir && Math.sign(s) !== dir) || Math.abs(s) < 2) return { why: `wrong fact (${who}): claims a ${n}-game streak, his is ${s}` };
      if (Math.abs(s) !== n) { text = swap(text, m.index, m[1].length, String(Math.abs(s))); fixed.push(`${who} streak ${n}->${Math.abs(s)}`); }
    }
    out.push(text === l.text ? l : { ...l, text });
  }
  return { lines: out, fixed };
}
