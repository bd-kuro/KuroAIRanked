// What the conversation writer (convos.js) is told about each game, and what its answers are checked against.
//
// GLOSSARY: goes into the prompt, so the model has the real words in front of it instead of guessing.
// EXAMPLES: hand-written conversations in the voice we want; two of the four are shown per call.
// vocabulary(game, lines): the check on what came back. A script that uses another game's words (League of Legends
// items in Dota, Dota heroes in StarCraft, StarCraft units in Dota, ...) is thrown away, and so is one in which no
// line has a word that belongs to its own game.

import { MAP_POOL } from "./convofacts.js";

export const GLOSSARY = {
  sc2: `StarCraft II is a 1v1 strategy game. A player is one race and only ever has that race's units and buildings.
Terran: SCV, marine, marauder, reaper, ghost, hellion, hellbat, widow mine, cyclone, siege tank, thor, viking, medivac, liberator, banshee, raven, battlecruiser (BC). Buildings: command center (CC), orbital command, planetary fortress, supply depot, barracks (rax), factory, starport, engineering bay, armory, bunker, missile turret. Also: MULE, scan, stim, reactor, tech lab.
Zerg: drone, larva, overlord, overseer, queen, zergling (ling), baneling (bane), roach, ravager, hydralisk (hydra), lurker, mutalisk (muta), corruptor, brood lord, infestor, viper, swarm host, ultralisk. Buildings: hatchery (hatch), lair, hive, spawning pool, roach warren, evolution chamber, spire, spine crawler, spore crawler, nydus worm. Also: creep tumors, larva injects.
Protoss: probe, zealot, stalker, sentry, adept, high templar, dark templar (DT), archon, immortal, colossus, disruptor, observer, warp prism, phoenix, oracle, void ray, tempest, carrier, mothership. Buildings: nexus, pylon, gateway, cybernetics core, forge, photon cannon, shield battery, robotics facility, stargate, twilight council, dark shrine. Also: chrono boost, blink, charge, psi storm, force field, warp-ins.
Words players use: matchups TvZ, TvP, TvT, ZvP, ZvZ, PvP; minerals, gas, supply (max 200), supply block, workers, main, natural, third base, ramp, wall, scouting, macro, micro, APM, build order, upgrades (+1, +2, +3), drops, harass, timing attack, all-in, cheese, base trade, bio, mech, skytoss, ling bane, 12 pool, cannon rush, 4 gate, DT rush, hatch first, worker rush, floating minerals, MMR.
Upgrades and spells that exist: stim, combat shield, concussive shells, siege mode, cloak, yamato, EMP, snipe, tactical nuke, interference matrix, anti-armor missile, auto-turret; metabolic boost (ling speed), adrenal glands, glial reconstitution (roach speed), burrow, tunneling claws, grooved spines, muscular augments, fungal growth, abduct, parasitic bomb, blinding cloud, transfuse, corrosive bile; warp gate, blink, charge, resonating glaives, psi storm, feedback, guardian shield, force field, chrono boost, strategic recall, time warp, shadow stride, revelation, graviton beam, battery overcharge.
Leagues, low to high: Bronze, Silver, Gold, Platinum (plat), Diamond, Master, Grandmaster (GM). Tiers go 3 (low) to 1 (high), so "gold 1" is the top of Gold. Grandmaster has no tiers.
This ladder: one act a month, 5 placement games before you get a league, MMR is shown. Maps in its pool: ${MAP_POOL.join(", ")}. No other map is played here.
There are no heroes, items, lanes, wards, levels or teammates in this game. Nothing from Brood War or the campaign (no firebats, medics, goliaths, dragoons, reavers, mothership core).`,
  dota: `Dota 2 is a 5v5 game, Radiant against Dire. Every player controls one hero.
Roles: pos 1 (safelane carry), pos 2 (mid), pos 3 (offlane), pos 4 (soft support), pos 5 (hard support).
Heroes (a few of about 125): Pudge, Invoker, Anti-Mage (AM), Juggernaut, Phantom Assassin (PA), Sniper, Techies, Axe, Lion, Crystal Maiden (CM), Earthshaker, Tinker, Storm Spirit, Slark, Faceless Void, Spectre, Medusa, Legion Commander, Bristleback, Zeus, Rubick, Shadow Shaman, Ogre Magi, Witch Doctor, Windranger, Mirana, Tidehunter, Enigma, Riki, Lina, Drow Ranger, Phantom Lancer, Meepo, Wraith King, Ursa, Lifestealer, Huskar, Shadow Fiend (SF), Queen of Pain, Mars, Primal Beast, Dazzle, Io, Bounty Hunter, Spirit Breaker, Nature's Prophet, Magnus, Silencer, Luna, Sven.
Items: Black King Bar (BKB), Blink Dagger, Battle Fury, Divine Rapier, Hand of Midas, Power Treads, Phase Boots, Arcane Boots, Magic Wand, Bottle, TP scroll, observer wards, sentry wards, Smoke of Deceit, dust, Gem of True Sight, Force Staff, Glimmer Cape, Aghanim's Scepter (aghs), Desolator, Daedalus, Butterfly, Manta Style, Satanic, Heart of Tarrasque, Assault Cuirass, Shiva's Guard, Scythe of Vyse (hex), Linken's Sphere, Radiance, Eye of Skadi, Monkey King Bar (MKB), Refresher Orb, Mekansm, Pipe, Blade Mail, Shadow Blade, Diffusal Blade, Armlet, Mask of Madness, Tango, Quelling Blade.
Words players use: Roshan (rosh), Aegis, buyback, courier, creeps, last hits, denies, stacking and pulling camps, jungle, runes, ganks, smoke ganks, dewarding, towers, barracks (rax), mega creeps, high ground, the Ancient (throne), fountain, ult, BKB timing, net worth, GPM, neutral items, talents, all chat, rampage, role queue, behavior score, low priority, calibration, double down, MMR. Currency is gold.
Ranks are medals, low to high: Herald, Guardian, Crusader, Archon, Legend, Ancient, Divine, Immortal.
This is not League of Legends and not StarCraft: use Dota's own names for everything.`,
};

