-- Luna (heroes2). Position: 1.
--
-- Lucent Beam (unit 800, 6-9 s cd): 75-300 magic damage and a 0.6 s ministun. Strong use: lane harass and kills (her
--   lane strength), the channel interrupt, the finish; in fights on the focus between hits. Weak use: beams spent on
--   creeps or with no mana left for the kill.
-- Lunar Orbit (no target, 25-40 s cd; 7.42 rework, values read from the files, GUESS on details): glaives circle her
--   for 5-8 s, hitting units they touch (28-40 each) and reducing damage she takes. Strong use: in melee range of a
--   fight or on a camp / wave she is clearing; weak use: with nothing around.
-- Moon Glaives (passive bounces): her farm. Lunar Blessing (innate aura).
-- Lunar Grace (no target, 7.42, GUESS): +30-75 attack speed for 5 s (doubled at night) - pressed as she hits a hero.
-- Eclipse (ultimate, no target, 675 around her): 6-12 beams on random enemy heroes in range, at most 5 on one. Strong
--   use: when the beams have few heroes to spread over and the hits kill (one held hero takes five), or on three
--   heroes in a clump fight; weak use: with nobody in range when the beams fall (she walked off), or on one full-hp
--   hero who runs.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_luna"

local BEAM, ORBIT, ECLIPSE, GRACE = "luna_lucent_beam", "luna_lunar_orbit", "luna_eclipse", "luna_lunar_grace"
H.spells = { [BEAM] = { manual = true }, [ORBIT] = { manual = true }, [ECLIPSE] = { manual = true }, [GRACE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

local function beamDmg(ctx, v)
	local raw = Cast.Val(ctx, BEAM, "beam_damage")
	return Cast.Resist(v, raw, "magical")
end
H.BeamDmg = beamDmg

-- what Eclipse lands on v: beams spread over the heroes in range, at most hit_count on one
function H.EclipseOn(ctx, v)
	local radius = Cast.Val(ctx, ECLIPSE, "radius")
	if radius <= 0 then radius = 675 end
	local n = math.max(1, #L.Foes(ctx, radius - 50))
	local beams = Cast.Val(ctx, ECLIPSE, "beams")
	local cap = Cast.Val(ctx, ECLIPSE, "hit_count")
	if cap <= 0 then cap = 5 end
	local on = math.min(cap, beams / n)
	-- a runner is out of range for part of it (beams 0.6 s apart)
	if not L.Disabled(v) and not L.Rooted(v) and L.Dist(ctx, v) > radius * 0.6 then on = on * 0.5 end
	return beamDmg(ctx, v) * on, n
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Lucent Beam: channel, finish, chaser
	if Cast.Ready(ctx, BEAM) and #foes > 0 then
		local range = Cast.Range(ctx, BEAM)
		for _, v in ipairs(L.Foes(ctx, range + 100)) do
			if not L.Immune(v) then
				if L.Channeling(v) then return L.O(BEAM, "target", "beam channel", 0.92, { target = v.unit }) end
				if L.Kills(ctx, "beam" .. v.pid, beamDmg(ctx, v), v, 0.3) then return L.O(BEAM, "target", "beam kill", 0.88, { target = v.unit }) end
			end
		end
		if sit == "retreat" and L.Dist(ctx, foes[1]) < range and not L.Immune(foes[1]) then
			return L.O(BEAM, "target", "beam chaser", 0.75, { target = foes[1].unit, walk = false })
		end
	end

	-- 2. Eclipse: the beams kill (few heroes to spread over), or three in range in a fight she takes
	if Cast.Ready(ctx, ECLIPSE) and go then
		local radius = Cast.Val(ctx, ECLIPSE, "radius")
		if radius <= 0 then radius = 675 end
		local inR = L.Foes(ctx, radius - 50)
		local kill = false
		for _, v in ipairs(inR) do
			if not L.Immune(v) and L.Kills(ctx, "ecl" .. v.pid, H.EclipseOn(ctx, v) + L.Dps(ctx, v) * 2, v, 2) then kill = true end
		end
		if kill or #inR >= 3 or (#inR >= 1 and L.Sloppy(ctx, "eclany", 0.6, 8)) then
			return L.O(ECLIPSE, "self", "eclipse " .. #inR, 0.85)
		end
	end

	-- 3. Lunar Orbit / Lunar Grace as she fights in melee range, Orbit on a camp
	if go and F.target ~= nil and F.target.unit ~= nil and L.Dist(ctx, F.target) <= me.range + 120 then
		if Cast.Ready(ctx, GRACE) then return L.O(GRACE, "self", "lunar grace", 0.6, { instant = true }) end
		if Cast.Ready(ctx, ORBIT) and #L.Foes(ctx, 300) > 0 then return L.O(ORBIT, "self", "orbit fight", 0.6, { instant = true }) end
	end

	-- 4. Beam on the focus in a fight, lane harass with mana for the kill kept
	if Cast.Ready(ctx, BEAM) and #foes > 0 then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, BEAM) + 100 then
			if go then return L.O(BEAM, "target", "beam", 0.65, { target = v.unit }) end
			if sit == "lane" and (me.manaPct > L.Est(ctx, "beammana", 0.6) or L.Sloppy(ctx, "beamspam", 0.4, 6)) and ctx.danger < 0.85 then
				return L.O(BEAM, "target", "beam harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end

	-- 5. farm: Orbit on a big camp / wave
	if (sit == "farm" or sit == "push") and Cast.Ready(ctx, ORBIT) and #foes == 0 and me.manaPct > 0.5 then
		local n = L.CountAt(ctx.creeps.neutral or {}, me.loc, 300) + L.CountAt(ctx.creeps.enemy, me.loc, 300)
		if n >= 3 and L.Knows(ctx, "orbitfarm", 0.3) then return L.O(ORBIT, "self", "orbit farm", 0.35) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, ORBIT) or ctx.me.manaPct < 0.5 or #L.Foes(ctx, 1300) > 0 then return nil end
	if L.CountAt(group and group.units or {}, ctx.me.loc, 300) >= 3 then return L.O(ORBIT, "self", "orbit farm", 0.35) end
	return nil
end

-- the lane's Beam kill threat with right-clicks: a ranged carry who trades
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
