// Who talks in a bot conversation and what about (convos.js writes the prompt from this).
//
// StarCraft II: the speakers are real bots from the shared ladder's roster, online at the time, with their own race,
// league, style of play, manner and background. Each one goes into the prompt as a short persona card, and the
// script carries the cast (bot id, name, race, league), so the app can give each part to that very bot.
// Dota 2: the Dota ladder lives in the app, not here, so the cast is a made-up persona (medal, role, heroes, manner)
// and the app gives the part to one of its own bots with that role and medal.
//
// Situations come in kinds (a question with a real answer, a game story, tilt, praise, banter, build talk, ...) so a
// run of conversations is not one sneer after another. Questions come with the answer's facts, written here, so the
// model gives a correct answer instead of a made-up one.

// ------------------------------------------------------------------ StarCraft II
export const RACE_NAME = { terran: "Terran", zerg: "Zerg", protoss: "Protoss", random: "Random" };
const LEAGUE_NAMES = ["Bronze", "Silver", "Gold", "Platinum", "Diamond", "Masters"];
export const DEFAULT_LINES = [1323, 2080, 2600, 2960, 3400, 4680, 5437];

// League and tier ("Gold 2"), as the ladder works them out (index.js leagueKey / tierOf): lines are the league floors.
export function leagueOf(mmr, lines, gm) {
  if (gm) return { name: "Grandmaster", key: "grandmaster", rank: 6 };
  const L = Array.isArray(lines) && lines.length === 7 ? lines : DEFAULT_LINES;
  let i = 0;
  while (i < 5 && mmr >= L[i + 1]) i++;
  const lo = L[i], hi = L[i + 1], pos = (mmr - lo) / ((hi - lo) / 3);
  const tier = pos < 1 ? 3 : pos < 2 ? 2 : 1;
  return { name: LEAGUE_NAMES[i] + " " + tier, key: LEAGUE_NAMES[i].toLowerCase(), rank: i };
}

// What each style of play means for each race, in words the model can use correctly.
const STYLE = {
  terran: {
    cheese: ["proxy reapers and early bunker rushes", "proxy factory hellion openers", "early marine and SCV all-ins"],
    allin: ["1-1-1 all-ins with tanks and banshees", "two-base marine tank pushes", "3-rax marine all-ins"],
    macro: ["three command centers into a big bio army", "fast expansions and a late maxed army", "MULEs and more bases than the opponent"],
    standard: ["reaper expand into bio with medivacs", "2-1-1 openers into marine, marauder, medivac", "bio with mines and tanks"],
    turtle: ["mech with siege tanks and planetary fortresses", "sky terran into battlecruisers", "walling everything and defending with tanks"],
    harass: ["hellion runbys and widow mine drops", "banshee and liberator harass", "medivac drops in two places at once"],
    timing: ["stim and +1 timings at about six minutes", "marine tank medivac timings", "cyclone and tank pushes"],
  },
  zerg: {
    cheese: ["12 pool ling floods", "proxy hatcheries and early lings", "early baneling busts"],
    allin: ["roach ravager all-ins", "ling bane all-ins", "two-base roach pushes"],
    macro: ["three hatcheries before the pool and very greedy drones", "maxing out on roach hydra", "taking bases nobody else would take"],
    standard: ["hatch, gas, pool into queens and lings", "ling bane with mutas", "roach hydra lurker"],
    turtle: ["queens and spines into brood lords", "swarm hosts and vipers in the late game", "spore forests and ultralisks"],
    harass: ["muta flocks and ling runbys", "nydus worms into the main", "drops with overlords"],
    timing: ["a roach timing around four and a half minutes", "hydra lurker pushes", "ling bane hydra timings"],
  },
  protoss: {
    cheese: ["cannon rushes", "proxy gateways", "proxy stargates with void rays"],
    allin: ["blink stalker all-ins", "four gates", "immortal sentry all-ins"],
    macro: ["fast third bases into carriers", "chargelot immortal archon off many bases", "skytoss with tempests and carriers"],
    standard: ["gateway expand into robo", "chargelot immortal archon", "stalker colossus"],
    turtle: ["shield batteries and cannons into skytoss", "disruptors and a mothership behind batteries", "carriers behind a wall of cannons"],
    harass: ["oracle and adept harass", "dark templar and warp prism play", "phoenix openers and prism drops"],
    timing: ["chargelot immortal timings", "two-base colossus pushes", "blink stalker timings"],
  },
};
const MANNER = {
  quiet: "says little, dry, short lines",
  friendly: "warm and helpful, laughs at himself, encourages people",
  neutral: "plain and matter-of-fact",
  meme: "jokes and wild exaggeration, never fully serious",
  salty: "complains a lot about balance and luck, but is funny about it",
  toxic: "cocky, trash talks and swears, quick to roast (never slurs)",
  tryhard: "serious about getting better, talks timings and numbers, a little smug",
};
const BACKGROUND = {
  grinder: "plays a lot of games every day",
  theory: "watches a lot of pro games and talks theory more than he plays",
  returning: "came back to the game after a few years away",
  rts_vet: "an old RTS player from long before StarCraft II",
  new: "new to StarCraft, still learning the basics",
  campaign: "came from the campaign, new to ladder",
  fps: "came from shooters: fast hands, shaky decisions",
  casual: "plays a few games after work",
  offrace: "is playing an off-race this act for fun",
};
// How much a player of each league knows (index into LEAGUE_NAMES, 6 = Grandmaster).
const KNOWS = ["knows very little, mixes up basics", "knows the basics, makes classic mistakes", "knows the standard builds roughly",
  "knows the standard builds, sloppy under pressure", "solid player who scouts and plans", "very good player, precise and confident", "one of the best on the ladder, calm and precise"];