// Each example: who is talking (persona cards, as convos.js writes them), the situation, and the lines. Written for
// this ladder, about invented players. Three of them are shown per call, a different set each time.
const ex = (cast, situation, text) => ({ cast, situation, lines: text.split(" / ").map((p) => ({ who: p[0], text: p.slice(3) })) });
export const EXAMPLES = {
  sc2: [
    ex({ A: "Silver 1 Zerg. Friendly. Types: encouraging, laughs at himself; writes u and ur. FACTS: Silver 1, 2140 MMR; 18-15 this act; no clan; no game in the last 3 hours.",
      B: "Diamond 2 Protoss. Tryhard. Types: talks timings, a bit smug; types all lowercase, almost no punctuation. FACTS: Diamond 2, 3790 MMR; 41-30 this act; clan tag [ASH]; no game in the last 3 hours." },
      "A asks how to stop oracle harass; B answers.",
      "A: how do u stop oracles. lost like 14 drones to one / B: did you see the stargate / A: i saw a building. looked expensive / B: lmao. stargate means a spore in every mineral line right away / A: one spore per base got it / B: and walk the queens over. queens win that fight every time"),
    ex({ A: "Gold 2 Terran. Cocky. Types: trash talks and swears; drops apostrophes. FACTS: Gold 2, 2712 MMR; last game 2 min ago: WON vs Protoss on Ley Lines, 14 min, +19 MMR.",
      B: "Gold 1 Protoss. Salty. Types: complains about balance, sarcastic; says lol or lmao a lot. FACTS: Gold 1, 2788 MMR; last game 2 min ago: LOST vs Terran on Ley Lines, 14 min, -19 MMR." },
      "A and B just played each other on Ley Lines; A won after 14 minutes.",
      "B: gg. how did you know dts were coming / A: didnt. scanned the ramp for fun lol / B: 2 orbitals full of energy and you call it fun / A: ok i saw the twilight. turret was already up / B: next game im going blink and you cant scan that / A: run it back then"),
    ex({ A: "Gold 3 Terran. Jokes and wild exaggeration. FACTS: Gold 3, 2630 MMR; last game 4 min ago: LOST vs Protoss on Persephone, 31 min, -21 MMR.", B: "Gold 1 Protoss. Says little.", C: "Platinum 2 Zerg. Complains about balance, funny about it." },
      "A just lost a 31-minute game against a Protoss on Persephone: he lifted his command center and floated it to a corner.",
      "A: lifted my cc and floated it into the corner when the game was gone / C: the flying building defense / A: guy had 12 carriers and no idea where i was / B: how long / A: whole game was 31 min. he found it eventually, i typed gg like a gentleman / C: and this is why nobody likes terran"),
    ex({ A: "Platinum 3 Zerg. Complains a lot. FACTS: Platinum 3, 2990 MMR; lost his last 4.", B: "Platinum 1 Terran. Warm and helpful. Types: plain; asks short questions back." },
      "A vents about a losing streak; B helps.",
      "A: 4 in a row. all to the same marine tank push at like 7 min / B: you scouting it? third cc comes late with that build / A: i see it coming and still die / B: then its the fight. stop running lings into sieged tanks / A: i definitely run into sieged tanks / B: bile the tanks first then go in. you hold the next one"),
    ex({ A: "Masters 3 Protoss. Warm. FACTS: Masters 3, 4700 MMR; won his last 6; that win promoted him to Masters.", B: "Diamond 1 Terran. Cocky, trash talks. Types: swears casually." },
      "A got promoted; B congratulates in his own way.",
      "A: MASTERS. 6 in a row / B: who did you cheese / A: nobody. chargelot immortal archon every game / B: boring as fuck. respect tho / A: turns out chrono on probes was the secret all along / B: gg. see you on ladder, im bringing ghosts"),
    ex({ A: "Gold 2 Protoss. Jokes, never fully serious.", B: "Gold 2 Zerg. Complains about balance." },
      "Which race is easiest; each defends his own.",
      "A: zerg is the easiest race and i will not be taking questions / B: you a-move zealots into my base every game / A: with intention / B: i inject 4 hatcheries and spread creep. you press w and walk / A: warp-ins are a skill. sometimes the pylon is in the wrong place / B: queue up then, see who is easy"),
    ex({ A: "Diamond 3 Zerg. Plays a lot every day. FACTS: Diamond 3, 3420 MMR; today 7-3 (+64 MMR).", B: "Diamond 2 Terran. Says little. FACTS: Diamond 2, 3610 MMR; today 2-4 (-41 MMR)." },
      "Small talk about how the session is going.",
      "A: 7-3 tonight. zvp finally clicking / B: 2-4 / A: oof. what killed you / B: widow mines. every time / A: overseer with the army bro, one per group / B: yeah. one more then bed"),
    ex({ A: "Diamond 2 Zerg. Plays a lot every day.", B: "Diamond 3 Protoss. Warm and helpful." },
      "A looks for a practice partner.",
      "A: anyone want a bo3, need zvp practice vs blink stalkers / B: sure. blink stalkers every game, no mercy / A: perfect. i keep losing queens to the first blink / B: more spines at the natural and hold till roach speed is done / A: deal. queueing"),
  ],
  dota: [
    ex({ A: "Crusader 2. Plays pos 1 carry (Juggernaut). New to Dota.", B: "Ancient 4. Plays pos 1 carry (Medusa, Spectre). Serious about improving." },
      "A asks when to buy Black King Bar.",
      "A: how do you know when to buy bkb / B: when their team has a lot of stuns and you die before you hit anything / A: so every game / B: most games. get it before the big fights, not after you died three times / A: i usually buy it after dying three times / B: everyone does once. try battle fury into bkb on jugg next game"),
    ex({ A: "Legend 1. Plays pos 4 (Earthshaker, Mirana).", B: "Legend 3. Plays pos 2 mid (Invoker).", C: "Archon 5. Plays pos 3 (Axe)." },
      "A tells what happened in his game.",
      "A: blinked into five as earthshaker and got a 4 man echo slam / C: and the fifth? / A: their crystal maiden. killed me with a tango in her mouth / B: still a great echo / A: we took mid rax after. worth it"),
    ex({ A: "Guardian 4. Plays pos 2 mid (Pudge). Complains a lot. Right now: lost 3 in a row.", B: "Divine 1. Plays pos 5 (Dazzle). Warm and helpful." },
      "A vents; B gives a tip.",
      "A: 3 games in a row our carry farmed jungle until minute 40 / B: what were you playing / A: pudge mid / B: smoke with your supports and make space, then he can farm the safelane / A: or i rotate and hook him into the lane / B: also valid"),
    ex({ A: "Immortal. Plays pos 3 (Mars). Plain.", B: "Ancient 2. Plays pos 4 (Hoodwink). Jokes a lot." },
      "A reached Immortal.",
      "A: hit immortal last night / B: grats. what did you spam / A: mars offlane. blink, bkb, then whatever the game needs / B: insane. i'm still trying to land one sharpshooter / A: aim where they're going, not where they are"),
    ex({ A: "Archon 2. Plays pos 5 (Lion). Dry.", B: "Archon 1. Plays pos 1 (Phantom Assassin). Cocky." },
      "Supports against carries.",
      "A: support players deserve a medal for every ward / B: i bought a ward once. it was for my lane / A: you bought it with my gold / B: shared economy. it's called teamwork / A: next game i'm playing carry / B: then who's warding"),
    ex({ A: "Legend 2. Plays pos 2 mid (Storm Spirit).", B: "Legend 4. Plays pos 3 (Bristleback)." },
      "A wants to practise the mid lane.",
      "A: anyone up for a few 1v1 mid games to practise last hitting / B: sure, shadow fiend only, first to 2 kills or a tower / A: deal. runes on? / B: runes on. i need every edge i can get"),
  ],
};

