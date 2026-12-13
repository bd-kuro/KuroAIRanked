-- Puck (heroes_d). Position: 2.
--
-- Illusory Orb (point, 1950 at 750/s, 12-9 s): 70-280 magic to everything it passes; Ethereal Jaunt teleports Puck
--   to it while it flies. Strong use: lane harass through their hero and the wave, the escape (orb toward safety,
--   jaunt once it is far), the chase (orb past the runner, jaunt). Weak use: orb into fog for nothing, orb out and
--   forget to jaunt, jaunt back INTO the enemies.
-- Waning Rift (point, Puck blinks up to 350 in its direction, 400 radius, 15-12 s): 60-240 magic and a 2-3.5 s
--   silence. Strong use: on the clump of casters, on a blinker, as the second half of Coil, to get out of a
--   pinch. Weak use: on creeps, or rifting INTO a team that is not silenced by it.
-- Phase Shift (channel 1-3.25 s, 8-6.5 s): Puck vanishes; every projectile and spell aimed at him misses.
--   Strong use: dodging a stun / nuke in flight, buying the seconds for a TP. Weak use: phasing on cooldown in a
--   fight while nothing is coming, so he cannot phase the real stun.
-- Ethereal Jaunt: the teleport to the orb (only while the orb flies).
-- Dream Coil (point 750, 375 radius, 80-70 s): leashes every enemy hero in the area; leaving the 600 break radius
--   stuns 1.5-2.5 s. Strong use: blink -> Coil on 2+ heroes, Rift after; Coil on a blinker / a hero who must run.
--   Weak use: on one hero in the open far from his team (he just stands), into a BKB.
-- Combos: blink -> Coil -> Rift -> Orb through them; Orb + Jaunt out; Phase on the incoming stun.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_puck"

local ORB, RIFT, PHASE, JAUNT, COIL = "puck_illusory_orb", "puck_waning_rift", "puck_phase_shift", "puck_ethereal_jaunt", "puck_dream_coil"
H.spells = { [ORB] = { manual = true }, [RIFT] = { manual = true }, [PHASE] = { manual = true }, [JAUNT] = { manual = true },
	[COIL] = { manual = true } }
H.items = { blink = { mode = "both" }, bkb = { minHeroes = 2 } }

local ORB_SPEED, ORB_DIST = 750, 1950