const cap = (t) => t[0].toUpperCase() + t.slice(1);
// How he types. A bot's habits come from his manner and his id, so he types the same way in every conversation.
export const HABITS = ["types all lowercase, almost no punctuation", "drops apostrophes (im, dont, cant, thats)", "writes u and ur", "says ngl and tbh now and then",
  "says lol or lmao a lot", "says bro now and then", "swears casually (shit, damn, fuck)", "ends some lines with ... when annoyed", "types fast with small typos he never fixes",
  "uses gg, ez, rip, oof", "writes numbers as digits and shorthand (2base, 3rax, 1/1/1, +1)", "asks short questions back"];
const DOTA_HABIT = { "writes numbers as digits and shorthand (2base, 3rax, 1/1/1, +1)": "writes item and hero shorthand (bkb, aghs, deso, tp, am, pa)" };
export function voiceOf(id, manner, game = "sc2") {
  const n = Math.abs(Number(id) || 0), sw = (h) => (game === "dota" && DOTA_HABIT[h]) || h;
  const a = sw(HABITS[(n * 7) % HABITS.length]), b = sw(HABITS[(n * 13 + 5) % HABITS.length]);
  const habits = [...new Set([a, b])];
  if (manner === "toxic" && !habits.some((h) => /swears/.test(h))) habits.push(HABITS[6]);
  const extra = manner === "quiet" ? ["very short lines, often 1 to 5 words"] : manner === "tryhard" ? ["mostly proper words, numbers and timings"] : manner === "meme" ? ["a CAPS word now and then"] : [];
  return { text: extra.concat(habits).join("; "), habits };
}
// A persona card for one bot of the roster: { id, name, race, league, card, facts } (card is what the model reads).
// `facts` (convofacts.js sc2Facts) is what the ladder knows about him: the card says it, and the script is checked
// against it.
export function sc2Persona(b, lines, gmIds, rand = Math.random, facts = null) {
  const lg = leagueOf(Number(b.mmr) || 0, lines, Array.isArray(gmIds) && gmIds.includes(b.id));
  const ranked = (Number(b.s_wins) || 0) + (Number(b.s_losses) || 0) >= 5;
  const race = RACE_NAME[b.race] ? b.race : "random";
  const styles = race === "random" ? null : STYLE[race][b.style] || STYLE[race].standard;
  const plays = styles ? styles[Math.floor(rand() * styles.length)] : "whatever race the game gives him, and has opinions about all three";
  const streak = Number(b.streak) || 0;
  const now = streak >= 3 ? `on a ${streak}-game win streak` : streak <= -3 ? `has lost ${-streak} games in a row` : streak > 0 ? "won his last game" : streak < 0 ? "lost his last game" : "";
  // FACTS from elsewhere (a whisper from the private ladder: the app's own league lines) win over the roster's numbers
  if (facts && facts.label) { lg.name = facts.ranked ? facts.league : lg.name; lg.rank = Number.isInteger(facts.rank) ? facts.rank : lg.rank; }
  const isRanked = facts && facts.label ? facts.ranked : ranked;
  const leagueText = isRanked ? lg.name : "unranked, still in placements (about " + lg.name.split(" ")[0] + " level)";
  // a "new player" who is already in Diamond has learned fast; the card should not say he is still learning the basics
  const bg = (b.bg === "new" || b.bg === "campaign") && lg.rank >= 4 ? "started not long ago and climbed fast" : BACKGROUND[b.bg];
  const voice = voiceOf(b.id, b.manner);
  // (with FACTS on the card, the streak is said there, with the exact count)
  let card = `${leagueText} ${RACE_NAME[race]}. Plays ${plays}. ${cap(MANNER[b.manner] || MANNER.neutral)}. ${bg ? cap(bg) + "." : ""} ${cap(KNOWS[lg.rank])}.${now && !facts ? " Right now: " + now + "." : ""}`;
  card = card.replace(/\s+/g, " ").trim();
  const full = card + ` Types: ${voice.text}.` + (facts && facts.text ? ` FACTS: ${facts.text}.` : "");
  return { id: b.id, name: String(b.name || ""), race, league: lg.name, rank: lg.rank, ranked: isRanked, style: b.style, manner: b.manner, streak, talk: Number(b.talk) || 0.3,
    card: full, base: card, voice, facts: facts || null };
}