// Phrases that turn into a habit of the model. Each conversation's are remembered (convos.js) and kept out of the next few.
const T = (id, re, soft = false) => ({ id, re, soft });
const S = (id, re) => T(id, re, true);   // a unit or an item: only named in the prompt as "used lately", never a reason to throw a script away
export const TROPES = {
  sc2: [T("proxy", /\bprox(?:y|ied|ies)\b/), T("cannon rush", /\bcannon(?:ed)?\s*rush/), T("12 pool", /\b12\s*pool\b/), T("skill issue", /\bskill issue/),
    T("gg no re", /\bgg no re\b/), T("smurf", /\bsmurf/), T("back to a lower league", /\bback (?:to|in) (?:bronze|silver|gold|plat\w*|diamond)\b/),
    T("get good", /\b(?:get|git) (?:good|gud)\b/), T("supply block", /\bsupply.?block/), T("floating minerals", /\bfloat(?:ed|ing)?\b/), S("widow mine", /\bwidow ?mines?\b/),
    T("balance complaints", /\b(?:imba|imbalanced|nerf\w*|buff\w*|broken)\b/), S("apm", /\bapm\b/), S("carriers", /\b(?:skytoss|carriers?)\b/), S("dark templar", /\b(?:dts?|dark templar)\b/),
    S("nydus", /\bnydus\b/), T("worker rush", /\bworker rush/), T("base trade", /\bbase ?trade/), T("one more game", /\bone more (?:game|ladder)\b/), T("uninstall", /\buninstall/),
    T("rank 1", /\brank ?1\b/), S("banelings", /\bbane(?:ling)?s?\b/), T("losing mmr", /\b(?:lose|losing|lost) (?:my )?mmr\b/), T("late night", /\b[1-5] ?am\b/),
    T("cheese", /\bchees(?:e|ed|ing|y)\b/), S("mass void rays", /\bvoid ?rays?\b/), T("trash/garbage", /\b(?:trash|garbage)\b/), T("touch grass", /\btouch grass\b/)],
  dota: [T("rapier", /\brapier\b/), S("battle fury", /\bbattle ?fury|bfury\b/), S("wards", /\bwards?\b/), S("techies", /\btechies\b/), S("pudge", /\bpudge\b/),
    S("invoker", /\binvoker\b/), T("gg end", /\bgg end\b/), T("report", /\breport/), S("midas", /\bmidas\b/), S("buyback", /\bbuy ?back/), S("roshan", /\b(?:rosh(?:an)?|aegis)\b/),
    T("mute", /\bmut(?:e|ed|ing)\b/), T("feeding", /\bfeed(?:ing|er|s)?\b/), S("bkb", /\b(?:bkb|black king bar)\b/), S("blink", /\bblink\b/), T("skill issue", /\bskill issue/),
    T("one more game", /\bone more (?:game|match)\b/), T("trash/garbage", /\b(?:trash|garbage)\b/), S("mega creeps", /\bmega(?:s| creeps)\b/), T("smurf", /\bsmurf/), T("late night", /\b[1-5] ?am\b/)],
};
export function tropesIn(game, lines) {
  const text = lines.map((l) => String(l.text || "").toLowerCase()).join(" \n ");
  return (TROPES[game] || []).filter((t) => t.re.test(text)).map((t) => t.id);
}

