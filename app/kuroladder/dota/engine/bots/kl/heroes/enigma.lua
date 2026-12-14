-- Enigma (heroes_c). Position: 3 / 4 (also 5).
--
-- Malefice (unit 450-600, 14-20 s cd): three stuns of 0.3-0.9 s over 4 s with 55-100 damage each. Strong use: the
--   channel interrupt, the hero who would walk out of the Black Hole spot, the lane kill with his support; weak use:
--   on a hero whose team is not there to follow up, for harass.
-- Demonic Conversion (point 400 in 7.42, 30-45 s cd): three eidolons for 40 s that split as they hit. Strong use: on
--   cooldown while farming the jungle and pushing (they are his farm), in a fight for the damage; weak use: forgotten.
-- Midnight Pulse (point 700, 600 radius, 25-40 s cd, pierces BKB): % max-hp damage per second for 9-12 s. Strong use:
--   on the Black Hole spot right before (or after) it, on big camps; weak use: on one hero who walks out.
-- Black Hole (ultimate, point 275, 420 radius, 4 s channel, pierces BKB): pulls and disables everyone inside. Strong
--   use: blink onto three (two when that is the fight), with Pulse on the spot and his team ready to follow up; weak
--   use: on one hero, or with nobody of his team near (four seconds of nothing after).
-- Event Horizon (innate passive).
-- The eidolons are summoned units: the engine casts the spell; they follow whatever unit control the game gives them.
-- Combos: blink -> Pulse -> Black Hole; Malefice -> Pulse on a held target.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_enigma"

local MAL, CONV, PULSE, BH = "enigma_malefice", "enigma_demonic_conversion", "enigma_midnight_pulse", "enigma_black_hole"
H.spells = { [MAL] = { manual = true }, [CONV] = { manual = true }, [PULSE] = { manual = true }, [BH] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function bhR(ctx)
	local r = Cast.Val(ctx, BH, "radius")
	return r > 0 and r or 420
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local r = bhR(ctx)

	-- 0. after the blink: Pulse (when ready and known), then the Black Hole on the spot
	if hm.bhLoc ~= nil and t < (hm.bhTill or 0) then
		if Cast.Ready(ctx, PULSE) and not hm.pulsed and L.Knows(ctx, "pulsebh", 0.4) then
			hm.pulsed = true
			return L.O(PULSE, "point", "pulse before hole", 0.95, { loc = hm.bhLoc, instant = true })
		end
		if Cast.Ready(ctx, BH) then
			local loc = hm.bhLoc
			hm.bhLoc = nil
			return L.O(BH, "point", "black hole after blink", 0.96, { loc = loc, instant = true, clamp = true })
		end
	end

	-- 1. Black Hole: onto the most heroes (3 when they are there, 2 for a strong Enigma in a 2v2 fight)
	if Cast.Ready(ctx, BH) and go and #foes >= 1 then
		local range = Cast.Range(ctx, BH)
		local blink = L.Blink(ctx)
		local reach = range + (blink and 1150 or 150)
		local heroes = L.Foes(ctx, reach + r)
		local want = math.min(3, #heroes)
		if want < 2 then want = 2 end
		if not L.Knows(ctx, "bhwait", 0.45) then want = 1 end
		local team = #L.Allies(ctx, 1400)
		local loc, n = Cast.BestAoE(ctx, heroes, r - 60, reach)
		if loc ~= nil and n >= want and (team >= 1 or n >= 3 or not L.Knows(ctx, "bhteam", 0.4)) then
			if U.dist(me.loc, loc) <= range + 30 then
				return L.O(BH, "point", "black hole " .. n, 0.95, { loc = loc, clamp = true })
			elseif blink ~= nil then
				hm.bhLoc, hm.bhTill, hm.pulsed = loc, t + 1.5, false
				return L.O(blink, "point", "blink hole " .. n, 0.95, { loc = U.toward(me.loc, loc, U.dist(me.loc, loc) - 100), clamp = true, instant = true })
			end
		end
	end

	-- 2. Malefice: channels, the hero about to leave, lane kills
	if Cast.Ready(ctx, MAL) and #foes > 0 then
		local range = Cast.Range(ctx, MAL)
		for _, w in ipairs(L.Foes(ctx, range + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(MAL, "target", "malefice channel", 0.92, { target = w.unit }) end
		end
		if (go or (sit == "lane" and F.targetWhy == "kill")) and v ~= nil and not L.Immune(v) and not L.Disabled(v) and L.Dist(ctx, v) <= range + 100 then
			return L.O(MAL, "target", "malefice", 0.75, { target = v.unit })
		end
		if sit == "lane" and v ~= nil and L.Sloppy(ctx, "malharass", 0.5, 10) and L.Dist(ctx, v) <= range then
			return L.O(MAL, "target", "malefice harass", 0.4, { target = v.unit, walk = false })
		end
	end

	-- 3. Midnight Pulse: on a clump / a held hero (not right before an expected Black Hole: that one goes with it), camps
	if Cast.Ready(ctx, PULSE) and go and not Cast.Ready(ctx, BH) then
		local pr = Cast.Radius(ctx, PULSE)
		if pr <= 0 then pr = 600 end
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, PULSE) + pr), pr - 120, Cast.Range(ctx, PULSE))
		local held = v ~= nil and (L.Disabled(v) or L.Rooted(v))
		if loc ~= nil and (n >= 2 or held) then return L.O(PULSE, "point", "pulse " .. n, 0.65, { loc = held and n < 2 and v.loc or loc }) end
	end

	-- 4. Demonic Conversion: farming and pushing on cooldown, the fight
	if Cast.Ready(ctx, CONV) and not L.Sloppy(ctx, "convforget", 0.5, 20) then
		local range = Cast.Range(ctx, CONV)
		if go and #foes > 0 and v ~= nil then
			return L.O(CONV, "point", "eidolons fight", 0.5, { loc = U.toward(me.loc, v.loc, math.min(range, L.Dist(ctx, v))) })
		end
		if (sit == "farm" or sit == "push" or (sit == "lane" and me.level >= 4)) and #L.CreepsAt(ctx, me.loc, 900) >= 2 then
			local c = L.CreepsAt(ctx, me.loc, 900)[1]
			return L.O(CONV, "point", "eidolons " .. sit, 0.4, { loc = U.toward(me.loc, c:GetLocation(), math.min(range, U.dist(me.loc, c:GetLocation()))) })
		end
	end
	return nil
end
return H
