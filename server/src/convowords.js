// What the conversation writer (convos.js) is told about each game, and what its answers are checked against.
//
// GLOSSARY: goes into the prompt, so the model has the real words in front of it instead of guessing.
// EXAMPLES: hand-written conversations in the voice we want; two of the four are shown per call.
// vocabulary(game, lines): the check on what came back. A script that uses another game's words (League of Legends
// items in Dota, Dota heroes in StarCraft, StarCraft units in Dota, ...) is thrown away, and so is one in which no
// line has a word that belongs to its own game.

export const GLOSSARY = {
  sc2: `StarCraft II is a 1v1 strategy game. A player is one race and only ever has that race's units and buildings.
Terran: SCV, marine, marauder, reaper, ghost, hellion, hellbat, widow mine, cyclone, siege tank, thor, viking, medivac, liberator, banshee, raven, battlecruiser (BC). Buildings: command center (CC), orbital command, planetary fortress, supply depot, barracks (rax), factory, starport, engineering bay, armory, bunker, missile turret. Also: MULE, scan, stim, reactor, tech lab.
Zerg: drone, larva, overlord, overseer, queen, zergling (ling), baneling (bane), roach, ravager, hydralisk (hydra), lurker, mutalisk (muta), corruptor, brood lord, infestor, viper, swarm host, ultralisk. Buildings: hatchery (hatch), lair, hive, spawning pool, roach warren, evolution chamber, spire, spine crawler, spore crawler, nydus worm. Also: creep tumors, larva injects.
Protoss: probe, zealot, stalker, sentry, adept, high templar, dark templar (DT), archon, immortal, colossus, disruptor, observer, warp prism, phoenix, oracle, void ray, tempest, carrier, mothership. Buildings: nexus, pylon, gateway, cybernetics core, forge, photon cannon, shield battery, robotics facility, stargate, twilight council, dark shrine. Also: chrono boost, blink, charge, psi storm, force field, warp-ins.
Words players use: matchups TvZ, TvP, TvT, ZvP, ZvZ, PvP; minerals, gas, supply (max 200), supply block, workers, main, natural, third base, ramp, wall, scouting, macro, micro, APM, build order, upgrades (+1, +2, +3), drops, harass, timing attack, all-in, cheese, base trade, bio, mech, skytoss, ling bane, 12 pool, proxy 2 rax, cannon rush, 4 gate, DT rush, hatch first, worker rush, floating minerals, MMR.
Leagues, low to high: Bronze, Silver, Gold, Platinum (plat), Diamond, Master, Grandmaster (GM).
There are no heroes, items, lanes, wards, levels or teammates in this game.`,
  dota: `Dota 2 is a 5v5 game, Radiant against Dire. Every player controls one hero.
Roles: pos 1 (safelane carry), pos 2 (mid), pos 3 (offlane), pos 4 (soft support), pos 5 (hard support).
Heroes (a few of about 125): Pudge, Invoker, Anti-Mage (AM), Juggernaut, Phantom Assassin (PA), Sniper, Techies, Axe, Lion, Crystal Maiden (CM), Earthshaker, Tinker, Storm Spirit, Slark, Faceless Void, Spectre, Medusa, Legion Commander, Bristleback, Zeus, Rubick, Shadow Shaman, Ogre Magi, Witch Doctor, Windranger, Mirana, Tidehunter, Enigma, Riki, Lina, Drow Ranger, Phantom Lancer, Meepo, Wraith King, Ursa, Lifestealer, Huskar, Shadow Fiend (SF), Queen of Pain, Mars, Primal Beast, Dazzle, Io, Bounty Hunter, Spirit Breaker, Nature's Prophet, Magnus, Silencer, Luna, Sven.
Items: Black King Bar (BKB), Blink Dagger, Battle Fury, Divine Rapier, Hand of Midas, Power Treads, Phase Boots, Arcane Boots, Magic Wand, Bottle, TP scroll, observer wards, sentry wards, Smoke of Deceit, dust, Gem of True Sight, Force Staff, Glimmer Cape, Aghanim's Scepter (aghs), Desolator, Daedalus, Butterfly, Manta Style, Satanic, Heart of Tarrasque, Assault Cuirass, Shiva's Guard, Scythe of Vyse (hex), Linken's Sphere, Radiance, Eye of Skadi, Monkey King Bar (MKB), Refresher Orb, Mekansm, Pipe, Blade Mail, Shadow Blade, Diffusal Blade, Armlet, Mask of Madness, Tango, Quelling Blade.
Words players use: Roshan (rosh), Aegis, buyback, courier, creeps, last hits, denies, stacking and pulling camps, jungle, runes, ganks, smoke ganks, dewarding, towers, barracks (rax), mega creeps, high ground, the Ancient (throne), fountain, ult, BKB timing, net worth, GPM, neutral items, talents, all chat, rampage, role queue, behavior score, low priority, calibration, double down, MMR. Currency is gold.
Ranks are medals, low to high: Herald, Guardian, Crusader, Archon, Legend, Ancient, Divine, Immortal.
This is not League of Legends and not StarCraft: use Dota's own names for everything.`,
};

const ex = (text) => text.split(" / ").map((p) => ({ who: p[0], text: p.slice(3) }));
export const EXAMPLES = {
  sc2: [
    "A: cannon rushed three games in a row. i hate protoss with my whole chest / B: pull four scvs and kill the first pylon, it's not hard / A: i pulled twelve. they all died to one probe / B: how the fuck / A: micro",
    "A: why does every terran below diamond open hellion banshee into nothing / B: because it works on you / C: he had two queens at five minutes, of course it works / A: i was droning / C: 31 drones on three hatcheries. that's not droning, that's a museum",
    "A: floated 2k minerals at 180 supply and still lost to skytoss / B: what did you make / A: marines / B: into carriers and storm? / A: +3 marines / B: rip",
    "A: promoted to plat / B: nice, how / A: 12 pool every game. zero shame / B: see you back in gold when people learn to wall",
  ].map(ex),
  dota: [
    "A: our pos 1 anti-mage went battle fury into midas at 25 minutes / B: was he at least six slotted by the end / A: the end was minute 32. he had fury, midas and treads / B: richest corpse in the fountain",
    "A: who buys wards in this bracket, serious question / B: pos 5 does / C: i was pos 5. i bought a blink dagger / A: on crystal maiden? / C: it was a great blink for about four seconds / B: reported",
    "A: lost the rosh fight, lost the aegis, lost two lanes of rax right after / B: buybacks? / A: nobody had gold. our sniper bought a rapier instead / B: and / A: their pudge has a rapier now",
    "A: finally hit ancient / B: grats, how many games / A: don't ask. i spam wraith king and mute everyone at minute zero / C: let him have one night / B: fine. legend 5 misses you already though",
  ].map(ex),
};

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
  masters, master league, grandmaster, gm, starcraft, sc2`)]);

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
