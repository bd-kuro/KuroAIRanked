-- Viper (reference hero module: lane-dominating ranged core).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local H = {}
H.name = "npc_dota_hero_viper"
H.spells = {
	viper_poison_attack = { manual = true },           -- an attack modifier: used through H.Think below
	viper_nethertoxin = { use = { fight = { minHeroes = 1 }, harass = { minMana = 0.6 }, farm = { minUnits = 3, minMana = 0.5 } } },
	viper_viper_strike = { use = { fight = { minHeroes = 1, orKill = true }, harass = false } },
}
function H.Think(ctx, sit)
	-- Poison Attack: on the hero the bot is hitting (harass in lane with mana to spare, always in a fight)
	local ab = Cast.Ready(ctx, "viper_poison_attack")
	if ab == nil then return nil end
	local v = ctx.fight.target
	if v == nil or v.unit == nil or v.immune then return nil end
	local inReach = U.dist(ctx.me.loc, v.loc) <= ctx.me.range + ctx.me.hull + 24
	if sit == "fight" and ctx.fight.shouldFight then
		return { ability = "viper_poison_attack", on = "target", target = v.unit, why = "poison", prio = 0.55, attack = true }
	end
	if sit == "lane" and inReach and ctx.me.manaPct > 0.5 and ctx.danger < 0.8 then
		return { ability = "viper_poison_attack", on = "target", target = v.unit, why = "poison harass", prio = 0.45, walk = false, attack = true }
	end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.6)
	plan.posture = "trade"
	return plan
end
return H
