-- Razor (heroes_b). Positions: 2, 1, 3.
--
-- Plasma Field (no target, cast point 0, 700): a ring that grows to 700 and comes back; damage and slow grow with the
--   distance from Razor (35-50 at the centre to 80-185 at the edge), each unit is hit going out and coming back.
--   Strong use: a hero at 500-700 (full damage twice), a wave, the slow on a runner at the edge. Weak use: point-blank
--   on a hero (minimum damage) or for one creep.
-- Static Link (unit 550, heroes, cast point 0.3): steals 6-24 attack damage a second for 12-18 s while the tether holds
--   (it breaks at range + 250). Strong use: on the right-clicker he is trading with (lane mid, carry in the fight),
--   with Razor staying in reach. Weak use: on a support or an int hero who barely attacks, then walking away.
-- Storm Surge (passive): lightning on attackers / nearby enemies. Unstable Current (innate).
-- Eye of the Storm (ult, 500 around him, 30 s): a strike every 0.5-0.7 s on the lowest-hp visible enemy, -armor.
--   Strong use: a fight with few creeps around him (the strikes go to heroes), a dive; weak use: in a creep wave.
-- Combos: Link the carry -> Plasma when they run to the edge -> Eye of the Storm for the kill.
-- Roles: pos 2 wins the mid with Link trades and Plasma; pos 1 farms with Plasma and fights with Link on their carry.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_razor"

local PLASMA, LINK, SURGE, EYE = "razor_plasma_field", "razor_static_link", "razor_storm_surge", "razor_eye_of_the_storm"
H.spells = { [PLASMA] = { manual = true }, [LINK] = { manual = true }, [EYE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

local function plasmaR(ctx)
	local r = Cast.Val(ctx, PLASMA, "radius")
	return r > 0 and r or 700
end
-- Plasma damage on a unit at distance d (linear from damage_min at 0 to damage_max at the radius), out and back
function H.PlasmaDmg(ctx, d)
	local lo, hi = Cast.Val(ctx, PLASMA, "damage_min"), Cast.Val(ctx, PLASMA, "damage_max")
	local f = U.clamp(d / plasmaR(ctx), 0, 1)
	return 2 * (lo + (hi - lo) * f)
end

-- The hero whose attack is worth stealing (damage per second as seen); a weak Razor takes whoever is nearest.
function H.LinkTarget(ctx, list)
	if L.Sloppy(ctx, "linknear", 0.75, 8) then return list[1] end
	local best, bv
	for _, v in ipairs(list) do
		local val = (v.dmg or 50) / math.max(0.3, v.aps or 1.6)
		local hd = L.HeroData[v.name or ""]
		if hd ~= nil and hd.attr == "int" then val = val * 0.6 end
		if bv == nil or val > bv then best, bv = v, val end
	end
	return best
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local R = plasmaR(ctx)

	-- 1. Static Link on the right-clicker he trades with / fights
	if Cast.Ready(ctx, LINK) and (sit == "fight" or sit == "gank" or sit == "lane") then
		local inR = {}
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, LINK) + 100)) do if not L.Immune(v) then inR[#inR + 1] = v end end
		if #inR > 0 then
			local v = H.LinkTarget(ctx, inR)
			local ok = (sit ~= "lane") and F.shouldFight
			if sit == "lane" then ok = F.odds > 0.45 and ctx.danger < 0.8 and L.Knows(ctx, "linklane", 0.3) end
			if v ~= nil and ok then return L.O(LINK, "target", "static link", 0.78, { target = v, walk = sit ~= "lane" }) end
		end
	end

	-- 2. Eye of the Storm: heroes near, few creeps to soak the strikes
	if Cast.Ready(ctx, EYE) and (sit == "fight" or sit == "gank") and F.shouldFight then
		local r = Cast.Val(ctx, EYE, "radius")
		if r <= 0 then r = 500 end
		local heroes = #L.Foes(ctx, r - 50)
		local creeps = L.CountAt(ctx.creeps.enemy, me.loc, r) + L.CountAt(ctx.creeps.neutral or {}, me.loc, r)
		if heroes >= 1 and (creeps <= heroes + 1 or L.Sloppy(ctx, "eyewave", 0.7, 8)) then
			return L.O(EYE, "self", "eye " .. heroes .. "h " .. creeps .. "c", 0.8)
		end
	end

	-- 3. Plasma Field on heroes: best at the edge
	if Cast.Ready(ctx, PLASMA) and #foes > 0 then
		local best, bd = nil, 0
		for _, v in ipairs(L.Foes(ctx, R)) do
			if not L.Immune(v) then
				local d = L.Dist(ctx, v)
				if d > bd then best, bd = v, d end
			end
		end
		if best ~= nil then
			local edge = bd >= R * L.Est(ctx, "plasmaedge", 0.55)
			if L.Sloppy(ctx, "plasmanear", 0.8, 5) then edge = true end
			local kill = L.Kills(ctx, "plasmakill" .. best.pid, Cast.Resist(best, H.PlasmaDmg(ctx, bd), "magical"), best, 1)
			if sit == "retreat" and me.lastHitByHero < 2 and bd > R * 0.5 then return L.O(PLASMA, "self", "plasma chaser", 0.85) end
			if (sit == "fight" or sit == "gank") and (edge or kill) then return L.O(PLASMA, "self", "plasma fight", 0.78) end
			if sit == "lane" and edge and me.manaPct > L.Est(ctx, "plasmalane", 0.5) then
				local creeps = L.CountAt(ctx.creeps.enemy, me.loc, R)
				if creeps >= 2 or kill then return L.O(PLASMA, "self", "plasma harass", 0.55) end
			end
		end
	end

	-- 4. farm: a wave / camp in the ring
	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, PLASMA) or ctx.me.manaPct < 0.4 or #L.Foes(ctx, 1300) > 0 then return nil end
	local R = plasmaR(ctx)
	local n = L.CountAt(ctx.creeps.enemy, ctx.me.loc, R - 50) + L.CountAt(ctx.creeps.neutral or {}, ctx.me.loc, R - 50)
	if n >= 3 and L.Knows(ctx, "plasmafarm", 0.3) then return L.O(PLASMA, "self", "plasma farm " .. n, 0.35) end
	return nil
end

-- Lane: a ranged mid who trades with Link up.
function H.Lane(ctx, plan)
	if Cast.Ready(ctx, LINK) then plan.harass = math.max(plan.harass or 0, 0.45) end
	return plan
end
return H
