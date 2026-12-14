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
		T = { t = t, att = setmetatable({}, { __mode = "k" }), shots = {}, cache = setmetatable({}, { __mode = "k" }), cacheAt = -1,
			probe = { looks = 0, target = 0, lastMoved = 0, anim = 0, cycMax = 0, otherAct = 0 } }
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
	-- what the API actually gives for lane creeps, counted for the KLA trace line (M.Probe)
	if a:IsCreep() then
		local pr = T.probe
		pr.looks = pr.looks + 1
		if target ~= nil then pr.target = pr.target + 1 end
		if last > rec.last + 0.001 then pr.lastMoved = pr.lastMoved + 1 end
	end
	if last > rec.last + 0.001 then
		-- an attack went off since the last look: a ranged one is now in the air toward what it was aimed at
		local tgt = rec.target or target
		local speed = projSpeed(a)
		if speed > 0 and tgt ~= nil and U.seen(tgt) then
			local d = max(0, U.dist(a:GetLocation(), tgt:GetLocation()) - U.hull(tgt))
			T.noted = (T.noted or 0) + 1
			T.shots[#T.shots + 1] = { target = tgt, land = last + d / speed, dmg = physical(tgt, a:GetAttackDamage()), from = a }
		end
		rec.last = last
	end
	if target ~= rec.target then rec.target, rec.since = target, t end
	-- where a creep is in its swing, from its animation (what the old base's own last-hit code reads: activity 1503
	-- = attacking, the cycle runs 0..1 over one attack, the hit goes out at the attack point)
	rec.cyc = nil
	if U.knob("kl_anim", 1) == 1 and a:IsCreep() then
		local okA, act = pcall(a.GetAnimActivity, a)
		local okC, cyc = pcall(a.GetAnimCycle, a)
		if okA and okC and (act == 1503 or act == 1504) and type(cyc) == "number" and cyc >= 0 and cyc <= 1 then rec.cyc = cyc end
		local pr = T.probe
		if okA and (act == 1503 or act == 1504) then pr.anim = pr.anim + 1 end
		if okA and type(act) == "number" and target ~= nil and act ~= 1503 and act ~= 1504 then pr.otherAct = act end
		if okC and type(cyc) == "number" and cyc > pr.cycMax then pr.cycMax = cyc end
	end
	return rec
end

-- Attack projectiles in the air toward `target`, from the game when it lists them: { {land, dmg, from}, ... } or nil
-- when the API gives nothing usable (then the launches noted in observe() are flown instead).
local function apiShots(target, t)
	if U.knob("kl_shots_api", 1) ~= 1 then return nil end
	local ok, list = pcall(target.GetIncomingTrackingProjectiles, target)
	if not ok or type(list) ~= "table" then return nil end
	local out = {}
	local tl = target:GetLocation()
	for _, p in pairs(list) do
		if p.is_attack and p.caster ~= nil and p.location ~= nil then
			local c = p.caster
			local okS, speed = pcall(c.GetAttackProjectileSpeed, c)
			local okD, dmg = pcall(c.GetAttackDamage, c)
			if okS and okD and type(speed) == "number" and speed > 0 and type(dmg) == "number" then
				local d = max(0, U.dist(p.location, tl) - U.hull(target))
				local launch = nil
				if c:IsTower() then
					local okL, cl = pcall(c.GetLocation, c)
					if okL and cl ~= nil then launch = t - U.dist(cl, p.location) / speed end
				end
				out[#out + 1] = { land = t + d / speed, dmg = physical(target, dmg), from = c, launch = launch }
			end
		end
	end
	return out
end
M.ApiShots = apiShots

-- "KLA looks=<creep looks> tgt=<with an attack target> last=<last-attack-time changes> anim=<in attack animation>
--  cyc=<largest cycle seen x100> act=<another activity seen on an attacking creep> shots=<attack projectiles listed>
--  noted=<launches noted>": which of the signals the prediction rests on exist in the real game.
function M.Probe()
	local T = track()
	local p = T.probe
	return string.format("KLA looks=%d tgt=%d last=%d anim=%d cyc=%d act=%d shots=%d noted=%d", p.looks, p.target, p.lastMoved, p.anim,
		math.floor(p.cycMax * 100), p.otherAct or 0, T.apiSeen or 0, T.noted or 0)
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
		local keep = s.land > t - 0.1 and U.seen(s.target)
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
	if have ~= nil and have.h >= horizon and have.ex == except and have.inner == (T.inNext or false) then return have.ev end
	local ev = {}
	local stop = t + horizon
	local api = apiShots(target, t)
	-- the game's list is used once it has ever shown an attack projectile; until then the noted launches are flown
	if api ~= nil and (#api > 0 or (T.apiSeen or 0) > 0) then
		T.apiSeen = (T.apiSeen or 0) + #api
		for i = 1, #api do
			local s = api[i]
			if s.land <= stop and s.from ~= except then ev[#ev + 1] = { s.land, s.dmg } end
			-- A tower's rhythm from its own projectile (review 14: in the T19 replay a tower's last-attack time is
			-- not its launch moment, so "last + seconds per attack" put its next shot in the wrong place). The shot
			-- in the air says when it left: now minus the way it has come over its speed.
			if s.launch ~= nil and U.knob("kl_tower_phase", 1) == 1 then
				local rec = T.att[s.from]
				if rec ~= nil and (rec.launch == nil or s.launch > rec.launch + 0.3) then rec.launch = s.launch end
			end
		end
	else
		for i = 1, #T.shots do
			local s = T.shots[i]
			if s.target == target and s.land <= stop and s.from ~= except then ev[#ev + 1] = { s.land, s.dmg } end
		end
	end
	local tl = target:GetLocation()
	for a, rec in pairs(T.att) do
		if rec.at == t and a ~= except and rec.target == target and U.valid(a) then
			local spa = max(0.3, a:GetSecondsPerAttack())
			local ap = a:GetAttackPoint()
			local d = U.dist(a:GetLocation(), tl)
			if d <= U.reach(a, target) + 60 then
				local fire
				local unsureNow = false
				if rec.cyc ~= nil then
					-- from its animation: before the attack point the hit is (ap - cycle) of an attack away, after it
					-- the next one is the rest of this cycle plus the wind-up
					-- (a swing seen exactly at its attack point has already dealt its damage this frame: counting
					-- it again as "lands now" made the bot hit creeps that had 18 to 54 more health than it thought)
					-- it again as "lands now" made the bot hit creeps that had 18 to 54 more health than it thought;
					-- not counting it at all made it wait for hits that were still to come.) Such a hit is marked
					-- unsure: Window does not lean on it for a "go" but counts it against the creep's life.
					if rec.cyc < ap and (ap - rec.cyc) * spa > U.knob("kl_pred_now", 0.02) then fire = t + (ap - rec.cyc) * spa
					elseif rec.cyc < ap then fire = t unsureNow = true
					else fire = t + (1 - rec.cyc + ap) * spa end
				elseif rec.launch ~= nil and a:IsTower() and t - rec.launch < spa * 2.5 then
					-- a tower: from the launches its projectiles showed (not its reported last-attack time); on a
					-- target it has just turned to, its swing begins then and the shot leaves one attack point later
					fire = max(rec.launch + spa, rec.since + ap)
					while fire < t - 0.02 do fire = fire + spa end
				elseif rec.last > 0 and t - rec.last < spa then fire = rec.last + spa      -- its rhythm on this target
				else fire = max(t, rec.since + ap) end                                -- just turned on it: first swing
				local speed = projSpeed(a)
				local fly = speed > 0 and max(0, d - U.hull(target)) / speed or 0
				local dmg = physical(target, a:GetAttackDamage())
				-- a creep or a tower keeps swinging at its target; a hero is counted for the one swing it is in
				-- (heroes pick their hits: assuming a second one made the bot swing early when it never came)
				-- (L4: counting only one made a mid late against an opponent who really was hitting the same creep
				-- again and again: a hero already in a rhythm on this target is counted for its next swing too)
				local repeats = 12
				if a:IsHero() then repeats = (rec.last > 0 and t - rec.last < spa and t - rec.since > spa * 0.9) and 2 or 1 end
				local guard = 0
				while fire + fly <= stop and guard < repeats do
					ev[#ev + 1] = { fire + fly, dmg, (unsureNow and guard == 0 and fly == 0) or nil }
					fire = fire + spa
					guard = guard + 1
				end
			end
		end
	end
	-- A tower's NEXT target (review 13: priming fired only once the tower was already on the creep; review 14: in 18
	-- of 24 real tower kills that needed a prime the core never hit that creep). A tower in range that is shooting
	-- another unit of this creep's side turns, when that one dies, to the next by the game's order: a unit attacking
	-- the tower, then one attacking an ally of the tower, then the nearest (T19: 90% of switches went to the nearest
	-- enemy creep, every switch came after the old target died). If that is this creep, the tower's shots are counted
	-- from the moment its present target dies by its own timeline (all the damage on it, not the tower's alone).
	if U.knob("kl_tower_next", 1) == 1 and not T.inNext then
		for a, rec in pairs(T.att) do
			if rec.at == t and U.valid(a) and a:IsTower() and rec.target ~= nil and rec.target ~= target and U.valid(rec.target)
				and rec.target:GetTeam() == target:GetTeam() and a:GetTeam() ~= target:GetTeam() then
				local al = a:GetLocation()
				local reachOf = function(u) return a:GetAttackRange() + U.hull(a) + U.hull(u) end
				local dT = U.dist(al, tl)
				if dT <= reachOf(target) then
					local function class(u)
						local okT, tg = pcall(u.GetAttackTarget, u)
						if not okT or tg == nil then return 3 end
						if tg == a then return 1 end
						if tg:GetTeam() == a:GetTeam() then return 2 end
						return 3
					end
					local myC = class(target)
					local nearest = true
					local enemies = target:GetTeam() ~= bot:GetTeam()
					local okN, list = pcall(bot.GetNearbyLaneCreeps, bot, 1600, enemies)
					if okN and type(list) == "table" then
						for _, c in ipairs(list) do
							if c ~= target and c ~= rec.target and U.valid(c) and U.dist(c:GetLocation(), al) <= reachOf(c) then
								local cc = class(c)
								if cc < myC or (cc == myC and U.dist(c:GetLocation(), al) < dT - 10) then nearest = false break end
							end
						end
					end
					if nearest then
						local spa = max(0.3, a:GetSecondsPerAttack())
						local ap = a:GetAttackPoint()
						-- when does the present target die? its own timeline (one level deep)
						T.inNext = true
						local okE, evX = pcall(M.Timeline, bot, rec.target, horizon, nil)
						T.inNext = false
						local dieAt = nil
						if okE and type(evX) == "table" then
							local h = rec.target:GetHealth()
							for k = 1, #evX do
								h = h - evX[k][2]
								if h <= 0 then dieAt = evX[k][1] break end
							end
						end
						if dieAt ~= nil then
							local launch = rec.launch or ((rec.last > 0) and rec.last) or (t - spa)
							local fire = max(dieAt + ap, launch + spa)
							while fire < dieAt + ap - 1e-6 do fire = fire + spa end
							local speed = projSpeed(a)
							local fly = speed > 0 and max(0, dT - U.hull(target)) / speed or 0
							local dmg = physical(target, a:GetAttackDamage())
							local guard = 0
							while fire + fly <= stop and guard < 8 do
								ev[#ev + 1] = { fire + fly, dmg }
								fire = fire + spa
								guard = guard + 1
							end
						end
					end
				end
			end
		end
	end
	table.sort(ev, function(x, y) return x[1] < y[1] end)
	T.cache[key] = { ev = ev, h = horizon, ex = except, inner = T.inNext or false }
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
-- `margin` (seconds): a hit counts as landed before the bot's own only if it lands at least that much earlier.
-- (L13, perfect hands in the 2v2 arena: cores landed 63 to 73% of their tries. The plan was to land two hundredths
-- after the creeps' volley; hits that land in the same frame as the bot's are resolved in an order it does not
-- control, so the volley took the creep ("late") or the bot's hit came first and left it alive ("early").)
function M.Window(bot, target, dmg, delay, cooldown, horizon, margin)
	local t = GameTime()
	horizon = horizon or 2.5
	margin = margin or 0
	local ev = M.Timeline(bot, target, horizon + delay, bot)
	local hp0 = target:GetHealth()
	local land = t + delay
	local hp, i = hp0, 1
	local unsure = 0
	while i <= #ev and ev[i][1] <= land - margin do
		if ev[i][3] then unsure = unsure + ev[i][2] else hp = hp - ev[i][2] end
		i = i + 1
	end
	local res = { hp = hp, go = false, lost = false, prime = false }
	-- (a hit that may or may not be in the health already: if it decides the matter, look again next frame)
	if unsure > 0 and hp > 0 and (hp - unsure <= 0 or (hp > dmg and hp - unsure <= dmg)) then
		res.wait = 0
		res.near = true
		return res
	end
	if hp <= 0 then
		res.lost = true
		res.dies = 0
		return res
	end
	if hp <= dmg then
		-- in hand already. If other hits land within `margin` of the bot's own and will not kill it, a frame or two
		-- of waiting lets them land first and the hit is then sure; if they would kill it, it is a race: go.
		if margin > 0 then
			local hl, k, close = hp, i, false
			while k <= #ev and ev[k][1] <= land + margin do hl = hl - ev[k][2] k = k + 1 close = true end
			if close and hl > 0 then
				res.wait = max(0, ev[k - 1][1] + margin - land)
				res.near = true
				return res
			end
		end
		res.go = true
		return res
	end
	if margin > 0 then
		-- hits too close to the bot's own to call: if they take it from above `dmg` to dead, there is no window
		local hl, k = hp, i
		while k <= #ev and ev[k][1] <= land do hl = hl - ev[k][2] k = k + 1 end
		if hl <= 0 then
			res.lost = true
			res.dies = 0
			-- (a hit now may still open one for the next swing: left to the prime rule below on a later frame)
			return res
		end
	end
	-- walk on through the hits to come
	local h = hp
	for j = i, #ev do
		local before = h
		h = h - ev[j][2]
		if h <= 0 then
			res.dies = ev[j][1] - t
			if before > dmg then
				-- No window by waiting: the known hits (a tower's shots, the creeps' swings) take it from above
				-- `dmg` to dead. Would a hit now make one? (Root-cause review: 17% of lane creeps died to towers.
				-- The setup every laner knows: hit it once so the next shot leaves it in last-hit range.) Play
				-- the timeline on from the bot's hit: the first moment its next swing can land (land + cooldown)
				-- or any later one before the creep dies, with the creep at or under `dmg` = a window.
				local ready = land + (cooldown or 1.0)
				local h2 = hp - dmg
				if h2 > 0 then
					for k = i, #ev do
						-- before this hit lands: could the bot's second hit get in first?
						if ev[k][1] >= ready + margin and h2 <= dmg then res.prime = true break end
						h2 = h2 - ev[k][2]
						if h2 <= 0 then break end
					end
					if not res.prime and h2 > 0 and h2 <= dmg then res.prime = true end
				end
			else
				res.wait = max(0, ev[j - 1] and (ev[j - 1][1] + margin - land) or 0)
			end
			return res
		end
		if h <= dmg then
			res.wait = max(0, ev[j][1] + margin - land)
			return res
		end
	end
	return res
end

return M