// Questions with the facts of a good answer: [asker's race][the race he has trouble with].
const ADVICE = {
  terran: {
    zerg: [["his marines keep getting wiped by banelings", "split the marines, bring widow mines or a couple of siege tanks, get stim and combat shield first, don't run onto creep blind"],
      ["ling runbys keep killing his SCVs", "wall the natural with depots and a bunker, keep a hellion or a widow mine at the mineral line, watch the minimap"],
      ["he can't beat ultralisks and brood lords late", "marauders and ghosts against ultras, vikings against brood lords, and trade armies before the zerg has hive tech"]],
    protoss: [["dark templar keep ending his games", "engineering bay and a missile turret in each mineral line when you scout a twilight council, save energy for scans"],
      ["he loses every fight against chargelot immortal archon", "ghosts with EMP, marauders against immortals, fight in the open with medivac boost, and drop their bases instead of fighting head on"],
      ["oracle harass kills his SCVs", "a missile turret in the main mineral line and a few marines at home, then keep making SCVs"]],
    terran: [["siege tank lines are impossible to break", "don't walk into sieged tanks: drop the side bases, use vikings or a scan for vision, flank with liberators"],
      ["early reaper or cyclone pressure", "a bunker at the natural, your own reaper to scout, and a cyclone if it is a cyclone opener"]],
  },
  zerg: {
    terran: [["the hellion runby kills his drones", "two queens and a few lings at home, a spine crawler by the mineral line, a roach warren if it is many hellions"],
      ["bio drops in two places at once", "spread lings around the map for vision, a spore and a spine per base, defend with queens and counterattack the terran main"],
      ["mech terran with tanks and thors", "never attack into the tank line, take more bases, vipers with brood lords or swarm hosts, ravager biles on tanks"]],
    protoss: [["oracles kill a pile of his drones", "a spore crawler in each mineral line as soon as you see a stargate, queens to the mineral line, walk drones away"],
      ["skytoss with carriers and void rays", "corruptors and vipers with parasitic bomb, hydras, and hit them before the fleet is big; deny their bases"],
      ["adepts shading into his mineral line", "queens and a few lings in the mineral line, move drones away, a spine at the natural"]],
    zerg: [["early ling bane fights feel like a coin flip", "a spine at the natural, extra queens, keep lings together and never chase into banes; scout their baneling nest"],
      ["roach wars in ZvZ", "scout their roach count with an overlord or a ling, get roach speed, take a third base only when it is safe"]],
  },
  protoss: {
    terran: [["widow mine drops kill his probes", "a shield battery and a cannon in each mineral line, an observer to spot mines, pull probes away when the drop lands"],
      ["he can't hold the six minute stim timing", "shield batteries at the natural, a colossus or disruptor, and don't be out of position; storm later"],
      ["reapers harass his probes early", "chase the reaper with a stalker or an adept, keep probes moving, get the cyber core on time"]],
    zerg: [["roach ravager all-ins at four minutes", "scout with a probe or an adept, wall the natural with shield batteries, immortals, pull probes only at the last moment"],
      ["he walks into lurkers every game", "an observer with the army, immortals or disruptors, and never walk into lurker range without detection"],
      ["ling runbys at his natural", "a full wall with a zealot in the gap, a battery or a cannon at the mineral line"]],
    protoss: [["blink stalker all-ins", "an observer to see it coming, shield batteries, immortals, and stay on the high ground"],
      ["oracle against adept openers in PvP", "keep a stalker at home, a battery in the mineral line, and don't chase the oracle with probes"]],
  },
};
// Build talk for a race: [what he wants to know, facts of a good answer].
const BUILDS = {
  terran: [["a simple standard opener", "reaper expand, then a 2-1-1 or 3-rax into bio with medivacs, and keep making SCVs from every CC"],
    ["bio or mech", "bio is the easier one to learn on ladder: marines, marauders, medivacs, mines; mech is slower and hard to play well"],
    ["how to stop forgetting MULEs", "put the orbital commands on one hotkey and drop a MULE every time the energy hits 50"]],
  zerg: [["a simple standard opener", "hatch, gas, pool, two queens, lings for safety, drones until about 40, then a third base"],
    ["when to stop droning", "when you scout something scary, or at about 66 drones on three or four bases"],
    ["how to keep up with injects", "put all hatcheries on one hotkey and inject in a fixed cycle, or keep one queen per hatchery"]],
  protoss: [["a simple standard opener", "gateway, gas, cyber core, natural, then a robo or a twilight council, chrono the probes"],
    ["skytoss or ground army", "ground with chargelot immortal archon is easier to control; skytoss is strong but slow to build and easy to punish"],
    ["how to use chrono boost", "chrono probes early, then the forge upgrades and the robo, never let it sit full"]],
};
// What happened in a game a player just played, by his race and the result. Each fits the result it is listed under
// (the game's real result, opponent's race, map and length come from his FACTS).
const STORIES = {
  terran: {
    won: ["a planetary fortress at his third held off the whole attack while he dropped the main", "a widow mine drop killed a pile of workers and he never looked back",
      "his tank line held a big attack and he counterattacked into a dead base", "two medivacs in the main kept the opponent busy for the whole game",
      "he held an early push by pulling SCVs to repair the bunker"],
    lost: ["he forgot to siege his tanks before the fight and the army melted", "he got supply blocked twice in the middle game and fell behind",
      "he lifted his command center to survive a lost game and got found anyway", "he lost his whole bio army running into a bad engagement",
      "the opponent's harass killed his SCVs while his army was across the map"],
  },
  zerg: {
    won: ["a nydus worm into the main while the opponent was attacking his base", "burrowed roaches waited under the ramp and won the fight",
      "baneling landmines on the path killed a whole group of units", "he out-droned the opponent and just remaxed twice", "a ling runby killed the opponent's third while the armies faced off"],
    lost: ["he got greedy with drones and died to the first push", "he forgot to make overlords and sat supply blocked", "his queens were out of position when the harass came",
      "he ran lings into a wall and lost them all", "he took the fight off creep and lost the whole army"],
  },
  protoss: {
    won: ["one psi storm hit most of the opposing army", "a warp prism with immortals cleaned out a mineral line", "dark templar in the main and the opponent had no detection for minutes",
      "he held with shield batteries and counterattacked", "chargelot immortal archon just walked over everything"],
    lost: ["he lost his whole stalker army to a bad blink", "he forgot an observer and walked into hidden units", "his probes died to harass while he was warping in units in the wrong place",
      "he floated a big bank and never spent it in time", "he moved out without his upgrades and lost the trade"],
  },
  any: { won: ["he was behind the whole game and held one big fight", "the opponent attacked into a bad position and he cleaned up"],
    lost: ["a wrong hotkey sent his army the wrong way", "he forgot to make workers for a few minutes"] },
};
const TILT = ["lost to the same build several times in a row", "threw a big lead by attacking into a bad position", "kept forgetting upgrades and got out-traded",
  "lost a game where he was far ahead because he never scouted the counterattack", "got out-macroed by someone who never attacked", "missed a timing by seconds and lost the game"];