// ------------------------------------------------------------------ the check
const rx = (terms) => new RegExp("(?<![a-z0-9])(?:" + terms.map((t) => t.trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/[\s-]+/g, "[\\s-]*")).join("|") + ")(?:e?s)?(?![a-z0-9])", "i");
const list = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);

// Words that belong to the game. One of them has to be in the script, or it is small talk about nothing.
const SC2_UNITS = list(`scv, marine, marauder, reaper, hellion, hellbat, widow mine, cyclone, siege tank, tank, thor, viking, medivac, liberator, banshee, raven, battlecruiser, bc,
  drone, larva, overlord, overseer, queen, zergling, ling, baneling, bane, roach, ravager, hydralisk, hydra, lurker, mutalisk, muta, corruptor, brood lord, infestor, swarm host, ultralisk, ultra,
  probe, zealot, stalker, sentry, adept, high templar, dark templar, dt, archon, immortal, colossus, disruptor, observer, warp prism, prism, phoenix, oracle, void ray, tempest, carrier, mothership,
  command center, orbital, planetary, supply depot, depot, barracks, rax, factory, starport, engineering bay, ebay, armory, bunker, turret, refinery,
  hatchery, hatch, lair, hive, spawning pool, pool, roach warren, evo chamber, evolution chamber, spire, spine crawler, spine, spore crawler, spore, nydus, creep tumor, extractor,
  nexus, pylon, gateway, warpgate, warp gate, cyber core, cybernetics core, forge, photon cannon, cannon, shield battery, battery, robo, robotics, stargate, twilight, dark shrine, fleet beacon`);
