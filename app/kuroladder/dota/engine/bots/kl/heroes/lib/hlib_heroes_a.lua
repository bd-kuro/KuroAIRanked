-- KuroLadder engine: extra helpers for the heroes_a modules (Disruptor ... Kunkka). Kept apart from heroes/hlib.lua so
-- the four hero branches do not edit the same shared file. Like hlib, nothing here decides for a hero.
-- Per-batch helpers live in heroes/lib/ (this file, hlib_heroes_d.lua); heroes_b and heroes_c keep theirs inside
-- each hero file. Files in lib/ are not hero modules and name no hero.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = {}

-- ------------------------------------------------------------------------------------------- fight flags
-- Is the bot in a fight it means to take (its role and the fight read said so), or going for a kill?
function A.Go(ctx, sit)
	local F = ctx.fight
	return (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
end
-- the fight target as a live record with a handle, or nil (INTERFACES rev 3 point 9: re-checked every frame)
function A.Target(ctx)
	local v = ctx.fight and ctx.fight.target
	if v == nil or not v.live or v.alive == false or v.unit == nil or v.loc == nil or not U.seen(v.unit) then return nil end
	return v
end
-- held: stunned, hexed or rooted (a ground spell with a delay lands on it)
function A.Held(v) return L.Disabled(v) or L.Rooted(v) end

-- ------------------------------------------------------------------------------------------- positions
-- A short history of where each enemy in sight stood (per bot: what this bot saw). Glimpse, and anything that asks
-- "where was it a few seconds ago". Sampled every 0.25 s, kept 6 s.
function A.Track(ctx)
	local m = L.Mem(ctx)
	local t = GameTime()
	if m.trackAt ~= nil and t - m.trackAt < 0.25 then return end
	m.trackAt = t
	m.hist = m.hist or {}
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc ~= nil and v.pid ~= nil then
			local h = m.hist[v.pid]
			if h == nil then h = {} m.hist[v.pid] = h end
			h[#h + 1] = { t = t, loc = v.loc }
			while #h > 0 and t - h[1].t > 6 do table.remove(h, 1) end
		end
	end
end
-- where pid stood `secs` ago as this bot saw it (nil when the bot did not see it then), and how old the sample is
function A.PosAgo(ctx, pid, secs)
	local m = L.Mem(ctx)
	local h = m.hist and m.hist[pid]
	if h == nil or #h == 0 then return nil end
	local want = GameTime() - secs
	local best, bd
	for i = 1, #h do
		local d = math.abs(h[i].t - want)
		if bd == nil or d < bd then best, bd = h[i], d end
	end
	if bd > 1.0 then return nil end
	return best.loc, bd
end

-- ------------------------------------------------------------------------------------------- areas
-- live enemy heroes that a spell can hit (not immune unless it pierces)
function A.Hittable(ctx, r, from, pierce)
	local out = {}
	for _, v in ipairs(L.Foes(ctx, r, from)) do
		if pierce or not L.Immune(v) then out[#out + 1] = v end
	end
	return out
end
-- best circle of `radius` over enemy heroes within `range` (+radius) of the bot: loc, count, list in it
function A.Clump(ctx, radius, range, pierce)
	local list = A.Hittable(ctx, range + radius, nil, pierce)
	if #list == 0 then return nil, 0, list end
	local loc, n = Cast.BestAoE(ctx, list, radius, range)
	return loc, n, list
end
-- heroes and creeps a circle at loc would hit
function A.Count(ctx, loc, r)
	return L.CountAt(A.Hittable(ctx, 2500), loc, r), L.CountAt(ctx.creeps.enemy, loc, r) + L.CountAt(ctx.creeps.neutral or {}, loc, r)
end

-- ------------------------------------------------------------------------------------------- movement reads
-- Is v walking away from `from` (a runner)? Velocity when the record has it, else its facing.
function A.Fleeing(v, from)
	if v == nil or v.loc == nil or from == nil then return false end
	local u = v.unit
	local vx, vy
	if u ~= nil and U.seen(u) then
		local ok, vel = pcall(u.GetVelocity, u)
		if ok and vel ~= nil and (vel.x ~= 0 or vel.y ~= 0) then vx, vy = vel.x, vel.y end
	end
	if vx == nil and v.vel ~= nil then vx, vy = v.vel.x, v.vel.y end
	if vx == nil then return false end
	local dx, dy = v.loc.x - from.x, v.loc.y - from.y
	return vx * dx + vy * dy > 0
end
-- Does unit face loc within `deg`? (a player reads this off the model)
function A.Faces(u, loc, deg)
	if u == nil or loc == nil or not U.seen(u) then return false end
	local ok, a = pcall(U.angleTo, u, loc)
	return ok and type(a) == "number" and a <= (deg or 90)
end
-- night (Night Stalker): the game's time of day runs 0..1, day from 0.25 to 0.75
function A.Night()
	local ok, tod = pcall(GetTimeOfDay)
	if not ok or type(tod) ~= "number" then return false end
	return tod < 0.25 or tod >= 0.75
end
-- does a unit in sight carry a modifier (false for anything not U.seen: rev 4, nothing is asked of a stale handle)
function A.Modifier(u, name)
	if u == nil or not U.seen(u) then return false end
	local ok, v = pcall(u.HasModifier, u, name)
	return ok and v == true
end
-- the nearest live enemy hero (record) and its distance
function A.Nearest(ctx, r)
	local f = L.Foes(ctx, r or 1600)[1]
	if f == nil then return nil, 1e9 end
	return f, L.Dist(ctx, f)
end
-- the bot's own allies who are being hit right now (seconds since hero damage < `ago`), lowest hp first
function A.HurtAllies(ctx, r, ago)
	local out = {}
	for _, a in ipairs(L.Allies(ctx, r)) do
		local ok, s = false, nil
		if U.seen(a.unit) then ok, s = pcall(a.unit.TimeSinceDamagedByAnyHero, a.unit) end
		if ok and type(s) == "number" and s < (ago or 1.5) then out[#out + 1] = a end
	end
	table.sort(out, function(x, y) return (x.hpPct or 1) < (y.hpPct or 1) end)
	return out
end
return A