const BANTER = [["which race is the easiest at their level", "different races"], ["which race is the most annoying to play against", "different races"],
  ["mirror matchups, love them or hate them", "same race"], ["who has it harder in this matchup", "different races"],
  ["the unit each of them hates facing most", "any"], ["the most overrated unit of their own race", "any"]];
const META = ["how many games a day they play and when they stop", "watching their own replays and what they find", "hotkeys and camera setups", "ladder anxiety before pressing find match",
  "taking a few days off and coming back better or worse", "the best way to practice macro", "the most satisfying unit to control", "their favourite map in the pool and why"];

// The situations, by kind. Each builds { kind, id, text, tone, min, max, n } from the cast it gets.
// `pick` chooses the cast from the bots on offer: [asker, answerer, ...].
export const SC2_KINDS = {
  advice: { weight: 4, min: 5, max: 8, tone: ["helpful, with a bit of teasing", "patient and friendly", "blunt but useful", "nerdy and precise"] },
  build: { weight: 2, min: 4, max: 7, tone: ["relaxed shop talk", "friendly disagreement with reasons", "nerdy and precise"] },
  story: { weight: 3, min: 4, max: 7, tone: ["funny, the others react", "proud and a little smug", "deadpan storytelling", "amazed and laughing"] },
  postgame: { weight: 4, min: 3, max: 6, tone: ["sporting, a bit of salt", "smug winner, sporting loser", "both laughing about it", "salty loser, gracious winner"] },
  session: { weight: 2, min: 3, max: 6, tone: ["late night chat", "tired and funny", "competitive"] },
  tilt: { weight: 2, min: 4, max: 7, tone: ["tilted but funny, gets sympathy and one real tip", "grumpy, a friend talks him down", "self-deprecating"] },
  praise: { weight: 2, min: 3, max: 6, tone: ["warm, with light ribbing", "hyped", "respectful"] },
  banter: { weight: 2, min: 4, max: 7, tone: ["playful trash talk between regulars", "mock serious", "dry and sarcastic"] },
  meta: { weight: 2, min: 4, max: 7, tone: ["relaxed late night talk", "curious and chatty", "deadpan"] },
  practice: { weight: 1, min: 3, max: 6, tone: ["friendly", "competitive and a bit cocky"] },
};
const pickOne = (a, rand) => a[Math.floor(rand() * a.length)];
const enemyOf = (race, rand) => (race === "random" ? pickOne(["terran", "zerg", "protoss"], rand) : race);