const SC2_OWN = rx([...SC2_UNITS, ...list(`terran, zerg, protoss, toss, tvz, tvp, tvt, zvp, zvz, zvt, pvp, pvt, pvz, minerals, vespene, gas, supply, supply block, supply blocked, worker, mule, scan, stim,
  inject, creep, chrono, blink, storm, force field, warp in, macro, micro, apm, build order, upgrade, drop, harass, timing attack, all-in, all in, cheese, base trade, bio, mech, skytoss,
  12 pool, proxy, cannon rush, 4 gate, worker rush, natural, third base, expand, expansion, scout, scouted, scouting, wall, walled, bronze, silver league, gold league, plat, platinum, diamond,
  masters, master league, grandmaster, gm, starcraft, sc2`), ...MAP_POOL.map((m) => m.toLowerCase())]);

const DOTA_HEROES = list(`pudge, invoker, anti-mage, antimage, juggernaut, jugg, phantom assassin, sniper, techies, axe, lion, crystal maiden, earthshaker, shaker, tinker, storm spirit, slark,
  faceless void, spectre, medusa, legion commander, bristleback, bristle, zeus, rubick, shadow shaman, rhasta, ogre magi, ogre, witch doctor, windranger, mirana, tidehunter, tide, enigma, riki, lina,
  drow ranger, drow, phantom lancer, meepo, morphling, morph, terrorblade, naga siren, naga, wraith king, ursa, lifestealer, huskar, viper, shadow fiend, queen of pain, qop, puck, void spirit,
  ember spirit, ember, mars, primal beast, centaur, underlord, dark seer, dazzle, oracle, io, chen, bounty hunter, nyx, spirit breaker, tusk, clockwerk, snapfire, hoodwink, dawnbreaker, marci, muerta,
  monkey king, pangolier, arc warden, luna, sven, chaos knight, alchemist, kunkka, tiny, doom, necrophos, necro, leshrac, silencer, disruptor, jakiro, warlock, undying, venomancer, weaver, clinkz,
  templar assassin, lone druid, nature's prophet, natures prophet, furion, lycan, beastmaster, batrider, magnus, sand king, slardar, night stalker, timbersaw, abaddon, omniknight, treant, bane,
  ancient apparition, vengeful spirit, venge, skywrath, grimstroke, dark willow, winter wyvern, elder titan, phoenix, keeper of the light, kotl, enchantress, death prophet, razor, bloodseeker,
  troll warlord, gyrocopter, gyro, outworld destroyer, pugna, visage, brewmaster, earth spirit, dragon knight, broodmother, brood, ringmaster, kez, largo, lich, bane, wyvern`);
const DOTA_ITEMS = list(`bkb, black king bar, blink dagger, blink, battle fury, battlefury, bfury, rapier, midas, power treads, treads, phase boots, arcane boots, boots of travel, magic wand, wand, bottle,
  tp scroll, tp, observer ward, sentry ward, ward, smoke, dust, gem, force staff, glimmer, aghs, aghanim, shard, desolator, deso, daedalus, butterfly, manta, satanic, heart of tarrasque,
  assault cuirass, shiva, scythe of vyse, sheepstick, hex, linken, lotus orb, radiance, skadi, mkb, monkey king bar, abyssal blade, refresher, eul, orchid, bloodthorn, nullifier, mekansm, mek, pipe,
  crimson guard, vanguard, blade mail, blademail, aether lens, octarine, ethereal blade, dagon, shadow blade, silver edge, diffusal, maelstrom, mjollnir, mask of madness, armlet, echo sabre,
  sange, yasha, kaya, halberd, spirit vessel, urn, solar crest, greaves, vlads, helm of the dominator, soul ring, tango, clarity, salve, quelling blade, wraith band, bracer, null talisman,
  iron branch, gleipnir, hurricane pike, dragon lance, aeon disk, bloodstone, harpoon, khanda, neutral item`);
