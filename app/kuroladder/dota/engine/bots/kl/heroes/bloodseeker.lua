-- Bloodseeker (heroes_b). Positions: 1, 2, 3.
--
-- Bloodrage (no target, ally or himself): attack speed and spell amp for 8 s (and it costs a little hp). Strong use: on
--   himself before every fight and camp, on a team-mate core when he is not hitting; weak use: forgotten.
-- Blood Rite (point 1500, 600, lands 2.6 s after the cast): pure damage and a 3-6 s silence. Strong use: on a held /
--   channelling / standing hero (or one walking in a straight line, led), a camp he is about to clear; weak use: on a
--   walking hero's current spot (he is gone in 2.6 s).
-- Thirst (passive): speed and vision on hurt heroes. Sanguivore (innate): heals on kills.
-- Rupture (ult, unit 800): pure damage when the target moves, for 7-11 s. Strong use: on the hero who has to run or
--   blink (mobile cores, the escape), the fight target; weak use: on a stunned / rooted hero who will not move.
-- Combos: Bloodrage -> Rupture -> Blood Rite where he stops; Blood Rite onto a team-mate's stun.
-- Roles: pos 1 farms with Bloodrage + Rite on camps and hunts low heroes; pos 2/3 gank with Rupture.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_bloodseeker"

local RAGE, RITE, THIRST, RUPTURE = "bloodseeker_bloodrage", "bloodseeker_blood_bath", "bloodseeker_thirst", "bloodseeker_rupture"
H.spells = { [RAGE] = { manual = true }, [RITE] = { manual = true }, [RUPTURE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function riteR(ctx)
	local r = Cast.Val(ctx, RITE, "radius")
	return r > 0 and r or 600
end
local function raged(ctx)
	local lc = ctx.mem.lastCast
	return lc ~= nil and lc.name == RAGE and GameTime() - lc.at < Cast.Val(ctx, RAGE, "duration") - 0.5
end

-- Where Blood Rite lands on v, or nil when it would miss (2.6 s delay): a held / channelling hero, a standing one, or
-- a straight walker led by a strong Bloodseeker. A weak one drops it on the current spot.
function H.RiteSpot(ctx, v)
	if L.Disabled(v) or L.Rooted(v) or L.Channeling(v) then return v.loc end
	local delay = Cast.Val(ctx, RITE, "delay") + Cast.CastPoint(ctx, RITE)
	local steady = L.Steady(v)
	local moving = v.unit ~= nil and U.dist(Cast.Lead(ctx, v, 0, 1) or v.loc, v.loc) > 60
	if not moving then return v.loc end
	if steady > 0.95 and L.Knows(ctx, "ritelead", 0.5) then
		local p = Cast.Lead(ctx, v, 0, delay * 0.85)
		if p ~= nil then return p end
	end
	if L.Sloppy(ctx, "ritefeet", 0.8, 6) then return v.loc end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)

	-- 1. Rupture: the target who will run (not one held in place)
	if Cast.Ready(ctx, RUPTURE) and (sit == "fight" or sit == "gank") and F.shouldFight then
		local v = F.target
		if v ~= nil and v.live and U.seen(v.unit) and L.Dist(ctx, v) <= Cast.Range(ctx, RUPTURE) + 150 then
			local held = L.Disabled(v) or L.Rooted(v)
			if not held or L.Sloppy(ctx, "rupheld", 0.7, 8) then return L.O(RUPTURE, "target", "rupture", 0.86, { target = v }) end
		end
	end

	-- 2. Blood Rite on a hero it will catch
	if Cast.Ready(ctx, RITE) and #foes > 0 and (sit == "fight" or sit == "gank" or sit == "retreat" or sit == "lane") then
		local range = Cast.Range(ctx, RITE)
		for _, v in ipairs(L.Foes(ctx, range + riteR(ctx) * 0.5)) do
			if not L.Immune(v) then
				local spot = H.RiteSpot(ctx, v)
				local want = L.Channeling(v) or (sit ~= "lane") or me.manaPct > L.Est(ctx, "ritelane", 0.6)
				if spot ~= nil and want then return L.O(RITE, "point", "blood rite", 0.8, { loc = spot, clamp = true }) end
			end
		end
	end

	-- 3. Bloodrage: himself before he hits (fight, farm), else a team-mate core who hits
	if Cast.Ready(ctx, RAGE) and not raged(ctx) and L.Knows(ctx, "rage", 0.2) then
		local hitting = (sit == "fight" and F.shouldFight and #L.Foes(ctx, me.range + 300) > 0)
			or ((sit == "farm" or sit == "push") and #foes == 0
				and (L.CountAt(ctx.creeps.enemy, me.loc, 400) + L.CountAt(ctx.creeps.neutral or {}, me.loc, 400)) > 0)
		if hitting then return L.O(RAGE, "self", "bloodrage", 0.5, { instant = true }) end
	end

	-- 4. farm: Blood Rite on a camp he is about to clear
	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, RITE) or ctx.me.manaPct < 0.5 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	local loc, n = Cast.BestAoE(ctx, units, riteR(ctx) - 100, Cast.Range(ctx, RITE))
	if loc ~= nil and n >= 3 and L.Knows(ctx, "ritefarm", 0.4) then return L.O(RITE, "point", "rite farm " .. n, 0.35, { loc = loc }) end
	return nil
end
return H