// One situation for this kind, with its cast chosen from `bots` (personas). null when the bots on offer don't fit.
export function sc2Situation(kind, bots, rand = Math.random, size = 2) {
  const pool = bots.slice();
  const take = (ok) => { const fit = pool.filter(ok); if (!fit.length) return null; const total = fit.reduce((s, b) => s + 0.2 + b.talk, 0); let r = rand() * total;
    for (const b of fit) { r -= 0.2 + b.talk; if (r <= 0) { pool.splice(pool.indexOf(b), 1); return b; } } const b = fit[fit.length - 1]; pool.splice(pool.indexOf(b), 1); return b; };
  const raceN = (b) => RACE_NAME[b.race];
  let cast, id, text;
  if (kind === "advice") {
    const A = take((b) => b.rank <= 4 && b.race !== "random");
    if (!A) return null;
    const B = take((b) => b.rank >= A.rank + 1 && b.race !== "random") || take((b) => b.rank >= A.rank && b.race !== "random");
    if (!B) return null;
    const vs = B.race !== A.race ? B.race : rand() < 0.5 ? A.race : pickOne(["terran", "zerg", "protoss"].filter((r) => r !== A.race), rand);
    const items = ADVICE[A.race][vs], k = Math.floor(rand() * items.length), [q, a] = items[k];
    id = `advice:${A.race}:${vs}:${k}`; cast = [A, B];
    text = `A (${raceN(A)}) asks for help: ${q} against ${RACE_NAME[vs]}. B ${B.race === vs ? "plays " + RACE_NAME[vs] + " himself and " : ""}answers with useful, correct advice: ${a}. A follows up with one more question or admits what he was doing wrong; B answers it. It ends with A thanking him or saying he will try it.`;
  } else if (kind === "build") {
    const A = take((b) => b.race !== "random");
    if (!A) return null;
    const B = take((b) => b.race === A.race && b.rank >= A.rank) || take((b) => b.race !== "random");
    if (!B) return null;
    const items = BUILDS[A.race], k = Math.floor(rand() * items.length), [q, a] = items[k];
    id = `build:${A.race}:${k}`; cast = [A, B];
    text = `A (${raceN(A)}) asks about ${q} for ${RACE_NAME[A.race]}. B${B.race === A.race ? " (also " + RACE_NAME[A.race] + ")" : " (" + raceN(B) + ", answering from the other side)"} gives his view: ${a}. They go back and forth once or twice with reasons, not insults.`;
  } else if (kind === "story") {
    // somebody who just played a game tells what happened in it (his real last game)
    const A = take((b) => b.facts && b.facts.last && b.facts.last.ago < 2400);
    if (!A) return null;
    const L = A.facts.last, res = L.won ? "won" : "lost";
    const myRace = A.race === "random" ? (L.myRace || "terran") : A.race;
    const items = ((STORIES[myRace] || {})[res] || []).concat(STORIES.any[res]), k = Math.floor(rand() * items.length);
    id = `story:${myRace}:${res}:${k}`; cast = [A];
    text = `A (${raceN(A)}) just ${res} a ${L.mins}-minute game against a ${RACE_NAME[L.oppRace] || "player"} on ${L.map} (${L.delta >= 0 ? "+" : ""}${L.delta} MMR). What happened in it: ${items[k]}. The others react and ask one question; A answers. A only has ${RACE_NAME[myRace]} units, the opponent only ${RACE_NAME[L.oppRace] || "his race's"} units. Say he ${res}; the map, the length and the MMR are optional, and only these.`;
  } else if (kind === "postgame") {
    // two bots who just played each other, in general chat after the game
    const ok = (b) => b.facts && b.facts.last && b.facts.last.ago < 1800 && pool.some((o) => o.id === b.facts.last.opp && o.facts && o.facts.last && o.facts.last.opp === b.id);
    const A = take(ok);
    if (!A) return null;
    const B = pool.find((o) => o.id === A.facts.last.opp);
    pool.splice(pool.indexOf(B), 1);
    const L = A.facts.last;
    id = `postgame:${L.won ? "w" : "l"}:${A.race}${B.race}`; cast = [A, B];
    text = `A and B just played each other on ${L.map}: ${L.won ? "A won" : "B won"} after ${L.mins} minutes (A was ${RACE_NAME[L.myRace] || raceN(A)}, B was ${RACE_NAME[L.oppRace] || raceN(B)}). They talk about it in general chat: a gg, what decided it (something that fits these races and a ${L.mins}-minute game), maybe a rematch. The winner can be smug or gracious, the loser salty or sporting, as their cards say. Nobody gets the result wrong.`;
  } else if (kind === "session") {
    // how the night is going, with the real numbers
    const A = take((b) => b.facts && b.facts.today && b.facts.today.w + b.facts.today.l >= 3);
    if (!A) return null;
    const B = take((b) => b.facts && b.facts.today && b.facts.today.w + b.facts.today.l >= 1) || take(() => true);
    if (!B) return null;
    const T = A.facts.today, played = B.facts && B.facts.today && B.facts.today.w + B.facts.today.l;
    id = `session:${T.w > T.l ? "up" : T.w < T.l ? "down" : "even"}`; cast = [A, B];
    text = `Small talk about how the session is going. A (${raceN(A)}) is ${T.w}-${T.l} today (${T.delta >= 0 ? "+" : ""}${T.delta} MMR); B ${played ? "answers with his own day as his FACTS say" : "has not played today and says so"}. One more game or bed, tilt or momentum.`;
  } else if (kind === "tilt") {
    const A = take((b) => b.streak <= -2) || take((b) => b.facts && b.facts.last && !b.facts.last.won && b.facts.last.ago < 3600);
    if (!A) return null;
    const B = take((b) => b.manner === "friendly" || b.manner === "neutral" || b.manner === "tryhard") || take(() => true);
    if (!B) return null;
    const k = Math.floor(rand() * TILT.length);
    id = `tilt:${k}`; cast = [A, B];
    text = `A (${raceN(A)}) vents: ${A.streak <= -2 ? "he has lost " + -A.streak + " in a row, and " : "he just lost, and "}he ${TILT[k]}. B reacts in character: some sympathy or a joke, then one concrete, correct tip that fits A's race. A calms down a little by the end.`;
  } else if (kind === "praise") {
    const f = (b) => b.facts || {};
    const A = take((b) => b.streak >= 3) || take((b) => f(b).promoted) || take((b) => f(b).last && f(b).last.won && f(b).last.mins >= 20 && f(b).last.ago < 3600);
    if (!A) return null;
    cast = [A];
    const why = A.streak >= 3 ? `is on a ${A.streak}-game win streak` : f(A).promoted ? `just got promoted to ${f(A).promoted}` : `just won a ${f(A).last.mins}-minute game on ${f(A).last.map}`;
    id = `praise:${A.streak >= 3 ? "streak" : f(A).promoted ? "promo" : "long"}`;
    text = `A (${raceN(A)}, ${A.ranked ? A.league : "in placements"}) ${why}. The others congratulate him (with some ribbing) and ask what changed; A names one real thing he does better now (for a ${raceN(A)}: a build, a habit, a unit).`;
  } else if (kind === "banter") {
    const k = Math.floor(rand() * BANTER.length), [what, need] = BANTER[k];
    const A = take((b) => b.race !== "random");
    if (!A) return null;
    const B = take((b) => b.race !== "random" && (need === "same race" ? b.race === A.race : need === "different races" ? b.race !== A.race : true));
    if (!B) return null;
    id = `banter:${k}`; cast = [A, B];
    text = `${what}. A plays ${raceN(A)}, B plays ${raceN(B)}; each defends his own race with specific units and situations. Friendly trash talk, it ends with a joke or a challenge.`;
  } else if (kind === "meta") {
    const k = Math.floor(rand() * META.length);
    const A = take(() => true), B = take(() => true);
    if (!A || !B) return null;
    id = `meta:${k}`; cast = [A, B];
    text = `Small talk about ${META[k]}. Each answers from who he is (race, league, background).`;
  } else if (kind === "practice") {
    const A = take((b) => b.race !== "random");
    if (!A) return null;
    const B = take((b) => b.race !== A.race && b.race !== "random" && Math.abs(b.rank - A.rank) <= 1) || take((b) => b.race !== A.race && b.race !== "random");
    if (!B) return null;
    id = `practice:${A.race}${B.race}`; cast = [A, B];
    text = `A (${raceN(A)}) looks for a practice partner for ${RACE_NAME[A.race][0]}v${RACE_NAME[B.race][0]} and says what he wants to practise against. B (${raceN(B)}) offers, they agree on how many games and what B will do, and someone says they are queueing.`;
  } else return null;
  // a third speaker sometimes: someone who chips in
  if (size === 3 && cast.length === 2 || cast.length === 1) {
    const C = take(() => true);
    if (C) cast.push(C);
    if (cast.length === 2 && size === 3) { const D = take(() => true); if (D) cast.push(D); }
  }
  if (cast.length < 2) return null;
  const k = SC2_KINDS[kind];
  // a story about a lost game is not told proudly
  const tones = kind === "story" && /^story:[a-z]+:lost/.test(id) ? ["funny, the others react", "deadpan storytelling", "self-deprecating", "salty but funny"] : k.tone;
  return { kind, id, text, tone: pickOne(tones, rand), min: k.min, max: k.max, cast };
}

