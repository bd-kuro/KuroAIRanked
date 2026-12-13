-- Vengeful Spirit (reference hero module: support with a stun and a save).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local H = {}
H.name = "npc_dota_hero_vengefulspirit"
H.spells = {
	vengefulspirit_magic_missile = { use = { fight = true, harass = { minMana = 0.7 }, chaser = true } },
	vengefulspirit_wave_of_terror = { use = { fight = true, harass = { minMana = 0.6 }, farm = false } },
	vengefulspirit_nether_swap = { manual = true },
}
function H.Think(ctx, sit)
	-- Nether Swap as a save: a core about to die is swapped out when the bot itself is healthier and further back
	if (sit == "fight" or sit == "retreat") and Cast.Ready(ctx, "vengefulspirit_nether_swap") then
		local a = Fight.Save(ctx)
		if a ~= nil and (a.pos or 5) <= 3 and ctx.me.hpPct > 0.5 and Cast.InRange(ctx, "vengefulspirit_nether_swap", a.unit)
			and ctx.base ~= nil and U.dist(ctx.me.loc, ctx.base) < U.dist(a.loc, ctx.base) - 300 then
			return { ability = "vengefulspirit_nether_swap", on = "target", target = a.unit, why = "swap save", prio = 0.95 }
		end
	end
	return nil
end
return H
