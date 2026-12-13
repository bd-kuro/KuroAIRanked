-- Treant Protector (heroes_d). Positions: 5, 4 (sometimes 3).
--
-- Nature's Grasp (point 1500, 23-17 s): vines grow from Treant toward the point for 9-12 s; enemies on them are
--   slowed 25-40% and take 35-80 magic a second (more next to trees). Strong use: along a runner's path, across a
--   chokepoint in a fight, lane zoning on the enemy support. Weak use: behind himself into nothing.
-- Leech Seed (on his attack, 150, 15-6 s): roots 0.75-1.5 s and pulses heal to allies around while it damages.
--   Strong use: on the hero he is hitting in lane / a fight (a root and a heal), a ranged hero kept in place.
-- Living Armor (any ally unit, anywhere, 24-15 s): 12 s of damage block and regen. Strong use: on the ally being
--   hit right now (anywhere on the map), on a tower under push. Weak use: on full-hp allies far from any fight.
-- Eyes in the Forest (scepter, a tree): vision; Overgrowth from it.
-- Overgrowth (no target, 800, 3-5 s root, ult): roots every enemy in 800 (no blinks, no moves), damage over time.
--   Strong use: on 3+ (2 in a small fight) as his team commits, the save when they dive an ally. Weak use: on one
--   hero, or rooting heroes that have nothing to fear from staying (no damage of ours there).
-- Nature's Guise (innate): invisible near trees, faster in them.
-- Combos: Overgrowth -> Nature's Grasp under them -> Leech Seed hits; Living Armor on the dive target.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_treant"

local GRASP, SEED, ARMOR, EYES, OVER = "treant_natures_grasp", "treant_leech_seed", "treant_living_armor", "treant_eyes_in_the_forest", "treant_overgrowth"
H.spells = { [GRASP] = { manual = true }, [SEED] = { manual = true }, [ARMOR] = { manual = true }, [EYES] = { manual = true },
	[OVER] = { manual = true } }
H.items = { blink = { mode = "init" } }

local function overR(ctx)
	local r = Cast.Val(ctx, OVER, "radius")
	return r > 0 and r or 800
end

-- the ally (anywhere the team sees) who most needs Living Armor now: being hit and hurt
local function armorTarget(ctx)
	local best, bs
	for _, a in pairs(ctx.W.allies or {}) do
		if a.alive and a.unit ~= nil and U.valid(a.unit) and a.unit ~= ctx.bot then
			local ok, hit = pcall(a.unit.WasRecentlyDamagedByAnyHero, a.unit, 1.5)
			local pct = a.hpPct or 1
			if ok and hit and pct < 0.75 and (bs == nil or pct < bs) then best, bs = a, pct end
		end
	end
	for _, a in ipairs(ctx.allies) do
		local pct = a.hpPct or 1
		local ok, hit = pcall(a.unit.WasRecentlyDamagedByAnyHero, a.unit, 1.5)
		if ok and hit and pct < 0.75 and (bs == nil or pct < bs) then best, bs = a, pct end
	end
	return best
end
H.ArmorTarget = armorTarget

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight

	-- 1. Living Armor: the ally being hit, anywhere (a weak Treant only sees the ones next to him)
	if Cast.Ready(ctx, ARMOR) then
		local a = armorTarget(ctx)
		if a ~= nil and (L.Dist(ctx, a) < 1600 or L.Knows(ctx, "armorglobal", 0.4)) then
			return L.O(ARMOR, "target", "living armor", 0.82, { target = a.unit, walk = false })
		end
		if me.hpPct < 0.6 and me.lastHitByHero < 1.5 then return L.O(ARMOR, "target", "living armor self", 0.8, { target = ctx.bot }) end
	end

	local foes = L.Foes(ctx, 1500)
	if #foes == 0 then return nil end

	-- 2. Overgrowth: 3+ in 800 (2 in a small fight), or the save when they dive an ally next to him
	if Cast.Ready(ctx, OVER) and (sit == "fight" or sit == "retreat" or sit == "gank") then
		local n = #L.Foes(ctx, overR(ctx) - 80)
		local need = (#foes >= 3 and L.Knows(ctx, "overwait", 0.45)) and 3 or 2
		local save = Fight.Save(ctx)
		if (n >= need and (F.shouldFight or sit ~= "fight")) or (save ~= nil and save.loc ~= nil and L.Dist(ctx, save) < 700 and n >= 1)
			or (n == 1 and L.Sloppy(ctx, "overone", 0.5, 8)) then
			return L.O(OVER, "self", "overgrowth " .. n, 0.88)
		end
		local bl = L.Blink(ctx)
		if bl ~= nil and sit == "fight" and F.shouldFight then
			local loc, bn = Cast.BestAoE(ctx, L.Foes(ctx, 1150 + overR(ctx)), overR(ctx) - 150, 1150)
			if loc ~= nil and bn >= 3 and U.dist(loc, me.loc) > overR(ctx) - 150 then return L.O(bl, "point", "blink overgrowth " .. bn, 0.86, { loc = loc, clamp = true }) end
		end
	end

	local v = F.target
	if v ~= nil and (v.unit == nil or L.Immune(v)) then v = nil end
	if sit == "fight" or sit == "gank" or sit == "lane" then
		-- 3. Leech Seed on the hero he can hit
		if Cast.Ready(ctx, SEED) then
			local w = v or L.Foes(ctx, 300)[1]
			if w ~= nil and L.Dist(ctx, w) <= me.range + 120 and (sit ~= "lane" or me.manaPct > 0.4) then
				return L.O(SEED, "target", "leech seed", 0.72, { target = w.unit, attack = true })
			end
		end
		-- 4. Nature's Grasp: along the target's path in a fight / gank (from him through the target)
		if Cast.Ready(ctx, GRASP) and v ~= nil and sit ~= "lane" and L.Dist(ctx, v) <= Cast.Range(ctx, GRASP) then
			return L.O(GRASP, "point", "grasp", 0.7, { loc = U.toward(me.loc, v.loc, L.Dist(ctx, v) + 300), clamp = true })
		end
	end
	-- 5. running: the vines behind him toward the chaser
	if sit == "retreat" and Cast.Ready(ctx, GRASP) then
		local c = foes[1]
		if c ~= nil and L.Dist(ctx, c) < 900 then return L.O(GRASP, "point", "grasp chaser", 0.82, { loc = c.loc, clamp = true }) end
	end
	-- 6. lane zoning: vines under their support when mana allows
	if sit == "lane" and Cast.Ready(ctx, GRASP) and me.manaPct > L.Est(ctx, "grasplane", 0.7) and L.Knows(ctx, "graspzone", 0.4) then
		local w = L.Weakest(L.Foes(ctx, 1100))
		if w ~= nil then return L.O(GRASP, "point", "grasp lane", 0.45, { loc = w.loc, walk = false }) end
	end
	return nil
end

return H