// ------------------------------------------------------------------ Dota 2
const MEDAL_NAMES = ["Herald", "Guardian", "Crusader", "Archon", "Legend", "Ancient", "Divine", "Immortal"];
const MEDAL_WEIGHT = [6, 12, 18, 20, 18, 13, 8, 5];
const ROLE = { 1: "pos 1 carry", 2: "pos 2 mid", 3: "pos 3 offlane", 4: "pos 4 soft support", 5: "pos 5 hard support" };
const ROLE_HEROES = {
  1: ["Anti-Mage", "Juggernaut", "Phantom Assassin", "Faceless Void", "Spectre", "Medusa", "Slark", "Luna", "Wraith King", "Drow Ranger", "Sven", "Terrorblade"],
  2: ["Invoker", "Storm Spirit", "Shadow Fiend", "Queen of Pain", "Puck", "Tinker", "Lina", "Ember Spirit", "Pudge", "Zeus", "Void Spirit"],
  3: ["Axe", "Mars", "Bristleback", "Tidehunter", "Legion Commander", "Centaur Warrunner", "Underlord", "Primal Beast", "Dark Seer", "Sand King"],
  4: ["Earthshaker", "Mirana", "Hoodwink", "Rubick", "Tusk", "Spirit Breaker", "Nyx Assassin", "Snapfire", "Clockwerk"],
  5: ["Crystal Maiden", "Lion", "Shadow Shaman", "Dazzle", "Witch Doctor", "Ogre Magi", "Oracle", "Warlock", "Io", "Treant Protector"],
};
const D_KNOWS = ["barely knows the items", "knows the heroes, not the timings", "knows the basics", "plays the role properly most of the time",
  "solid, thinks about the map", "good, knows item timings and rotations", "very good, calm and precise", "one of the best on the ladder"];
