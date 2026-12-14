-- Leshrac (heroes_d). Positions: 2 (sometimes 3, 4).
--
-- Split Earth (point 650, 0.7 s cast + 0.35 s delay, 150-210 radius, 11 s): 115-280 magic, 1.7 s stun. Strong use:
--   on a held / channeling / slowed (Lightning Storm) target, led a little on a runner, on the clump. Weak use: on a
--   hero walking freely across the 1 s it takes (he steps out), from max range at a juker.
-- Diabolic Edict (no target, 450, 8 s of 40 explosions on random enemies; buildings too): Strong use: under an enemy
--   tower with no creeps (every explosion on the tower), in a fight on a lone hero. Weak use: in a creep wave in a
--   fight (the explosions spread over creeps).
-- Lightning Storm (unit 600, 4 s): bounces 5-11 times in 450, 90-240 magic and a 75% slow. Strong use: the slow
--   before Split Earth, wave clear, the lane trade on the hero among his creeps. Weak use: none really, it is spam.
-- Pulse Nova (ult, toggle, mana each second): 80-180 magic each second to everything in 500. Strong use: on in a
--   fight or a big farm, off as soon as nothing is in reach (it burns mana). Weak use: left on while walking.
-- Defilement (innate): more area from intelligence.
-- Combos: Lightning Storm (slow) -> Split Earth -> Edict -> Pulse Nova on; Edict on an undefended tower.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_leshrac"

local SPLIT, EDICT, STORM, NOVA, GREATER = "leshrac_split_earth", "leshrac_diabolic_edict", "leshrac_lightning_storm", "leshrac_pulse_nova",
	"leshrac_greater_lightning_storm"
H.spells = { [SPLIT] = { manual = true }, [EDICT] = { manual = true }, [STORM] = { manual = true }, [NOVA] = { manual = true },
	[GREATER] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function novaR(ctx)
	local r = Cast.Val(ctx, NOVA, "radius")
	return r > 0 and r or 500
end
local function splitR(ctx)
	local r = Cast.Val(ctx, SPLIT, "radius")
	return r > 0 and r or 170
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1300)
	local inNova = #L.Foes(ctx, novaR(ctx) - 30)
	local creepsNova = L.CountAt(ctx.creeps.enemy, me.loc, novaR(ctx) - 50) + L.CountAt(ctx.creeps.neutral or {}, me.loc, novaR(ctx) - 50)

	-- 1. Pulse Nova on / off (a weak Leshrac leaves it on walking)
	if Cast.Ready(ctx, NOVA) and GameTime() - (hm.novaAt or -99) > 1.2 then
		local on = L.ToggleOn(ctx, NOVA)
		local reach = on and #L.Foes(ctx, novaR(ctx) + 300) or inNova      -- keeps it on while closing in a fight
		local want = (reach > 0 and (sit == "fight" or sit == "gank" or sit == "retreat")) or ((sit == "farm" or sit == "push") and creepsNova >= 3 and me.manaPct > 0.4)
		if on and not want and L.Sloppy(ctx, "novaleft", 0.7, 10) then want = true end
		if want ~= on then
			hm.novaAt = GameTime()
			return L.O(NOVA, "toggle", want and "nova on" or "nova off", 0.7, { instant = true })
		end
	end
	if #foes == 0 then
		if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
		return nil
	end

	-- 2. channels: Split Earth on them
	if Cast.Ready(ctx, SPLIT) then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SPLIT) + 100)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(SPLIT, "point", "split channel", 0.9, { loc = v.loc }) end
		end
	end

	if sit == "fight" or sit == "gank" or sit == "retreat" or (sit == "lane" and (F.killChance or 0) > 0.5) then
		local v = (sit == "retreat") and foes[1] or F.target
		if v ~= nil and (v.unit == nil or L.Immune(v)) then v = nil end
		-- 3. Split Earth: the clump, a held / slowed target, a led runner (a weak Lesh splits free movers at their feet)
		if Cast.Ready(ctx, SPLIT) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, SPLIT) + 200), splitR(ctx) - 20, Cast.Range(ctx, SPLIT))
			if loc ~= nil and n >= 2 then return L.O(SPLIT, "point", "split " .. n, 0.86, { loc = loc }) end
			if v ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, SPLIT) + 100 then
				local held = L.Disabled(v) or L.Rooted(v) or L.CastSince(ctx, STORM, GameTime() - 1.0)
				if held then return L.O(SPLIT, "point", "split held", 0.84, { loc = v.loc }) end
				if L.Steady(v) > 0.7 and L.Knows(ctx, "splitlead", 0.4) then return L.O(SPLIT, "point", "split led", 0.78, { loc = v.loc, target = v, aim = "lead" }) end
				if L.Sloppy(ctx, "splitfree", 0.6, 5) then return L.O(SPLIT, "point", "split free", 0.7, { loc = v.loc }) end
			end
		end
		-- 4. Lightning Storm: the slow for the Split, damage
		if Cast.Ready(ctx, STORM) and v ~= nil and Cast.InRange(ctx, STORM, v, 100) then
			return L.O(STORM, "target", "storm", 0.76, { target = v.unit })
		end
		-- 5. Edict when the heroes in 450 are not drowned in creeps
		if Cast.Ready(ctx, EDICT) and sit ~= "retreat" then
			local heroes = #L.Foes(ctx, 400)
			local creeps = L.CountAt(ctx.creeps.enemy, me.loc, 450)
			if heroes >= 1 and (creeps <= heroes * 2 or L.Sloppy(ctx, "edictwave", 0.5, 6)) then return L.O(EDICT, "self", "edict " .. heroes, 0.72) end
		end
		if Cast.Ready(ctx, GREATER) and inNova >= 1 then return L.O(GREATER, "self", "greater storm", 0.7) end
		return nil
	end

	-- 6. lane: Lightning Storm on the hero among his creeps when mana allows
	if sit == "lane" and Cast.Ready(ctx, STORM) and me.manaPct > L.Est(ctx, "stormlane", 0.55) and ctx.danger < 0.8 then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, STORM) + 50)) do
			if not L.Immune(v) and L.CountAt(ctx.creeps.enemy, v.loc, 450) >= 1 and L.Knows(ctx, "stormharass", 0.25) then
				return L.O(STORM, "target", "storm harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end
	return nil
end

-- Farm: Lightning Storm the wave / camp; Edict a tower with no defenders (push)
function H.Farm(ctx, group)
	local me = ctx.me
	if #L.Foes(ctx, 1300) > 0 then return nil end
	local tw = ctx.towers.enemy
	if ctx.sit == "push" and Cast.Ready(ctx, EDICT) and tw ~= nil and U.valid(tw) and U.dist(me.loc, tw:GetLocation()) < 400
		and L.CountAt(ctx.creeps.enemy, me.loc, 450) <= 1 and L.Knows(ctx, "edicttower", 0.3) then
		return L.O(EDICT, "self", "edict tower", 0.5)
	end
	if Cast.Ready(ctx, STORM) and me.manaPct > 0.4 then
		local units = (group and group.units) or ctx.creeps.neutral or {}
		if #units == 0 then units = ctx.creeps.enemy end
		for _, c in ipairs(units) do
			if U.valid(c) and U.dist(me.loc, c:GetLocation()) <= Cast.Range(ctx, STORM) and #units >= 2 then
				return L.O(STORM, "target", "storm farm", 0.35, { target = c })
			end
		end
	end
	return nil
end

return H
