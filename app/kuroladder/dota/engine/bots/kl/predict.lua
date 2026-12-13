-- KuroLadder engine: predicting a unit's health over the next couple of seconds from what can be seen: who is
-- swinging at it, when each swing lands (attack point, time between attacks), and attack projectiles in flight.
-- The bot API does not list projectiles aimed at creeps, so launches are noted when an attacker's last attack time
-- changes and flown here.
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
local max, min = math.max, math.min

local Tracks = {}          -- per team: { stamp = {unit->frame}, att = {unit->rec}, shots = { {target, land, dmg, from} } }
local function track()
	local team = GetTeam()
	local T = Tracks[team]
	local t = GameTime()
	if T == nil or t < T.t - 1 then
		T = { t = t, att = setmetatable({}, { __mode = "k" }), shots = {}, cache = setmetatable({}, { __mode = "k" }), cacheAt = -1 }
		Tracks[team] = T
	end
	T.t = t
	return T
end
function M.Reset() Tracks = {} end

local function projSpeed(u)
	local ok, v = pcall(u.GetAttackProjectileSpeed, u)
	if ok and type(v) == "number" and v > 0 and u:GetAttackRange() > 250 then return v end
	return 0
end
M.ProjSpeed = projSpeed

local function physical(target, dmg)
	return target:GetActualIncomingDamage(dmg, DAMAGE_TYPE_PHYSICAL)
end
M.Physical = physical