const D_BG = ["plays a lot every day", "came back after a few years away", "plays a few games after work", "watches a lot of pro games", "new to Dota, still learning the items"];
const D_MANNERS = ["quiet", "friendly", "neutral", "meme", "salty", "toxic", "tryhard"];

export function dotaPersona(rand = Math.random, want = {}) {
  let m = want.medal;
  if (m == null) { let r = rand() * MEDAL_WEIGHT.reduce((a, b) => a + b, 0); m = 0; while (m < 7 && (r -= MEDAL_WEIGHT[m]) > 0) m++; }
  const role = want.role || 1 + Math.floor(rand() * 5), heroes = ROLE_HEROES[role].slice().sort(() => rand() - 0.5).slice(0, 2);
  const manner = want.manner || pickOne(D_MANNERS, rand), streak = rand() < 0.3 ? -(2 + Math.floor(rand() * 4)) : rand() < 0.3 ? 2 + Math.floor(rand() * 5) : 0;
  const medal = MEDAL_NAMES[m] + (m < 7 ? " " + (1 + Math.floor(rand() * 5)) : ""), bg = pickOne(m >= 3 ? D_BG.slice(0, 4) : D_BG, rand);
  const voice = voiceOf(Math.floor(rand() * 1000), manner, "dota");
  const card = `${medal}. Plays ${ROLE[role]} (${heroes.join(", ")}). ${cap(MANNER[manner])}. ${cap(bg)}. ${cap(D_KNOWS[m])}.${streak >= 2 ? " Right now: won " + streak + " in a row." : streak <= -2 ? " Right now: lost " + -streak + " in a row." : ""} Types: ${voice.text}.`;
  return { role, medal, rank: m, heroes, manner, streak, talk: 0.5, voice, card: card.replace(/\s+/g, " ") };
}
const D_ADVICE = [
  [1, "when to buy Black King Bar", "when the enemy has a lot of stuns and you die before you can hit; buy it before the big fights, not after three deaths"],
  [1, "how to farm faster", "stack camps with supports, push a lane and then farm the jungle, carry a TP scroll and don't walk across the map"],
  [2, "how to win the mid lane", "last hit and deny, control the runes with a bottle, rotate when a rune is up, and don't trade badly before level 6"],
  [3, "what to do as offlaner when the lane is lost", "get the levels anyway, pull back, buy a blink or a defensive item, and make space with smokes later"],
  [4, "how to gank as pos 4", "pull or stack, then rotate with a smoke when a lane has no TP, and carry a TP scroll yourself"],
  [5, "where to ward", "high ground spots near the enemy jungle and the Roshan pit, deward their obvious spots, and refresh wards before Roshan"],
  [5, "how to stay alive as pos 5", "stand behind the cores, buy a Glimmer Cape or Force Staff, and don't facecheck the river without vision"],
  [2, "when to take Roshan", "after winning a fight or when their carry is dead, with vision around the pit and smoke if possible"],
];
const D_KINDS = {
  advice: { weight: 3, min: 5, max: 8, tone: ["helpful, with a bit of teasing", "patient and friendly", "blunt but useful"] },
  story: { weight: 3, min: 4, max: 7, tone: ["funny, the others react", "proud and a little smug", "deadpan storytelling"] },
  tilt: { weight: 2, min: 4, max: 7, tone: ["tilted but funny, gets sympathy and one real tip", "grumpy, a friend talks him down"] },
  praise: { weight: 1, min: 3, max: 6, tone: ["warm, with light ribbing", "hyped"] },
  banter: { weight: 3, min: 4, max: 7, tone: ["playful trash talk between regulars", "dry and sarcastic", "mock serious"] },
};
export const DOTA_KINDS = D_KINDS;
// topics: the existing Dota list from convos.js, given as `topics`
export function dotaSituation(kind, topics, rand = Math.random, size = 2) {
  const k = D_KINDS[kind];
  if (!k) return null;
  let cast, id, text;
  if (kind === "advice") {
    const i = Math.floor(rand() * D_ADVICE.length), [role, q, a] = D_ADVICE[i];
    const A = dotaPersona(rand, { role, medal: Math.floor(rand() * 4) }), B = dotaPersona(rand, { role, medal: 4 + Math.floor(rand() * 4) });
    cast = [A, B]; id = "advice:" + i;
    text = `A (${A.medal}, ${ROLE[role]}) asks ${q}. B (${B.medal}, plays the same role) answers with useful, correct advice: ${a}. A asks one follow-up; B answers. It ends with A thanking him or saying he will try it.`;
  } else if (kind === "praise") {
    const A = dotaPersona(rand, { medal: 3 + Math.floor(rand() * 5) }), B = dotaPersona(rand);
    cast = [A, B]; id = "praise";
    text = `A just reached ${A.medal.split(" ")[0]} playing ${A.heroes[0]}. The others congratulate him with some ribbing and ask what changed; A names one real thing (an item, a habit, a hero).`;
  } else {
    const i = Math.floor(rand() * topics.length);
    cast = [dotaPersona(rand), dotaPersona(rand)]; id = kind + ":" + i;
    text = `${topics[i]}. ${kind === "story" ? "A tells it as something that just happened in his game; the others react and ask a question." : kind === "tilt" ? "A vents; the other reacts in character, then gives one concrete tip." : "They trade jabs with specific heroes and items, and it ends with a joke."}`;
  }
  if (size === 3) cast.push(dotaPersona(rand));
  return { kind, id, text, tone: pickOne(k.tone, rand), min: k.min, max: k.max, cast };
}

