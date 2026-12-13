-- KuroLadder engine: the small built-in ability table for the reference heroes, used until herodata's generated
-- kl/data/abilities.lua lands (and merged over it afterwards, so judgment tags can live here).
-- Only what the live API cannot say: tags, effects, travel. Numbers that items and talents change are read live.
-- UNVERIFIED against 7.41/7.42 files: effect durations here are 7.3x values; the generated table replaces them.
return {
	sniper_shrapnel = { behavior = "point", team = "enemy", dmgType = "magical", radius = 400, travel = "delay", delay = 1.2,
		effect = { slow = { 10, 10, 10, 10 } }, tags = { "slow", "aoe", "dot", "wave" }, flags = { aoe = true } },
	sniper_take_aim = { behavior = "none", team = "self", tags = { "steroid" } },
	sniper_assassinate = { behavior = "target", team = "enemy", dmgType = "magical", ult = true, travel = "tracking", speed = 2500,
		tags = { "nuke" } },
	sniper_concussive_grenade = { behavior = "point", team = "enemy", radius = 375, effect = { slow = { 3 }, knockback = 475 }, tags = { "slow", "aoe" } },
	viper_poison_attack = { behavior = "target", team = "enemy", dmgType = "magical", effect = { slow = { 4 } }, tags = { "slow", "dot" }, flags = { attack = true, autocast = true } },
	viper_nethertoxin = { behavior = "point", team = "enemy", dmgType = "magical", radius = 380, effect = { break_ = { 5 } }, tags = { "aoe", "dot", "wave" }, flags = { aoe = true } },
	viper_viper_strike = { behavior = "target", team = "enemy", dmgType = "magical", ult = true, travel = "tracking", speed = 1200,
		effect = { slow = { 5 } }, tags = { "slow", "dot", "nuke" } },
	viper_nose_dive = { behavior = "point", team = "enemy", tags = { "aoe", "gapclose" } },
	sven_storm_bolt = { behavior = "target", team = "enemy", dmgType = "magical", radius = 255, travel = "tracking", speed = 1000,
		effect = { stun = { 1.4, 1.6, 1.8, 2.0 } }, tags = { "stun", "nuke", "aoe" } },
	sven_warcry = { behavior = "none", team = "self", effect = { haste = { 8 }, armor = { 6, 9, 12, 15 } }, tags = { "buff" } },
	sven_gods_strength = { behavior = "none", team = "self", ult = true, tags = { "steroid" } },
	skeleton_king_hellfire_blast = { behavior = "target", team = "enemy", dmgType = "magical", travel = "tracking", speed = 1000,
		effect = { stun = { 1.1, 1.4, 1.7, 2.0 }, slow = { 2 } }, tags = { "stun", "nuke", "dot" } },
	skeleton_king_bone_guard = { behavior = "none", team = "self", tags = { "summon" }, use = { fight = true, farm = { minUnits = 3, minMana = 0.3 } } },
	skeleton_king_vampiric_aura = { behavior = "none", team = "self", tags = { "summon" }, use = { fight = true } },
	vengefulspirit_magic_missile = { behavior = "target", team = "enemy", dmgType = "magical", travel = "tracking", speed = 1350,
		effect = { stun = { 1.2, 1.4, 1.6, 1.8 } }, tags = { "stun", "nuke" } },
	vengefulspirit_wave_of_terror = { behavior = "point", team = "enemy", dmgType = "magical", width = 300, travel = "linear", speed = 2000,
		aim = "line", effect = { armor = { -3, -4, -5, -6 } }, tags = { "nuke", "debuff", "wave", "vision" } },
	vengefulspirit_nether_swap = { behavior = "target", team = "both", ult = true, tags = { "save", "init" }, manual = true },
}
