-- Sven (reference hero module: melee carry with a stun and steroids).
local H = {}
H.name = "npc_dota_hero_sven"
H.spells = {
	sven_storm_bolt = { use = { fight = true, harass = false, chaser = true } },       -- kept for kills and escapes in lane
	sven_warcry = { use = { buff = true, escape = true } },
	sven_gods_strength = { use = { buff = true } },
}
H.combos = {
	{ name = "strength_bolt", range = 700, minRating = 0.25,
	  steps = { { "sven_gods_strength", on = "self", optional = true }, { "sven_warcry", on = "self", optional = true }, { "sven_storm_bolt", on = "target" } },
	  when = function(ctx, v) return ctx.me.level >= 6 end },
}
return H