const DOTA_OWN = rx([...DOTA_HEROES, ...DOTA_ITEMS, ...list(`roshan, rosh, aegis, buyback, buy back, courier, creep, last hit, last hitting, deny, denied, stack, stacked, stacking, pull, pulled, lane, laning,
  mid, midlane, offlane, offlaner, safelane, safe lane, jungle, carry, support, hero, heroes, pos 1, pos 2, pos 3, pos 4, pos 5, position 1, position 2, position 3, position 4, position 5,
  rune, gank, ganked, deward, tower, megas, mega creeps, high ground, throne, fountain, ult, net worth, networth, gpm, xpm, talent, all chat, rampage, role queue, behavior score, behaviour score,
  low prio, low priority, calibration, calibrated, double down, medal, herald, guardian, crusader, archon, legend, ancient, divine, immortal, radiant, dire, dota`)]);

// Words from another game. League of Legends first: it is what a small model reaches for when it runs out of Dota.
const LOL = list(`doran, baron, nashor, inhibitor, inhib, summoner, league of legends, yasuo, yone, teemo, garen, lee sin, ahri, darius, vayne, ezreal, katarina, kayn, viego, master yi, draven,
  infinity edge, rabadon, zhonya, trinity force, adc, minion, champ select, champion select, elder dragon, rift herald, toplaner, top laner`);
// StarCraft words that mean nothing in Dota. Left out on purpose because Dota has them too: immortal, archon (medals), oracle, phoenix, viper, disruptor (heroes), observer, sentry (wards),
// stalker, templar, queen, ghost, void, tempest, barracks, chrono, blink, storm, cheese, creep.
const SC2_IN_DOTA = list(`terran, zerg, protoss, starcraft, sc2, tvz, tvp, tvt, zvp, zvz, zvt, pvp, pvt, pvz, scv, marine, marauder, medivac, siege tank, hellion, hellbat, widow mine, banshee, battlecruiser,
  liberator, missile turret, supply depot, command center, orbital, planetary, mule, drone, larva, overlord, overseer, zergling, baneling, roach, ravager, hydralisk, mutalisk, muta, ultralisk, lurker,
  infestor, brood lord, corruptor, hatchery, spawning pool, 12 pool, nydus, creep tumor, probe, zealot, dark templar, high templar, colossus, warp prism, void ray, carrier, mothership, pylon, gateway,
  warpgate, warp gate, stargate, photon cannon, cannon rush, shield battery, skytoss, minerals, vespene, supply, supply block, supply blocked, worker, build order`);
// Dota words that mean nothing in StarCraft. Left out because StarCraft has them too: immortal, archon, oracle, phoenix, viper, disruptor, observer, sentry, guardian (shield), high ground,
// creep, blink, storm, cheese, tower, abyssal (a map), carry and support (people say both about anything).
const DOTA_IN_SC2 = list(`dota, roshan, rosh, aegis, buyback, buy back, courier, pos 1, pos 2, pos 3, pos 4, pos 5, position 1, position 2, position 3, position 4, position 5, offlane, offlaner, safelane,
  safe lane, midlane, mid lane, midlaner, lane, laning, jungle, jungler, last hit, last hitting, mega creeps, megas, creep wave, heroes, item, ward, warded, warding, deward, medal, herald, crusader,
  gank, ganked, rune, ult, ulti, counterpick, counterpicked, tp scroll, bkb, black king bar, blink dagger, battle fury, battlefury, bfury, rapier, midas, power treads, phase boots, smoke of deceit,
  gem of true sight, force staff, glimmer, aghs, aghanim, desolator, daedalus, manta, satanic, heart of tarrasque, assault cuirass, shiva, sheepstick, linken, lotus orb, radiance, skadi, mkb,
  abyssal blade, refresher, orchid, bloodthorn, nullifier, mekansm, blade mail, aether lens, octarine, dagon, shadow blade, silver edge, diffusal, maelstrom, mjollnir, mask of madness, armlet,
  echo sabre, halberd, spirit vessel, magic wand, quelling blade, wraith band, iron branch, hurricane pike, aeon disk, bloodstone,
  pudge, invoker, techies, anti-mage, antimage, phantom assassin, crystal maiden, earthshaker, storm spirit, slark, faceless void, spectre, legion commander, bristleback, rubick, shadow shaman,
  ogre magi, witch doctor, windranger, mirana, tidehunter, drow, phantom lancer, meepo, morphling, terrorblade, naga siren, wraith king, ursa, lifestealer, huskar, shadow fiend, queen of pain,
  void spirit, ember spirit, primal beast, underlord, dazzle, bounty hunter, nyx, spirit breaker, clockwerk, snapfire, hoodwink, dawnbreaker, muerta, monkey king, pangolier, arc warden,
  chaos knight, alchemist, kunkka, necrophos, leshrac, jakiro, undying, venomancer, clinkz, templar assassin, lone druid, nature's prophet, lycan, batrider, magnus, sand king, slardar,
  night stalker, timbersaw, abaddon, omniknight, treant, vengeful spirit, skywrath, grimstroke, dark willow, winter wyvern, elder titan, keeper of the light, enchantress, death prophet,
  bloodseeker, troll warlord, gyrocopter, outworld destroyer, pugna, visage, brewmaster, earth spirit, dragon knight, broodmother, ringmaster`);