-- where our orb is now (it flies from the bot's place at the cast toward the aimed point), or nil
function H.OrbLoc(ctx)
	local hm = L.Mem(ctx)
	local o = hm.orb
	if o == nil then return nil end
	local s = (GameTime() - o.at) * ORB_SPEED
	if s > ORB_DIST or s < 0 then hm.orb = nil return nil end
	return U.toward(o.from, o.to, s), s
end

local function riftR(ctx)
	local r = Cast.Val(ctx, RIFT, "radius")
	return r > 0 and r or 400
end
local function riftReach(ctx)
	local d = Cast.Val(ctx, RIFT, "max_distance")
	return d > 0 and d or 350
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	-- note our orb as it goes out (where it was aimed)
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == ORB and lc.at ~= hm.orbSeen then
		hm.orbSeen = lc.at
		hm.orb = { from = me.loc, to = hm.orbAim or U.toward(me.loc, ctx.safe or me.loc, 1000), at = lc.at + Cast.CastPoint(ctx, ORB) }
	end
	local foes = L.Foes(ctx, 1600)

	-- 1. escape: jaunt to an orb that is far from them; else orb toward safety; else rift away; Phase when hit hard
	if sit == "retreat" and #L.Foes(ctx, 900) > 0 then
		local oloc, s = H.OrbLoc(ctx)
		if oloc ~= nil and Cast.Ready(ctx, JAUNT) and s > 700 and #L.Foes(ctx, 700, oloc) == 0 then
			return L.O(JAUNT, "self", "jaunt out", 0.92, { instant = true })
		end
		if Cast.Ready(ctx, ORB) and oloc == nil then
			local to = U.toward(me.loc, ctx.safe or ctx.base or me.loc, 1500)
			hm.orbAim = to
			return L.O(ORB, "point", "orb out", 0.88, { loc = to, clamp = true })
		end
		local near = L.Foes(ctx, riftR(ctx))
		if Cast.Ready(ctx, RIFT) and #near > 0 then
			return L.O(RIFT, "point", "rift out", 0.85, { loc = U.toward(me.loc, ctx.safe or me.loc, riftReach(ctx)), clamp = true })
		end
		if Cast.Ready(ctx, PHASE) and me.lastHitByHero < 0.6 and me.hpPct < 0.3 then return L.O(PHASE, "self", "phase out", 0.84, { instant = true }) end
		return nil
	end
	if #foes == 0 then
		if sit == "farm" or sit == "push" then return H.Farm(ctx, nil) end
		return nil
	end

	-- 2. a channel / blinker in reach: Rift silences
	if Cast.Ready(ctx, RIFT) then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and not L.Immune(v) and L.Dist(ctx, v) <= riftReach(ctx) + riftR(ctx) - 60 then
				return L.O(RIFT, "point", "rift channel", 0.9, { loc = v.loc, clamp = true })
			end
		end
	end

	-- 3. kill: Orb + Rift damage on a low hero
	for _, v in ipairs(L.Foes(ctx, 900)) do
		if not L.Immune(v) then
			local dmg = L.SpellDmg(ctx, { ORB, RIFT }, v)
			if dmg > 0 and L.Kills(ctx, "puckkill" .. v.pid, dmg, v, 0.8) then
				if Cast.Ready(ctx, RIFT) and L.Dist(ctx, v) <= riftReach(ctx) + riftR(ctx) - 60 then return L.O(RIFT, "point", "rift kill", 0.88, { loc = v.loc, clamp = true }) end
				if Cast.Ready(ctx, ORB) then
					hm.orbAim = v.loc
					return L.O(ORB, "point", "orb kill", 0.86, { loc = v.loc, target = v, aim = "lead" })
				end
			end
		end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		-- 4. Dream Coil on 2+ (blink first when they are out of reach), one only on a runner / a blinker (strong)
		if Cast.Ready(ctx, COIL) then
			local r = Cast.Radius(ctx, COIL)
			if r <= 0 then r = 375 end
			local range = Cast.Range(ctx, COIL)
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 30, range)
			if loc ~= nil and n >= 2 then return L.O(COIL, "point", "coil " .. n, 0.88, { loc = loc }) end
			local bl = L.Blink(ctx)
			if bl ~= nil then
				local bloc, bn = Cast.BestAoE(ctx, L.Foes(ctx, 1150 + r + 300), r - 30, 1150 + range - 200)
				if bloc ~= nil and bn >= 2 and U.dist(me.loc, bloc) > range then
					return L.O(bl, "point", "blink for coil " .. bn, 0.86, { loc = U.toward(me.loc, bloc, math.min(1150, U.dist(me.loc, bloc) - 300)), clamp = true })
				end
			end
			local v = F.target
			if v ~= nil and v.unit ~= nil and L.Dist(ctx, v) <= range + 100 and not L.Immune(v)
				and ((L.HpPct(v) < 0.4 and #L.Allies(ctx, 900) > 0) or L.Sloppy(ctx, "coilone", 0.5, 8)) then
				return L.O(COIL, "point", "coil one", 0.75, { loc = v.loc })
			end
		end
		-- 5. Rift the clump of casters / the focus
		if Cast.Ready(ctx, RIFT) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, riftReach(ctx) + riftR(ctx) + 100), riftR(ctx) - 40, riftReach(ctx))
			if loc ~= nil and n >= 1 and (n >= 2 or F.target ~= nil) then return L.O(RIFT, "point", "rift " .. n, 0.78, { loc = loc, clamp = true }) end
		end
		-- 6. Orb through them (damage), aimed past the focus so a jaunt can follow
		if Cast.Ready(ctx, ORB) and F.target ~= nil and F.target.loc ~= nil then
			local to = U.toward(me.loc, F.target.loc, math.min(ORB_DIST, L.Dist(ctx, F.target) + 300))
			hm.orbAim = to
			return L.O(ORB, "point", "orb fight", 0.65, { loc = to })
		end
		return nil
	end

	-- 7. lane: orb through their hero and the wave when mana allows
	if sit == "lane" and Cast.Ready(ctx, ORB) and me.manaPct > L.Est(ctx, "orbmana", 0.55) and ctx.danger < 0.8 then
		local v = L.Weakest(L.Foes(ctx, 1200))
		if v ~= nil and not L.Immune(v) and L.Knows(ctx, "orbharass", 0.25) then
			local n = L.CountAt(ctx.creeps.enemy, U.toward(me.loc, v.loc, L.Dist(ctx, v) * 0.5), 400)
			hm.orbAim = v.loc
			return L.O(ORB, "point", "orb harass " .. n, 0.55, { loc = v.loc, target = v, aim = "lead", walk = false })
		end
	end
	return nil
end

-- Farm: orb a wave / camp of three in a line when mana is spare
function H.Farm(ctx, group)
	local me = ctx.me
	if not Cast.Ready(ctx, ORB) or me.manaPct < 0.5 or #L.Foes(ctx, 1400) > 0 then return nil end
	local units = (group and group.units) or ctx.creeps.enemy
	local loc, n = Cast.BestLine(ctx, units, 200, 1000)
	if loc ~= nil and n >= 3 then
		L.Mem(ctx).orbAim = loc
		return L.O(ORB, "point", "orb farm " .. n, 0.35, { loc = loc })
	end
	return nil
end

-- Dodge: Phase Shift takes any disable or big nuke in flight
function H.Dodge(ctx, th)
	if th.eta == nil or th.eta < 0.03 or not Cast.Ready(ctx, PHASE) or not L.ThreatBad(th, 250) then return nil end
	if not L.Knows(ctx, "phasedodge", 0.3) then return nil end
	return L.O(PHASE, "self", "phase dodge", 0.96, { instant = true })
end

return H
