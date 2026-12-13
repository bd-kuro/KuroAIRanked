-- Dark Seer (heroes_d). Positions: 3 (offlane), sometimes 4.
--
-- Vacuum (point 450-600, radius 325-550, 50-26 s): pulls every enemy in the area to its centre (0.3-0.6 s) and deals
--   70-250 magic. Strong use: blink -> Vacuum on the most heroes, then the Wall on the pile; pulling a hero out of
--   the trees / off a high ground edge; cancelling a channel. Weak use: Vacuum on one hero with nothing to follow,
--   or Vacuum that pulls them apart (aimed past the clump).
-- Ion Shell (unit 800, allies or enemies, 9 s): a 20-26 s shell that deals 30-90/s to enemies within 275 of its
--   carrier. Strong use: on himself / an ally melee core to win the lane and farm fast, on the frontliner of a fight,
--   on an enemy creep next to their supports in lane (pos 3 trick). Weak use: on a ranged hero who stands back, or
--   left unused while the mana is there.
-- Surge (ally 600, 24-9 s): 550 move speed for 3-6 s. Strong use: the save (an ally being chased), the chase / the
--   initiation of the core, himself to escape or to rotate. Weak use: on whoever is near when nobody is running.
-- Normal Punch (innate on the hit): a strong hit after a blink, makes an illusion of a hero it kills.
-- Wall of Replica (vector, 1000, 80 s): a 1300 wide wall for 30 s; every enemy hero that crosses it is slowed and
--   gets an illusion fighting for us. Strong use: right after the Vacuum, on the pile. Weak use: across an empty lane.
--   GUESS: no vector order in the bot API; cast as a point on the pile (the wall is assumed to run across the
--   caster's line of sight through that point, which covers a pile).
-- Combos: blink -> Vacuum -> Wall of Replica; Ion Shell on the core before the fight, Surge on the core to go in.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_dark_seer"

local VAC, SHELL, SURGE, WALL = "dark_seer_vacuum", "dark_seer_ion_shell", "dark_seer_surge", "dark_seer_wall_of_replica"
H.spells = { [VAC] = { manual = true }, [SHELL] = { manual = true }, [SURGE] = { manual = true }, [WALL] = { manual = true } }
H.items = { blink = { mode = "init" } }

local function shelled(u)
	if u == nil then return false end
	local ok, v = pcall(u.HasModifier, u, "modifier_dark_seer_ion_shell")     -- GUESS: modifier name
	return ok and v == true
end

-- the Vacuum spot with the most enemy heroes (and how many)
local function vacSpot(ctx, from, reach)
	local r = Cast.Radius(ctx, VAC)
	if r <= 0 then r = 400 end
	return Cast.BestAoE(ctx, L.Foes(ctx, reach + r, from), r - 30, reach)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- 0. right after our Vacuum: the Wall on the pile
	if Cast.Ready(ctx, WALL) and L.CastSince(ctx, VAC, t - 1.2) then
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1200), 350, Cast.Range(ctx, WALL))
		if loc ~= nil and n >= 1 then return L.O(WALL, "point", "wall after vacuum " .. n, 0.92, { loc = loc, instant = true }) end
	end

	-- 1. the save: Surge on the ally being chased (or himself)
	if Cast.Ready(ctx, SURGE) and (sit == "fight" or sit == "retreat" or sit == "lane") then
		local a = Fight.Save(ctx) or D.AllyInTrouble(ctx, Cast.Range(ctx, SURGE) + 100, 0.35)
		if a ~= nil and a.unit ~= nil and L.Knows(ctx, "surgesave", 0.3) then
			return L.O(SURGE, "target", "surge save", 0.9, { target = a.unit })
		end
		if sit == "retreat" and #L.Foes(ctx, 800) > 0 then return L.O(SURGE, "target", "surge out", 0.86, { target = ctx.bot }) end
	end

	-- 2. a channel in Vacuum reach
	if Cast.Ready(ctx, VAC) then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, VAC) + Cast.Radius(ctx, VAC) - 50 then
				return L.O(VAC, "point", "vacuum channel", 0.9, { loc = U.toward(v.loc, me.loc, Cast.Radius(ctx, VAC) * 0.5), clamp = true })
			end
		end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #foes > 0 then
		-- 3. blink -> Vacuum onto 2+ (3 when there are 3 to get), else Vacuum from where he stands
		local need = (#foes >= 3 and L.Knows(ctx, "vacwait", 0.5)) and 3 or 2
		if Cast.Ready(ctx, VAC) then
			local reach = Cast.Range(ctx, VAC)
			local loc, n = vacSpot(ctx, me.loc, reach)
			if loc ~= nil and n >= need then return L.O(VAC, "point", "vacuum " .. n, 0.88, { loc = loc }) end
			local bl = L.Blink(ctx)
			if bl ~= nil then
				local bloc, bn = vacSpot(ctx, me.loc, 1150 + reach - 100)
				if bloc ~= nil and bn >= need and U.dist(me.loc, bloc) > reach then
					return L.O(bl, "point", "blink for vacuum " .. bn, 0.88, { loc = U.toward(me.loc, bloc, math.min(1150, U.dist(me.loc, bloc) - reach * 0.5)), clamp = true })
				end
			end
			-- a weak Seer vacuums the lone focus
			if F.target ~= nil and F.target.unit ~= nil and L.Sloppy(ctx, "vacone", 0.6, 8) and L.Dist(ctx, F.target) <= reach then
				return L.O(VAC, "point", "vacuum one", 0.7, { loc = F.target.loc })
			end
		end
		-- 4. Wall on 2+ when the Vacuum is down
		if Cast.Ready(ctx, WALL) and not Cast.Ready(ctx, VAC) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1300), 400, Cast.Range(ctx, WALL))
			if loc ~= nil and n >= 2 then return L.O(WALL, "point", "wall " .. n, 0.8, { loc = loc }) end
		end
		-- 5. Ion Shell on the frontliner (an ally melee on them, or himself)
		if Cast.Ready(ctx, SHELL) then
			local best
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, SHELL))) do
				if not shelled(a.unit) and #L.Foes(ctx, 350, a.loc) > 0 then best = a.unit break end
			end
			if best == nil and not shelled(ctx.bot) and #L.Foes(ctx, 350) > 0 then best = ctx.bot end
			if best ~= nil then return L.O(SHELL, "target", "shell front", 0.7, { target = best }) end
		end
		-- 6. Surge the core in
		if Cast.Ready(ctx, SURGE) and F.target ~= nil then
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, SURGE))) do
				if (a.pos or 5) <= 2 and a.loc ~= nil and F.target.loc ~= nil and U.dist(a.loc, F.target.loc) > 600 then
					return L.O(SURGE, "target", "surge core in", 0.65, { target = a.unit })
				end
			end
		end
		return nil
	end

	-- 7. lane: Ion Shell on himself (melee contest) or on a creep next to their heroes; Vacuum + kill with the partner
	if sit == "lane" then
		if Cast.Ready(ctx, SHELL) and me.manaPct > L.Est(ctx, "shellmana", 0.4) then
			for _, c in ipairs(ctx.creeps.enemy) do
				if U.valid(c) and not shelled(c) and L.CountAt(foes, c:GetLocation(), 300) > 0 and L.Knows(ctx, "shellcreep", 0.55)
					and U.dist(me.loc, c:GetLocation()) <= Cast.Range(ctx, SHELL) then
					return L.O(SHELL, "target", "shell their creep", 0.55, { target = c, walk = false })
				end
			end
			if not shelled(ctx.bot) and L.CountAt(ctx.creeps.enemy, me.loc, 500) >= 2 then return L.O(SHELL, "target", "shell self lane", 0.5, { target = ctx.bot }) end
		end
		if Cast.Ready(ctx, VAC) and (F.killChance or 0) > 0.55 and #L.Allies(ctx, 900) > 0 then
			local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, VAC) + 200))
			if v ~= nil then return L.O(VAC, "point", "vacuum lane kill", 0.7, { loc = v.loc }) end
		end
		return nil
	end
	if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
	return nil
end

-- Farm: Ion Shell on himself; Vacuum a big camp into one spot with spare mana (strong Seer)
function H.Farm(ctx, group)
	local me = ctx.me
	if #L.Foes(ctx, 1300) > 0 then return nil end
	if Cast.Ready(ctx, SHELL) and not shelled(ctx.bot) and me.manaPct > 0.3 then
		local n = L.CountAt((group and group.units) or ctx.creeps.neutral or {}, me.loc, 700) + L.CountAt(ctx.creeps.enemy, me.loc, 700)
		if n >= 2 then return L.O(SHELL, "target", "shell farm", 0.4, { target = ctx.bot }) end
	end
	return nil
end

return H
