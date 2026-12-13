-- Sniper (reference hero module: ranged right-click core). Everything not written here is played by generic.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local H = {}
H.name = "npc_dota_hero_sniper"
H.spells = {
	sniper_shrapnel = { use = { fight = { minHeroes = 1 }, harass = false, farm = { minUnits = 4, minMana = 0.5 }, chaser = true } },
	sniper_take_aim = { use = { buff = true } },
	sniper_assassinate = { use = { fight = { minHeroes = 9, orKill = true }, harass = false } },      -- only to kill
}
function H.Think(ctx, sit)
	-- Assassinate finishes someone who got away: any enemy in sight inside its range that it kills, when nobody is on the bot
	if sit ~= "retreat" and Cast.Ready(ctx, "sniper_assassinate") and ctx.me.lastHitByHero > 1.5 then
		for _, v in pairs(ctx.view) do
			if v.live and v.unit and v.hp and not v.immune and Cast.InRange(ctx, "sniper_assassinate", v) and U.dist(ctx.me.loc, v.loc) > ctx.me.range + 100
				and Cast.Damage(ctx, "sniper_assassinate", v) >= v.hp + (v.hpRegen or 0) * 2.5 then
				return { ability = "sniper_assassinate", on = "target", target = v.unit, why = "finish", prio = 0.8, walk = false }
			end
		end
	end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.5)     -- 550+ range: free hits on melee heroes
	return plan
end
H.items = { item_hurricane_pike = { mode = "escape" } }
return H
