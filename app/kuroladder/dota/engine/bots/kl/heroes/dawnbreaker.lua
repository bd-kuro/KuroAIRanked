-- Dawnbreaker (heroes_a). Positions: 3, 4, 5.
--
-- Starbreaker (point, ~1.1 s: three swipes then a smash 120 in front: 300 radius, stun 0.6-1.2 s; she moves slowly
--   while it runs): her melee damage and stun. Strong use: on the hero in melee range who cannot walk out (held,
--   slowed by the hammer); weak use: from too far (the swipes hit air) or on one creep.
-- Celestial Hammer (point 700-1300: flies out, waits 2 s, flies back; burns a trail, slows; Converge pulls her to it):
--   the poke, the slow, the gap-close (hammer past the target, then Converge) and the escape (hammer toward safety,
--   then Converge). Weak use: hammer then no Converge when it was the way out.
-- Luminosity (passive): every third hit crits and heals her and allies near.
-- Solar Guardian (ult, channel 1.7 s, any ally hero's spot on the map: pulses heal allies / hurt enemies in 500, lands
--   with a stun): the global save and the join. Strong use: onto the ally being killed with enemies on him, onto a
--   fight her team can win with her; weak use: onto an ally already dead, or into five with nobody to save.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_dawnbreaker"

local WREATH, HAMMER, CONVERGE, GUARDIAN, LAND = "dawnbreaker_fire_wreath", "dawnbreaker_celestial_hammer", "dawnbreaker_converge",
	"dawnbreaker_solar_guardian", "dawnbreaker_land"
H.spells = { [WREATH] = { manual = true }, [HAMMER] = { manual = true }, [CONVERGE] = { manual = true }, [GUARDIAN] = { manual = true },
	[LAND] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function hammerRange(ctx) local r = Cast.Val(ctx, HAMMER, "range") return r > 0 and r or 700 end

-- the ally to land on: the one being killed (in sight, or across the map on the team's board), with enemies on him
function H.GuardianTarget(ctx)
	local save = Fight.Save(ctx)
	if save ~= nil and save.loc ~= nil and #A.Hittable(ctx, 600, save.loc) > 0 then return save, "solar save" end
	if ctx.W.allies ~= nil then
		for _, a in pairs(ctx.W.allies) do
			if a.alive and a.needHelp and a.loc ~= nil and a.pid ~= ctx.pid and U.dist(ctx.me.loc, a.loc) > 2500 and (a.hpPct or 1) > 0.15 then
				return a, "solar join"
			end
		end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local m = L.Mem(ctx)
	local t = GameTime()

	-- 0. Converge after a hammer thrown as an escape / gap-close
	if Cast.Ready(ctx, CONVERGE) and m.converge ~= nil and t >= m.converge.at and t < m.converge.till then
		m.converge = nil
		return L.O(CONVERGE, "self", "converge", 0.9, { instant = true })
	end
	-- 1. Solar Guardian: a save / a join (not while she is in her own fight)
	if Cast.Ready(ctx, GUARDIAN) and sit ~= "lane" and #L.Foes(ctx, 700) == 0 then
		local a, why = H.GuardianTarget(ctx)
		if a ~= nil and L.Knows(ctx, "solarglobal", why == "solar join" and 0.35 or 0.15) then
			return L.O(GUARDIAN, "point", why, 0.88, { loc = a.loc })
		end
	end
	-- 2. the escape: hammer toward safety, then Converge
	if sit == "retreat" and Cast.Ready(ctx, HAMMER) and ctx.safe ~= nil and #L.Foes(ctx, 900) > 0 then
		if L.Knows(ctx, "hammerout", 0.3) then m.converge = { at = t + 0.5, till = t + 3 } end
		return L.O(HAMMER, "point", "hammer out", 0.86, { loc = U.toward(me.loc, ctx.safe, hammerRange(ctx)), clamp = true })
	end
	if #foes == 0 then return nil end
	if v == nil or L.Immune(v) then return nil end
	local d = L.Dist(ctx, v)

	-- 3. Starbreaker on the target in melee range (held or slowed, or two in the smash)
	if Cast.Ready(ctx, WREATH) and (go or (sit == "lane" and (F.killChance or 0) > 0.4)) then
		local reach = 300
		if L.Sloppy(ctx, "wreathfar", 0.6, 5) then reach = 700 end
		if d < reach then return L.O(WREATH, "point", "starbreaker", 0.75, { loc = v.loc }) end
	end
	-- 4. Hammer: the gap-close (past the target, then Converge), the slow, the poke
	if Cast.Ready(ctx, HAMMER) then
		local hr = hammerRange(ctx)
		if go and d > me.range + 250 and d < hr then
			local past = U.toward(me.loc, v.loc, math.min(hr, d + 200))
			if #L.Foes(ctx, 700, v.loc) <= 2 or #L.Allies(ctx, 1000, v.loc) > 0 then
				if L.Knows(ctx, "hammerin", 0.3) then m.converge = { at = t + 0.6, till = t + 3 } end
				return L.O(HAMMER, "point", "hammer in", 0.78, { loc = past })
			end
		end
		if go and d <= me.range + 250 then return L.O(HAMMER, "point", "hammer slow", 0.62, { loc = v.loc }) end
		if sit == "lane" and d < hr and me.manaPct > L.Est(ctx, "hammermana", 0.6) and ctx.danger < 0.8 then
			return L.O(HAMMER, "point", "hammer poke", 0.5, { target = v, aim = "lead", walk = false })
		end
	end
	return nil
end

-- camps: Starbreaker on three in front
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, WREATH) or ctx.me.manaPct < 0.5 then return nil end
	local units = group.units or {}
	if L.CountAt(units, ctx.me.loc, 320) >= 3 and L.Knows(ctx, "wreathfarm", 0.3) then
		return L.O(WREATH, "point", "starbreaker farm", 0.35, { loc = group.loc or ctx.me.loc })
	end
	return nil
end
return H