// ------------------------------------------------------------------ choosing a kind
// Weighted, and never the same kind as one of the last two conversations of that game.
export function pickKind(kinds, recentKinds, rand = Math.random) {
  const recent = (recentKinds || []).slice(-2);
  const names = Object.keys(kinds).filter((k) => !recent.includes(k));
  const total = names.reduce((s, k) => s + kinds[k].weight, 0);
  let r = rand() * total;
  for (const k of names) if ((r -= kinds[k].weight) <= 0) return k;
  return names[names.length - 1];
}

// A Dota persona card for a bot of the app's own Dota ladder (a whisper): the same shape as dotaPersona's.
// spec: { id, medal ("Legend 3", "Immortal", "Uncalibrated"), role (1-5), heroes: [names], manner, streak }
export function dotaCardFor(spec) {
  const word = String(spec.medal || "").split(" ")[0];
  const m = Math.max(0, MEDAL_NAMES.indexOf(word));
  const role = ROLE[spec.role] ? Number(spec.role) : 1, manner = MANNER[spec.manner] ? spec.manner : "neutral", streak = Number(spec.streak) || 0;
  const heroes = (spec.heroes || []).slice(0, 3);
  const voice = voiceOf(spec.id, manner, "dota");
  const medal = MEDAL_NAMES.includes(word) ? String(spec.medal) : "Uncalibrated";
  const card = `${medal}. Plays ${ROLE[role]}${heroes.length ? " (" + heroes.join(", ") + ")" : ""}. ${cap(MANNER[manner])}. ${cap(D_KNOWS[m])}.${streak >= 2 ? " Right now: won " + streak + " in a row." : streak <= -2 ? " Right now: lost " + -streak + " in a row." : ""} Types: ${voice.text}.`;
  return { role, medal, rank: m, heroes, manner, streak, voice, card: card.replace(/\s+/g, " ") };
}
