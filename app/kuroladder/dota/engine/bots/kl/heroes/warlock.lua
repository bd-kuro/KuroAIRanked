-- Warlock (heroes_a). Positions: 5, 4.
--
-- Fatal Bonds (unit 1000: links the target and up to 5 more enemies within 700 for 18 s; 15-24% of damage on one goes
--   to all): the start of a teamfight, before the Golem and Upheaval. Strong use: on the hero standing among his team
--   (more heroes linked, fewer creeps); weak use: on a lone hero next to a creep wave (the links go to creeps).
-- Shadow Word (unit 650-800, 10 s: heals an ally or burns an enemy by 15-45 per half second): the lane's heal on the
--   carry after a trade and the long poke on their hero; in a fight, the heal on the ally being hit.
-- Upheaval (point 800, channel 10-16 s: a 575-650 area whose slow grows each second; imps spawn): the zone and the
--   slow in a long fight or a high-ground defence. Strong use: from behind his team on two or more who must stay;
--   weak use: channelled in front of them, alone, where he is the first one hit.
-- Chaotic Offering (ult, point 900: 0.5 s later a 600 stun for 0.8 s and a Golem for 60 s): on two or more, the Golem
--   tanks and burns. Also the push / defence body. Weak use: on one hero, or to farm.
-- Eldritch Summoning (innate): imps from his spells.
-- Combos: Fatal Bonds -> Chaotic Offering -> Upheaval.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_warlock"

local BONDS, WORD, UPHEAVAL, RAIN = "warlock_fatal_bonds", "warlock_shadow_word", "warlock_upheaval", "warlock_rain_of_chaos"
H.spells = { [BONDS] = { manual = true }, [WORD] = { manual = true }, [UPHEAVAL] = { manual = true }, [RAIN] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" }, blink = { mode = "init" } }

-- heroes / creeps Fatal Bonds would link from v (heroes count first: the links go to the nearest units)
function H.BondsValue(ctx, v)
	local r = Cast.Val(ctx, BONDS, "search_aoe")
	if r <= 0 then r = 700 end
	local cnt = Cast.Val(ctx, BONDS, "count")
	if cnt <= 0 then cnt = 6 end
	local heroes = #A.Hittable(ctx, r, v.loc)
	local creeps = L.CountAt(ctx.creeps.enemy, v.loc, r)
	return heroes, math.min(creeps, cnt - heroes)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local fighting = go or sit == "defend" or sit == "retreat"

	-- 1. Shadow Word heal on the ally about to die (or himself)
	if Cast.Ready(ctx, WORD) and #foes > 0 then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) < Cast.Range(ctx, WORD) + 100 then return L.O(WORD, "target", "word heal save", 0.86, { target = a.unit }) end
	end
	if #foes == 0 then
		-- the lane / farm heal on a hurt ally (the carry after a trade)
		if Cast.Ready(ctx, WORD) and me.manaPct > 0.6 and (sit == "lane" or sit == "farm" or sit == "idle") then
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, WORD))) do
				if (a.hpPct or 1) < 0.6 then return L.O(WORD, "target", "word heal", 0.4, { target = a.unit, walk = false }) end
			end
		end
		return nil
	end

	-- 2. Fatal Bonds: the hero among his team at the fight start
	if Cast.Ready(ctx, BONDS) and fighting then
		local best, bh, bc
		for _, w in ipairs(A.Hittable(ctx, Cast.Range(ctx, BONDS) + 100)) do
			local h, c = H.BondsValue(ctx, w)
			if bh == nil or h > bh or (h == bh and c < bc) then best, bh, bc = w, h, c end
		end
		local need = 2
		if L.Sloppy(ctx, "bondsone", 0.6, 8) then need = 1 end
		if best ~= nil and bh >= need then return L.O(BONDS, "target", "bonds " .. bh, 0.8, { target = best.unit }) end
	end
	-- 3. Chaotic Offering: two or more (three when there are three)
	if Cast.Ready(ctx, RAIN) and fighting then
		local loc, n = A.Clump(ctx, 520, Cast.Range(ctx, RAIN))
		local need = 2
		if L.Sloppy(ctx, "rainone", 0.6, 8) then need = 1 end
		if loc ~= nil and n >= need then return L.O(RAIN, "point", "chaotic offering " .. n, 0.86, { loc = loc }) end
	end
	-- 4. Upheaval from behind his team on two or more (or in a defence), never as the front man
	if Cast.Ready(ctx, UPHEAVAL) and fighting then
		local r = Cast.Val(ctx, UPHEAVAL, "aoe")
		if r <= 0 then r = 575 end
		local loc, n = A.Clump(ctx, r - 100, Cast.Range(ctx, UPHEAVAL))
		local front = #L.Foes(ctx, 500) > 0 and #L.Allies(ctx, 500) == 0
		if L.Sloppy(ctx, "upfront", 0.6, 8) then front = false end
		if loc ~= nil and n >= 2 and not front then return L.O(UPHEAVAL, "point", "upheaval " .. n, 0.7, { loc = loc }) end
	end
	-- 5. Shadow Word: heal the ally being hit; burn the fight target; lane poke
	if Cast.Ready(ctx, WORD) then
		local range = Cast.Range(ctx, WORD) + 100
		local hurt = A.HurtAllies(ctx, range, 1.5)[1]
		if hurt ~= nil and (hurt.hpPct or 1) < 0.7 and fighting then return L.O(WORD, "target", "word heal", 0.66, { target = hurt.unit }) end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then return L.O(WORD, "target", "word burn", 0.6, { target = v.unit }) end
		if sit == "lane" and ctx.danger < 0.85 and me.manaPct > L.Est(ctx, "wordmana", 0.55) then
			if hurt ~= nil and (hurt.hpPct or 1) < 0.75 then return L.O(WORD, "target", "word heal lane", 0.5, { target = hurt.unit, walk = false }) end
			local w = A.Hittable(ctx, range)[1]
			if w ~= nil then return L.O(WORD, "target", "word poke", 0.45, { target = w.unit, walk = false }) end
		end
	end
	return nil
end
return H
