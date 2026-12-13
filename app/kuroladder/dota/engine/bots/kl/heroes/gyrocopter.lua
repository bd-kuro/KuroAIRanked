-- Gyrocopter (heroes_c). Position: 1 (also 4).
--
-- Rocket Barrage (no target, 400 around, 5.5-7 s cd): 10 rockets a second for 3 s, each on a random enemy unit in 400.
--   Strong use: when the hero is the only target in 400 (no creeps to soak the rockets: off the wave, in a fight
--   away from creeps), and on camps to farm. Weak use: inside the creep wave on the laning hero (the creeps take most
--   rockets) and on a lone creep.
-- Homing Missile (unit 1050, 2.5 s before it flies, 500/s accelerating; stun 1.3-2.5 s, 3 hero hits kill it):
--   Strong use: on a hero who is running out of a fight or is alone (nobody to shoot it down), cast early enough to
--   fly; weak use: on a hero standing with his team (they kill the missile) or at point blank.
-- Flak Cannon (no target, 12 s): his next 4-7 attacks hit every enemy within 1050. Strong use: fights with two or more
--   heroes in range, big waves and camps; weak use: on one creep.
-- Side Gunner (scepter passive).
-- Call Down (ultimate, point 1000, 2 s delay, 425 radius, 60% slow): Strong use: on a clump, or on a hero who is held
--   or slowed through the delay; weak use: on a single moving hero who walks out of it.
-- Afterburner (innate passive).
-- Combos: Missile on the runner -> Call Down on the stun; Flak -> right-clicks in the fight; Barrage away from creeps.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_gyrocopter"

local BARRAGE, MISSILE, FLAK, GUNNER, CALL = "gyrocopter_rocket_barrage", "gyrocopter_homing_missile", "gyrocopter_flak_cannon",
	"gyrocopter_side_gunner_spawn_ability", "gyrocopter_call_down"
H.spells = { [BARRAGE] = { manual = true }, [MISSILE] = { manual = true }, [FLAK] = { manual = true }, [CALL] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function barrageR(ctx)
	local r = Cast.Val(ctx, BARRAGE, "radius")
	return r > 0 and r or 400
end
-- units (enemy creeps and neutrals) that would soak rockets around the bot
local function soakers(ctx, r)
	return #L.CreepsAt(ctx, ctx.me.loc, r)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- 1. Call Down: a clump, or a hero held / slowed through the delay
	if Cast.Ready(ctx, CALL) and (go or sit == "retreat") and #foes > 0 then
		local r = Cast.Val(ctx, CALL, "radius")
		if r <= 0 then r = 425 end
		local range = Cast.Range(ctx, CALL)
		local cand = L.Foes(ctx, range + r)
		local loc, n = Cast.BestAoE(ctx, cand, r - 60, range)
		if loc ~= nil and n >= 2 then return L.O(CALL, "point", "call down " .. n, 0.85, { loc = loc }) end
		for _, w in ipairs(cand) do
			if (L.Disabled(w) or L.Rooted(w)) and L.Dist(ctx, w) <= range + 100 then
				return L.O(CALL, "point", "call down held", 0.82, { loc = w.loc })
			end
		end
		if v ~= nil and L.Dist(ctx, v) <= range and L.Sloppy(ctx, "calllone", 0.6, 6) then
			return L.O(CALL, "point", "call down lone", 0.6, { loc = v.loc })
		end
	end

	-- 2. Homing Missile: the runner or the lone hero; not into his team
	if Cast.Ready(ctx, MISSILE) and (go or sit == "lane" or sit == "retreat") and #foes > 0 then
		local range = Cast.Range(ctx, MISSILE)
		for _, w in ipairs(L.Foes(ctx, range + 50)) do
			if not L.Immune(w) then
				local friends = #L.Foes(ctx, 700, w.loc) - 1
				local d = L.Dist(ctx, w)
				local ok = friends == 0 or L.Sloppy(ctx, "missileteam", 0.6, 6)
				if sit == "lane" then ok = ok and F.targetWhy == "kill" end
				if sit == "retreat" then ok = d < 700 end                  -- the chaser on him
				if ok and (d > 350 or sit == "retreat") then
					return L.O(MISSILE, "target", "missile", 0.78, { target = w.unit })
				end
			end
		end
	end

	-- 3. Flak Cannon: two heroes in range, a big wave or camp
	if Cast.Ready(ctx, FLAK) then
		local r = Cast.Val(ctx, FLAK, "radius")
		if r <= 0 then r = 1050 end
		local heroes = #L.Foes(ctx, math.min(r, me.range + 450))
		if go and heroes >= 2 then return L.O(FLAK, "self", "flak " .. heroes, 0.72) end
		if (sit == "farm" or sit == "push") and #foes == 0 and soakers(ctx, me.range + 200) >= 4 and me.manaPct > 0.35 then
			return L.O(FLAK, "self", "flak farm", 0.4)
		end
		if sit == "farm" and #foes == 0 and soakers(ctx, me.range + 200) == 1 and L.Sloppy(ctx, "flakone", 0.5, 10) then
			return L.O(FLAK, "self", "flak one", 0.3)
		end
	end

	-- 4. Rocket Barrage: the hero alone in 400 (nothing to soak the rockets), camps
	if Cast.Ready(ctx, BARRAGE) then
		local r = barrageR(ctx)
		local inR = L.Foes(ctx, r - 40)
		if #inR >= 1 and (go or sit == "lane" or sit == "retreat") then
			local soak = soakers(ctx, r + 50)
			if soak <= 1 or (L.Sloppy(ctx, "barragewave", 0.7, 6) and sit == "lane") then
				return L.O(BARRAGE, "self", "barrage " .. #inR .. "/" .. soak, 0.66)
			end
		end
		if (sit == "farm" or sit == "push") and #foes == 0 and soakers(ctx, r - 60) >= 2 and me.manaPct > 0.4 then
			return L.O(BARRAGE, "self", "barrage farm", 0.35)
		end
	end
	return nil
end

function H.Farm(ctx, group)
	if Cast.Ready(ctx, BARRAGE) and ctx.me.manaPct > 0.4 and soakers(ctx, barrageR(ctx) - 60) >= 2 then
		return L.O(BARRAGE, "self", "barrage farm", 0.35)
	end
	return nil
end

-- Lane: a ranged core with Barrage harass off the wave.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
