-- Faceless Void (heroes2). Position: 1.
--
-- Time Walk (point, 650-800 at 3000/s, 6-21 s cd): moves him and undoes the damage he took in the last 2 s. Strong use:
--   out of a fight right after a burst (the damage comes back), the gap close onto the target, out of a stun's aftermath;
--   weak use: walked in before the burst lands (nothing to undo), walked into their team.
-- Time Dilation (no target, 700 around, 15-24 s cd): enemies' spells on cooldown freeze for 6-9 s and they are slowed
--   for every frozen spell. Strong use: right after they used their spells (fight start, after a stun on him); weak use:
--   before anybody cast anything.
-- Time Lock (passive bash), Distortion Field (innate).
-- Chronosphere (ultimate, point 500, 500 radius, 3.75-4.75 s): everyone inside but Void is frozen, his team-mates too.
--   Strong use: on two or more of them with few of his own inside (blink -> Chrono), or one key hero it kills with his
--   hits; weak use: on one hero who would have died anyway, on top of his own team.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_faceless_void"

local WALK, DILATION, CHRONO = "faceless_void_time_walk", "faceless_void_time_dilation", "faceless_void_chronosphere"
H.spells = { [WALK] = { manual = true }, [DILATION] = { manual = true }, [CHRONO] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function walkRange(ctx)
	local r = Cast.Val(ctx, WALK, "range")
	return r > 0 and r or 650
end
local function chronoR(ctx)
	local r = Cast.Val(ctx, CHRONO, "radius")
	return r > 0 and r or 500
end

-- the best Chronosphere centre within `reach`: enemies caught, allies caught
function H.ChronoSpot(ctx, reach)
	local r = chronoR(ctx) - 40
	local foes = L.Foes(ctx, reach + r)
	local loc, n = Cast.BestAoE(ctx, foes, r, reach)
	if loc == nil then return nil, 0, 0 end
	local allies = L.CountAt(L.Allies(ctx, reach + r), loc, r + 40)
	return loc, n, allies
end

-- his hits in the frozen seconds on v (every ally inside is frozen too, so only his)
local function chronoKills(ctx, v)
	local dur = Cast.Val(ctx, CHRONO, "duration")
	if dur <= 0 then dur = 3.75 end
	local walkIn = math.max(0, L.Dist(ctx, v) - ctx.me.range) / math.max(200, ctx.me.ms)
	return L.Kills(ctx, "chr" .. v.pid, L.Dps(ctx, v) * math.max(0, dur - walkIn), v, 1)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)

	-- queued: Chronosphere right after the blink
	if hm.chronoAt ~= nil and t < hm.chronoTill and Cast.Ready(ctx, CHRONO) then
		local loc, n = H.ChronoSpot(ctx, Cast.Range(ctx, CHRONO))
		if loc ~= nil and n >= 1 then
			hm.chronoAt = nil
			return L.O(CHRONO, "point", "chrono after blink " .. n, 0.95, { loc = loc, instant = true })
		end
	end
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Time Walk out after a burst (the damage comes back): hit hard in the last 2 s, the fight lost or him low
	if Cast.Ready(ctx, WALK) and (sit == "retreat" or (sit == "fight" and me.hpPct < 0.35)) and me.lastHitByHero < 1.5 and ctx.safe ~= nil then
		return L.O(WALK, "point", "time walk out", 0.9, { loc = U.toward(me.loc, ctx.safe, walkRange(ctx) - 20), walk = false })
	end

	-- 2. Chronosphere: two or more of them and fewer of his own; one he kills inside when nothing else is near
	if Cast.Ready(ctx, CHRONO) and go then
		local range = Cast.Range(ctx, CHRONO)
		local blink = L.Blink(ctx)
		local reach = range + (blink and 1150 or 0)
		local loc, n, allies = H.ChronoSpot(ctx, reach)
		if loc ~= nil then
			local want = 2
			if L.Sloppy(ctx, "chronoone", 0.6, 10) then want = 1 end
			local ok = n >= want and allies <= math.max(0, n - 1)
			if not ok and n == 1 and allies == 0 and F.target ~= nil and F.target.unit ~= nil and #L.Foes(ctx, 1500) == 1 then
				ok = chronoKills(ctx, F.target) and not L.Kills(ctx, "chrfree" .. F.target.pid, L.Dps(ctx, F.target) * 2, F.target, 0.5)
			end
			if L.Sloppy(ctx, "chronoallies", 0.5, 10) and n >= want then ok = true end
			if ok then
				local d = U.dist(me.loc, loc)
				if d <= range + 50 then return L.O(CHRONO, "point", "chrono " .. n, 0.92, { loc = loc }) end
				if blink ~= nil then
					hm.chronoAt, hm.chronoTill = t, t + 1.0
					return L.O(blink, "point", "blink chrono " .. n, 0.9, { loc = U.toward(me.loc, loc, math.min(d - range + 150, 1150)), instant = true, clamp = true })
				end
			end
		end
	end

	-- 3. Time Dilation: after they cast (their spells are on cooldown, seen), in reach
	if Cast.Ready(ctx, DILATION) and go then
		local r = Cast.Radius(ctx, DILATION)
		if r <= 0 then r = 700 end
		local inR, cast = 0, 0
		for _, v in ipairs(L.Foes(ctx, r - 50)) do
			inR = inR + 1
			for _, ready in pairs(v.cds or {}) do if ready > t then cast = cast + 1 break end end
		end
		if inR > 0 and (cast > 0 or not L.Knows(ctx, "dilwait", 0.4) or me.lastHitByHero < 1) then
			return L.O(DILATION, "self", "dilation " .. inR, 0.7)
		end
	end

	-- 4. Time Walk in: the gap close onto the target
	if Cast.Ready(ctx, WALK) and go then
		local v = F.target
		if v ~= nil and v.unit ~= nil then
			local d = L.Dist(ctx, v)
			if d > me.range + 200 and d < walkRange(ctx) + 100 and (#L.Foes(ctx, 700, v.loc) <= 2 or (F.odds or 0.5) > 0.6) then
				return L.O(WALK, "point", "time walk in", 0.75, { loc = U.toward(me.loc, v.loc, math.min(walkRange(ctx) - 10, d - 100)) })
			end
		end
	end
	return nil
end
-- Dodge: Time Walk out of a disable in flight (projectiles miss him while he walks)
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.3 or not Cast.Ready(ctx, WALK) or not L.ThreatBad(th, 300) then return nil end
	if not L.Knows(ctx, "walkdodge", 0.5) then return nil end
	local to = (ctx.sit == "fight" and ctx.fight.target and ctx.fight.target.live and ctx.fight.target.loc) or ctx.safe
	if to == nil then return nil end
	return L.O(WALK, "point", "time walk dodge", 0.95, { loc = U.toward(ctx.me.loc, to, walkRange(ctx) - 20), walk = false })
end

return H