// Ranks of other games said in Dota, which has medals. Gold is Dota's money and silver and iron are in item names, so those three only count when they are plainly a rank.
const RANKS_IN_DOTA = [
  /(?<![a-z0-9])(?:bronze|plat(?:inum)?|diamond|grand\s?masters?|challenger|master(?:s)? league)(?![a-z0-9])/i,
  /\b(?:stuck in|hardstuck(?: in)?|promoted to|demoted to|back (?:in|to)|still in|get(?:ting)? out of|climb(?:ed|ing)? (?:to|out of)) (?:gold|silver|iron|masters?)\b/i,
  /\b(?:gold|silver|iron|master) (?:league|rank|tier|elo|[1-4]\b)/i,
];
const WRONG = {
  sc2: [rx([...LOL, ...DOTA_IN_SC2])],
  dota: [rx([...LOL, ...SC2_IN_DOTA, "nexus", "turret", "champion"]), ...RANKS_IN_DOTA],
};
const OWN = { sc2: SC2_OWN, dota: DOTA_OWN };

// "" when the script (an array of {text}) can be a conversation about this game, otherwise why not.
export function vocabulary(game, lines) {
  if (!OWN[game]) return "";
  const texts = lines.map((l) => String(l.text || "").toLowerCase().replace(/[\u2018\u2019]/g, "'"));
  for (const t of texts) for (const re of WRONG[game]) { const m = t.match(re); if (m) return "word from another game: " + m[0].trim().slice(0, 24); }
  return texts.some((t) => OWN[game].test(t)) ? "" : "no " + (game === "sc2" ? "StarCraft" : "Dota") + " word in it";
}