-- Note one attacker: called for every creep, tower and hero around a bot, at most once per frame per unit.
local function observe(T, a, t)
	local rec = T.att[a]
	if rec == nil then
		rec = { last = a:GetLastAttackTime() or -1, target = nil, since = t, at = -1 }
		T.att[a] = rec
	end
	if rec.at == t then return rec end
	rec.at = t
	local last = a:GetLastAttackTime() or -1
	local target = a:GetAttackTarget()
	if last > rec.last + 0.001 then
		-- an attack went off since the last look: a ranged one is now in the air toward what it was aimed at
		local tgt = rec.target or target
		local speed = projSpeed(a)
		if speed > 0 and tgt ~= nil and U.valid(tgt) then
			local d = max(0, U.dist(a:GetLocation(), tgt:GetLocation()) - U.hull(tgt))
			T.shots[#T.shots + 1] = { target = tgt, land = last + d / speed, dmg = physical(tgt, a:GetAttackDamage()), from = a }
		end
		rec.last = last
	end
	if target ~= rec.target then rec.target, rec.since = target, t end
	return rec
end

-- Look at the fight around a bot. radius: how far (creeps, towers, heroes).
function M.Observe(bot, radius)
	local T = track()
	local t = T.t
	local m = U.mem(bot)
	if m.obsAt == t then return T end
	m.obsAt = t
	local prune = T.pruneAt ~= t
	T.pruneAt = t
	radius = radius or 1200
	for pass = 1, 2 do
		local enemies = pass == 1
		local list = bot:GetNearbyLaneCreeps(radius, enemies)
		for i = 1, #list do if U.valid(list[i]) then observe(T, list[i], t) end end
		list = bot:GetNearbyTowers(min(1600, radius + 400), enemies)
		for i = 1, #list do if U.valid(list[i]) then observe(T, list[i], t) end end
		list = bot:GetNearbyHeroes(min(1600, radius + 400), enemies, BOT_MODE_NONE)
		for i = 1, #list do if U.valid(list[i]) and list[i] ~= bot then observe(T, list[i], t) end end
	end
	if not prune then return T end
	-- shots that have landed: past their time, or (around their time) seen as the drop in the target's health
	local shots, n = T.shots, 0
	for i = 1, #shots do
		local s = shots[i]
		local keep = s.land > t - 0.1 and U.valid(s.target)
		if keep and s.land <= t + 0.08 then
			local hp = s.target:GetHealth()
			if s.hp ~= nil and hp <= s.hp - 0.7 * s.dmg then keep = false end
		end
		if keep then
			s.hp = s.target:GetHealth()
			n = n + 1
			shots[n] = s
		end
	end
	for i = n + 1, #shots do shots[i] = nil end
	return T
end

-- Damage that will land on `target` within `horizon` seconds, in time order: { {t, dmg}, ... } (not counting `except`).
function M.Timeline(bot, target, horizon, except)
	local T = M.Observe(bot)
	local t = T.t
	if T.cacheAt ~= t then T.cache = setmetatable({}, { __mode = "k" }) T.cacheAt = t end
	local key = target
	local have = T.cache[key]
	if have ~= nil and have.h >= horizon and have.ex == except then return have.ev end
	local ev = {}
	local stop = t + horizon
	for i = 1, #T.shots do
		local s = T.shots[i]
		if s.target == target and s.land <= stop and s.from ~= except then ev[#ev + 1] = { s.land, s.dmg } end
	end
	local tl = target:GetLocation()
	for a, rec in pairs(T.att) do
		if rec.at == t and a ~= except and rec.target == target and U.valid(a) then
			local spa = max(0.3, a:GetSecondsPerAttack())
			local ap = a:GetAttackPoint()
			local d = U.dist(a:GetLocation(), tl)
			if d <= U.reach(a, target) + 60 then
				local fire
				if rec.last > 0 and t - rec.last < spa then fire = rec.last + spa      -- its rhythm on this target
				else fire = max(t, rec.since + ap) end                                -- just turned on it: first swing
				local speed = projSpeed(a)
				local fly = speed > 0 and max(0, d - U.hull(target)) / speed or 0
				local dmg = physical(target, a:GetAttackDamage())
				local guard = 0
				while fire + fly <= stop and guard < 12 do
					ev[#ev + 1] = { fire + fly, dmg }
					fire = fire + spa
					guard = guard + 1
				end
			end
		end
	end
	table.sort(ev, function(x, y) return x[1] < y[1] end)
	T.cache[key] = { ev = ev, h = horizon, ex = except }
	return ev
end

-- Health of `target` at GameTime `at` (may be below 0 = dead by then).
function M.HpAt(bot, target, at, except)
	local t = GameTime()
	local ev = M.Timeline(bot, target, max(0.1, at - t) + 0.05, except)
	local hp = target:GetHealth()
	for i = 1, #ev do
		if ev[i][1] <= at then hp = hp - ev[i][2] else break end
	end
	return hp
end

-- Can a hit of `dmg` that lands `delay` seconds from now take this creep, and if not yet, when?
--   go     the hit lands on a creep at or under dmg that is still alive: swing now
--   lost   something else kills it before the hit can land
--   wait   seconds until the swing should start (nil = no window in sight)
--   prime  no window will open by waiting (one hit takes it from above dmg to dead), but a hit now makes one
--   hp     its health when the hit would land, dies = seconds until it dies without the bot (nil = not in sight)
function M.Window(bot, target, dmg, delay, cooldown, horizon)
	local t = GameTime()
	horizon = horizon or 2.5
	local ev = M.Timeline(bot, target, horizon + delay, bot)
	local hp0 = target:GetHealth()
	local land = t + delay
	local hp, i = hp0, 1
	while i <= #ev and ev[i][1] <= land do hp = hp - ev[i][2] i = i + 1 end
	local res = { hp = hp, go = false, lost = false, prime = false }
	if hp <= 0 then
		res.lost = true
		res.dies = 0
		return res
	end
	if hp <= dmg then res.go = true return res end
	-- walk on through the hits to come
	local h = hp
	for j = i, #ev do
		local before = h
		h = h - ev[j][2]
		if h <= 0 then
			res.dies = ev[j][1] - t
			if before > dmg then
				-- no window by waiting. Would a hit now open one for the next swing?
				local second = land + (cooldown or 1.0)
				if second < ev[j][1] then
					local h2 = hp - dmg
					for k = i, #ev do
						if ev[k][1] <= second then h2 = h2 - ev[k][2] end
					end
					if h2 > 0 and h2 <= dmg then res.prime = true end
				end
			else
				res.wait = max(0, ev[j - 1] and (ev[j - 1][1] - land) or 0)
			end
			return res
		end
		if h <= dmg then
			res.wait = max(0, ev[j][1] - land)
			return res
		end
	end
	return res
end

return M