// ------------------------------------------------------------------ things that are not true in the game, and people out of character
// Each speaker's own race's words. A line in which a speaker says "my"/"i" about another race's units, with nothing in
// it that points at the opponent, is a speaker playing the wrong race ("i had bio" from a Zerg).
const RACE_WORDS = {
  terran: list(`scv, marine, marauder, reaper, hellion, hellbat, widow mine, cyclone, siege tank, thor, viking, medivac, liberator, banshee, raven, battlecruiser, bc,
    command center, orbital, planetary, supply depot, barracks, factory, starport, engineering bay, ebay, armory, bunker, missile turret, mule, stim, bio, mech`),
  zerg: list(`drone, overlord, overseer, queen, zergling, ling, baneling, bane, roach, ravager, hydralisk, hydra, lurker, mutalisk, muta, corruptor, brood lord, infestor,
    swarm host, ultralisk, hatchery, hatch, lair, hive, spawning pool, roach warren, baneling nest, spire, spine crawler, spine, spore crawler, spore, nydus, inject, creep tumor`),
  protoss: list(`probe, zealot, stalker, sentry, adept, high templar, dark templar, archon, immortal, colossus, disruptor, observer, warp prism, phoenix, oracle,
    void ray, tempest, carrier, mothership, nexus, pylon, gateway, warpgate, cybernetics core, forge, photon cannon, shield battery, robo, stargate, twilight council,
    dark shrine, fleet beacon, chrono, skytoss`),
};
const RACE_RX = Object.fromEntries(Object.entries(RACE_WORDS).map(([r, w]) => [r, rx(w)]));
const MINE = /(?<![a-z'])(?:i|i'm|im|i've|ive|i'd|my|mine|me|we|our)(?![a-z'])/;
// "2 hellions in my main", "his roaches hit my natural": units in or at "my" place are the opponent's
const IN_MY = /\b(?:in|into|at|on|near|inside|through|hit|hitting|hits|killed|killing|kills|wiped|raided|in) (?:my|our)\b/;
const POINTS_AWAY = /(?<![a-z'])(?:those|these|vs\.?|versus|against|into|to|their|theirs|his|her|he|he's|hes|she|they|they're|them|enemy|opponent|you|you're|your|ur|u|from|by|scouted|scout|saw|see|seen|kill(?:ed|s)?|hold|held|stop(?:ped)?|counter(?:ed)?|beat|beats|deny|denied|zergs?|terrans?|protoss|toss|tvz|tvp|tvt|zvt|zvp|zvz|pvt|pvz|pvp|like|what|how|why|which|should|or|if|without|instead|no|never)(?![a-z'])/;
// Claims nobody on this ladder can make.
const NONSENSE = {
  sc2: [
    [/\bbio macro\b/, "'bio macro' is not a thing"],
    [/\b(?:2[1-9]\d|[3-9]\d\d)\s*(?:\/\s*200\s*)?supply\b|\bsupply (?:of )?(?:2[1-9]\d|[3-9]\d\d)\b/, "more than 200 supply"],
    [/\+\s?[4-9](?![\d%])\s*(?:upgrades?|weapons|armor|attack|carapace|melee|missile|ranged)?\b(?!\s*(?:mmr|points|elo|games?|wins?))/, "upgrades above +3"],
    [/\b(?:bronze|silver|gold|plat(?:inum)?|diamond|masters?) [4-9]\b/, "league tiers only go from 3 to 1"],
    [/\bgrand ?masters? \d\b/, "Grandmaster has no tiers"],
    [/\b(?:level|lvl) ?\d+\b/, "there are no levels in StarCraft"],
    [/\bteam ?mates?\b|\b[2-4]v[2-4]\b|\bmy team\b/, "this is a 1v1 ladder"],
  ],
  dota: [
    [/\b(?:level|lvl) ?(?:3[1-9]|[4-9]\d)\b/, "heroes stop at level 30"],
    [/\b(?:herald|guardian|crusader|archon|legend|ancient|divine) [6-9]\b/, "medals have 1 to 5 stars"],
  ],
};
// "lost to a single widow mine while 60 supply up": a fight that big is not decided by one unit
const ONE_UNIT_UPSET = /\b(?:single|one|1|lone) (?:widow mine|ling|zergling|marine|zealot|probe|drone|scv|adept|reaper|stalker|roach)\b/;
const BIG_LEAD = /\b(?:\d{2,3} supply (?:up|ahead)|supply (?:up|ahead) by \d{2,3})\b/;
const JAB = /\b(?:skill issue|trash|garbage|get good|git gud|noob|clown|cringe|bad at|imagine (?:losing|being)|lmao you|cope|bozo|idiot|stupid|braindead|uninstall|back to (?:bronze|silver|gold))\b/;
const REPLY_ONLY = /^(?:lol|lmao|true|same|real|fr|this|ok|k|yes|no|nah|facts|based|f|w|l|gz|grats|nice)[.!?]*$/;

// One line on its own (a whisper): "" when it can be true in the game, otherwise why not. `race`: the speaker's race
// (StarCraft II; "random" or "" is not checked).
export function untrue(game, text, race = "") {
  const t = String(text || "").toLowerCase().replace(/[\u2018\u2019]/g, "'");
  for (const re of WRONG[game] || []) { const m = t.match(re); if (m) return "word from another game: " + m[0].trim().slice(0, 24); }
  for (const [re, why] of NONSENSE[game] || []) if (re.test(t)) return "not true in the game: " + why;
  if (game === "sc2" && RACE_RX[race] && MINE.test(t) && !POINTS_AWAY.test(t) && !IN_MY.test(t)) {
    for (const [r, re] of Object.entries(RACE_RX)) if (r !== race) { const m = t.match(re); if (m) return `out of character: a ${race} player with ${m[0].trim()}`; }
  }
  return "";
}

// "" when nothing is wrong, otherwise the reason. `races`: {A: "zerg", ...} (SC2 only; a Random player is not checked).
export function sanity(game, lines, races = {}) {
  const texts = lines.map((l) => String(l.text || "").toLowerCase().replace(/[‘’]/g, "'"));
  for (const t of texts) for (const [re, why] of NONSENSE[game] || []) if (re.test(t)) return "not true in the game: " + why;
  if (game === "sc2") {
    for (const t of texts) if (ONE_UNIT_UPSET.test(t) && BIG_LEAD.test(t)) return "not true in the game: a big lead lost to one unit";
    for (let i = 0; i < lines.length; i++) {
      const own = races[lines[i].who], t = texts[i];
      if (!RACE_RX[own] || !MINE.test(t) || POINTS_AWAY.test(t) || IN_MY.test(t)) continue;
      for (const [r, re] of Object.entries(RACE_RX)) if (r !== own) { const m = t.match(re); if (m) return `out of character: a ${own} player with ${m[0].trim()}`; }
    }
  }
  // the shape of a conversation: it starts with something to answer, nobody talks to himself for three lines, and it is not all put-downs
  if (REPLY_ONLY.test(texts[0].trim())) return "starts with a reply to nothing";
  for (let i = 2; i < lines.length; i++) if (lines[i].who === lines[i - 1].who && lines[i].who === lines[i - 2].who) return "one speaker three lines in a row";
  if (texts.filter((t) => JAB.test(t)).length > Math.max(1, Math.floor(lines.length / 3))) return "too many put-downs";
  return "";
}
