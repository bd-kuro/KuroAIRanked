-- KuroLadder farming routine. What a good core does after the lanes break up: take the creep wave that is near,
-- and between waves clear the nearest jungle camp on its own side, without stopping to think in between.
-- Open Hyper AI's own farm mode keeps running for everything else; this only takes over while it applies
-- (see the addition at the end of mode_farm_generic.lua). Off unless the lineup's knobs turn it on for a skill.
local F = {}
local okS, S = pcall(require, GetScriptDirectory() .. '/kuro/skill')
local okZ, Zn = pcall(require, GetScriptDirectory() .. '/kuro/positions')
if not okZ or type(Zn) ~= "table" then Zn = nil end
-- How much of a smurf this bot is (kuro/skill.lua M.Smurf): 0 = none.
local function smurf(bot)
	if not (okS and S and S.Smurf) then return 0 end
	local ok, f = pcall(S.Smurf, bot)
	if ok and type(f) == "number" then return f end
	return 0
end
-- a place in the zone this bot means to be in (kuro/positions.lua, real players' positions) counts as nearer
local function pull(bot, loc)
	local m = 1
	if Zn ~= nil then
		local ok, v = pcall(Zn.Pull, bot, loc)
		if ok and type(v) == "number" then m = v end
	end
	-- and a place near the team's objective counts as nearer still, the more for a bot that weighs it
	if okS and S and S.Objective and loc ~= nil then
		local okO, o = pcall(S.Objective, bot)
		if okO and o ~= nil and o.loc ~= nil and GetUnitToLocationDistance(bot, o.loc) >= 0 then
			local dx, dy = loc.x - o.loc.x, loc.y - o.loc.y
			if math.sqrt(dx * dx + dy * dy) < S.Knob("obj_farm_near", 4000) then
				local okF, f = pcall(S.ObjFocus, bot)
				if okF and type(f) == "number" then m = m * (1 - S.Knob("obj_farm_pull", 0.6) * f * (1 - smurf(bot))) end
			end
		end
	end
	return m
end
local cleared = {}          -- camp index -> the game minute it was found empty (camps come back on the minute)
local camps = nil

local function knob(name, default)
	if okS and S and S.Knob then return S.Knob(name, default) end
	return default
end

local function ownCamps(bot)
	if camps == nil then
		camps = {}
		local okC, list = pcall(GetNeutralSpawners)
		if okC and type(list) == "table" then
			for _, c in pairs(list) do
				if type(c) == "table" and c.location ~= nil then camps[#camps + 1] = c end
			end
		end
	end
	return camps
end

-- Their jungle: from minute 15 a better core also takes the camps on their side that lie near its own half and
-- that no hero of theirs has been seen near lately (real pos 1: 3-16% of creep kills from the enemy jungle from 15:00,
-- rising with rank). N1 (6000): 57-89% of the farm loop's time at 30:00 was walking or waiting, with the own jungle
-- shared by three cores.
local function theirCampOk(bot, c)
	if knob("kfarm_theirs", 1) ~= 1 or DotaTime() < 60 * knob("kfarm_theirs_from", 15) then return false end
	if (bot.kuroS or 0) < knob("kfarm_theirs_skill", 0.55) then return false end
	if GetUnitToLocationDistance(GetAncient(GetOpposingTeam()), c.location) < knob("kfarm_theirs_base", 5500) then return false end
	local okI, seen = pcall(GetUnitList, UNIT_LIST_ENEMY_HEROES)
	if okI and type(seen) == "table" then
		for _, u in pairs(seen) do
			if u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() and GetUnitToLocationDistance(u, c.location) < knob("kfarm_theirs_clear", 2500) then return false end
		end
	end
	return true
end
local function campOk(bot, c)
	if c.team ~= bot:GetTeam() and not theirCampOk(bot, c) then return false end
	local lvl = bot:GetLevel()
	if c.type == "ancient" and lvl < 12 then return false end
	if c.type == "large" and lvl < 7 then return false end
	return true
end

local function safe(bot)
	if not bot:IsAlive() or bot:IsChanneling() then return false end
	if bot:GetHealth() < knob("kfarm_hp", 0.45) * bot:GetMaxHealth() then return false end
	-- a weak player stops farming the moment an enemy is on screen; a strong one keeps going unless they are close
	-- or outnumber the friends beside him
	local s = bot.kuroS or 0
	local foes = bot:GetNearbyHeroes(knob("kfarm_foe_range", 1500) - knob("kfarm_foe_range_gain", 550) * s, true, BOT_MODE_NONE)
	if foes ~= nil and #foes > 0 then
		if s < knob("kfarm_brave_from", 0.5) then return false end
		local friends = bot:GetNearbyHeroes(1200, false, BOT_MODE_NONE)
		if friends == nil or #friends - 1 < #foes then return false end
		for _, f in pairs(foes) do
			if GetUnitToUnitDistance(bot, f) < 700 then return false end
		end
	end
	return true
end

-- Enemy towers still standing (everyone can see those on the map).
local TOWER_IDS = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3, TOWER_MID_1, TOWER_MID_2, TOWER_MID_3, TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 }
local function underTheirTower(loc, range)
	for _, id in ipairs(TOWER_IDS) do
		local tw = GetTower(GetOpposingTeam(), id)
		if tw ~= nil and not tw:IsNull() and tw:IsAlive() and GetUnitToLocationDistance(tw, loc) < range then return true end
	end
	return false
end
-- The enemy lane creeps in reach that can be hit without standing under an enemy tower. (Before: any enemy tower
-- within 1300 of the bot meant "no creeps here", and the bot stood at the lane front doing nothing.)
local function farmableCreeps(bot)
	local creeps = bot:GetNearbyLaneCreeps(1500, true)
	if creeps == nil or #creeps == 0 then return nil end
	local out, keep = {}, knob("kfarm_tower", 900)
	for _, c in pairs(creeps) do
		if not underTheirTower(c:GetLocation(), keep) then out[#out + 1] = c end
	end
	if #out == 0 then return nil end
	return out
end
-- Cores do not farm on top of each other: a lane where a core with more claim to farm (the carry before the mid
-- before the offlaner) already stands is left to it, and a camp someone is walking to or hitting is theirs.
local campClaim = {}
local function laneTaken(bot, loc)
	if knob("kfarm_share", 1) ~= 1 then return false end
	if smurf(bot) >= knob("smurf_own_lanes", 0.5) then return false end      -- a smurf farms the wave wherever it is
	local mine = bot.assignedRole or 1
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m ~= bot and m:IsAlive() and (m.assignedRole or 5) < mine and (m.assignedRole or 5) <= 3
		and GetUnitToLocationDistance(m, loc) < knob("kfarm_share_range", 1400) then return true end
	end
	return false
end
local function campTaken(bot, idx)
	if knob("kfarm_share", 1) ~= 1 then return false end
	local c = campClaim[idx]
	return c ~= nil and c.pid ~= bot:GetPlayerID() and DotaTime() - c.at < knob("kfarm_claim", 20)
end

-- The nearest lane whose creeps are fighting somewhere safe for this bot: on its own side of the map, no enemy tower
-- on top of them, no enemy hero in sight there.
local LANES = { LANE_TOP, LANE_MID, LANE_BOT }
local function safeLane(bot)
	local best, bestD, bestLoc, bestReal = nil, knob("kfarm_lane_range", 4500), nil, nil
	for _, lane in ipairs(LANES) do
		if GetLaneFrontAmount(bot:GetTeam(), lane, false) <= knob("kfarm_lane_depth", 0.62) + knob("kfarm_lane_depth_gain", 0.16) * (bot.kuroS or 0) then
			local loc = GetLaneFrontLocation(bot:GetTeam(), lane, 0)
			local d = GetUnitToLocationDistance(bot, loc)
			-- not a lane whose wave is fighting under an enemy tower, and not one a richer core is already on
			local fix = knob("kfarm_fix", 1) == 1
			local dz = d * pull(bot, loc)
			if dz < bestD and not (fix and underTheirTower(loc, knob("kfarm_tower", 900) + 100)) and not (fix and laneTaken(bot, loc)) then best, bestD, bestLoc, bestReal = lane, dz, loc, d end
		end
	end
	return best, bestLoc, bestReal or bestD
end

-- What a player sees in passing: an own camp it stands near with no neutral in it is empty for this minute.
-- (O2: the farm loop's walking share stayed 55-99%: walking to camps that were already gone is one suspect.)
local function seeCamps(bot)
	if knob("kfarm_see", 1) ~= 1 then return end
	local t = DotaTime()
	if bot.kuroSeeAt ~= nil and t - bot.kuroSeeAt < 2 and t >= bot.kuroSeeAt then return end
	bot.kuroSeeAt = t
	local minute = math.floor(t / 60)
	local near = nil
	for i, c in ipairs(ownCamps(bot)) do
		if cleared[i] ~= minute and GetUnitToLocationDistance(bot, c.location) < knob("kfarm_see_range", 1100) then
			near = near or (bot:GetNearbyNeutralCreeps(1300) or {})
			local any = false
			for _, n in pairs(near) do
				if n ~= nil and not n:IsNull() and n:IsAlive() and GetUnitToLocationDistance(n, c.location) < 600 then any = true break end
			end
			if not any and (bot.kuroCamp == nil or bot.kuroCamp.idx ~= i) then cleared[i] = minute end
		end
	end
end
-- What the team can see: a camp in the team's vision with no neutral in it is empty for this minute, whoever on the
-- team is looking (the table is the team's: every bot of a team shares this file). S2 (6200): 43-66% of the farm
-- loop's time was walking to camps, 11-21 of them found empty on arrival per bot per 10 minutes.
local seenAt, neutralsNow = -1000, nil
local function visibleEmpty(i, c, minute)
	if knob("kfarm_vision", 1) ~= 1 then return false end
	local t = DotaTime()
	if neutralsNow == nil or t - seenAt > 1 or t < seenAt then
		seenAt = t
		local ok, list = pcall(GetUnitList, UNIT_LIST_NEUTRAL_CREEPS)
		neutralsNow = (ok and type(list) == "table") and list or {}
	end
	local okV, vis = pcall(IsLocationVisible, c.location)
	if not (okV and vis) then return false end
	for _, n in pairs(neutralsNow) do
		if n ~= nil and not n:IsNull() and n:IsAlive() and GetUnitToLocationDistance(n, c.location) < 600 then return false end
	end
	cleared[i] = minute
	return true
end
local campCap = nil          -- set for one pick: no camp further than this (a smurf still in his lane)
local function nearestCamp(bot, range)
	pcall(seeCamps, bot)
	if campCap ~= nil then range = math.min(range, campCap) end
	local minute, best, bestD = math.floor(DotaTime() / 60), nil, range
	for i, c in ipairs(ownCamps(bot)) do
		local gaveUp = bot.kuroCampSkip ~= nil and bot.kuroCampSkip.idx == i and DotaTime() - bot.kuroCampSkip.at < 60
		if campOk(bot, c) and cleared[i] ~= minute and not campTaken(bot, i) and not gaveUp and not visibleEmpty(i, c, minute) then
			local d = GetUnitToLocationDistance(bot, c.location) * pull(bot, c.location)
			if d < bestD then best, bestD = i, d end
		end
	end
	return best
end

-- What to hit next: { kind = "lane", creeps } / { kind = "walk", loc } / { kind = "camp", idx, loc } / nil.
-- The pattern good cores play: hit the wave, and every so often step out to the camp beside the lane and come back.
-- How often depends on the seat: a carry about every 30 seconds, a mid every 50, an offlaner every 75.
local function startCamp(bot, idx, t)
	bot.kuroCamp = { idx = idx, at = t }
	campClaim[idx] = { pid = bot:GetPlayerID(), at = t }
	return { kind = "camp", idx = idx, loc = camps[idx].location }
end

local function pick(bot)
	local t = DotaTime()
	if bot.kuroCamp ~= nil then                                           -- a camp already started is finished (within reason)
		-- the time allowed for a camp runs from when the bot gets there, not from when it set off (a camp a long walk
		-- away used to be given up half killed); the walk itself has its own limit
		local kc = bot.kuroCamp
		if kc.arrived == nil and GetUnitToLocationDistance(bot, camps[kc.idx].location) <= 500 then kc.arrived = t end
		-- The walk's clock runs only while the bot is walking in this loop (kc.walked, counted in F.Think): a push, a
		-- plan or a fight in between no longer uses it up (S3: bots set off for camps and cleared 0-5 per 10 minutes).
		-- A wall-clock limit still ends a camp left for good.
		local walked = (knob("kfarm_walk_clock", 1) == 1) and (kc.walked or 0) or (t - kc.at)
		local inTime = (kc.arrived ~= nil and t - kc.arrived < knob("kfarm_camp_time", 35))
			or (kc.arrived == nil and walked < knob("kfarm_camp_walk", 25) and t - kc.at < knob("kfarm_camp_wall", 75))
		if inTime and cleared[kc.idx] ~= math.floor(t / 60) then
			campClaim[kc.idx] = { pid = bot:GetPlayerID(), at = t }
			return { kind = "camp", idx = kc.idx, loc = camps[kc.idx].location }
		end
		if not inTime then
			bot.kuroCampSkip = { idx = kc.idx, at = t }                  -- out of time there: not that one again at once
			-- trace: why the camp was given up (ga after arriving, gw on a walk that ran out, pa pulled away: the loop
			-- had not run for a while)
			local fw = bot.kuroFarmWhy or {}
			bot.kuroFarmWhy = fw
			local k = kc.arrived ~= nil and "ga" or ((t - (bot.kuroFarmThinkAt or -1000) > 3) and "pa" or "gw")
			fw[k] = (fw[k] or 0) + 1
		end
		if campClaim[kc.idx] ~= nil and campClaim[kc.idx].pid == bot:GetPlayerID() then campClaim[kc.idx] = nil end
		bot.kuroCamp, bot.kuroCampDone = nil, t
	end
	local pos = bot.assignedRole or 1
	local cycle = pos == 1 and knob("kfarm_cycle1", 30) or pos == 2 and knob("kfarm_cycle2", 50) or knob("kfarm_cycle3", 75)
	local f = smurf(bot)
	if f > 0 then cycle = cycle + (knob("kfarm_cycle1", 30) - cycle) * f end       -- a smurf takes camps on the carry's rhythm
	local due = t - (bot.kuroCampDone or 0) > cycle
	local creeps = farmableCreeps(bot)
	if knob("kfarm_fix", 1) ~= 1 then                                     -- the older rule, for comparison in a test game
		local towers = bot:GetNearbyTowers(1300, true)
		creeps = (towers == nil or #towers == 0) and bot:GetNearbyLaneCreeps(1500, true) or nil
		if creeps ~= nil and #creeps == 0 then creeps = nil end
	end
	if creeps ~= nil and #creeps > 0 then
		bot.kuroWaitSince = nil
		if due then
			local near = nearestCamp(bot, knob("kfarm_hop", 2600))
			if near ~= nil then return startCamp(bot, near, t) end
		end
		return { kind = "lane", creeps = creeps }
	end
	local lane, loc, d = safeLane(bot)
	-- No creeps here: whatever is nearer, the camp or the lane's wave. (Before, a camp that was not "due" by the
	-- seat's rhythm was passed for a walk of up to 3200 to a lane, and the wave was often gone when it got there.)
	local nearMax = 0
	if knob("kfarm_nearer", 1) == 1 and not due then
		nearMax = math.min(knob("kfarm_near", 3000), (lane ~= nil and d >= knob("kfarm_at_lane", 800)) and d or 0)
	end
	if due or nearMax > 0 then
		local near = nearestCamp(bot, due and knob("kfarm_near", 3000) or nearMax)
		if near ~= nil then return startCamp(bot, near, t) end
	end
	-- Standing at a lane with no wave: a good player does not wait for the next one, it takes the camp beside the
	-- lane now (whatever its usual rhythm) and is back for the wave. A weak one stands and waits.
	if knob("kfarm_fix", 1) == 1 then
		if lane ~= nil and d < knob("kfarm_at_lane", 800) then
			bot.kuroWaitSince = bot.kuroWaitSince or t
			local s = bot.kuroS or 0
			local patience = knob("kfarm_wait_lo", 16) + (knob("kfarm_wait_hi", 2) - knob("kfarm_wait_lo", 16)) * s
			if t - bot.kuroWaitSince >= patience then
				local near = nearestCamp(bot, knob("kfarm_near", 3000))
				if near ~= nil then bot.kuroWaitSince = nil return startCamp(bot, near, t) end
			end
		else
			bot.kuroWaitSince = nil
		end
	end
	if lane ~= nil and d < knob("kfarm_back", 3200) then return { kind = "walk", loc = loc } end
	local far = nearestCamp(bot, knob("kfarm_range", 5200))
	if far ~= nil then return startCamp(bot, far, t) end
	if lane ~= nil then return { kind = "walk", loc = loc } end
	return nil
end

-- How much of the time a bot of this skill farms this way: none at the bottom, all of it at the top. Decided a
-- minute at a time so it comes in stretches, like a player who sometimes remembers and sometimes drifts.
local function onNow(bot, s)
	local share = (s - knob("kfarm_from", 0.12)) / math.max(0.01, knob("kfarm_full", 0.95) - knob("kfarm_from", 0.12))
	-- the carry lives in the jungle between waves; mid and offlane do it less (real games: about half and a third as many camps)
	local pos = bot.assignedRole or 1
	-- at the top of the ladder mid and offlane farm between fights nearly as steadily as the carry
	local p2, p3 = knob("kfarm_pos2", 0.6), knob("kfarm_pos3", 0.4)
	p2, p3 = p2 + (1 - p2) * knob("kfarm_pos_gain", 0.5) * s, p3 + (1 - p3) * knob("kfarm_pos_gain", 0.5) * s
	share = share * (pos == 1 and 1 or pos == 2 and p2 or p3)
	if S.Learned then share = share * S.Learned("farm_mult", s, 1) end
	-- a smurf farms every minute he is not needed (SM2: the 6200 mid's 10-20 was 31 creeps, a real Immortal mid 62)
	local f = smurf(bot)
	if f > 0 then share = math.max(share, math.min(1, f * knob("smurf_farm_share", 2))) end
	if share >= 1 then return true end
	if share <= 0 then return false end
	local minute = math.floor(DotaTime() / 60)
	local roll = ((minute * 7919 + bot:GetPlayerID() * 104729 + 13) % 100) / 100
	return roll < share
end

-- Two or more of his team (or one right beside him) with enemy heroes on them, within smurf_fight_range.
local function teamFighting(bot)
	local n, close = 0, false
	for i = 1, 5 do                  -- (GetNearbyHeroes reaches 1600 at most)
		local a = GetTeamMember(i)
		if a ~= nil and a ~= bot and not a:IsNull() and a:IsAlive() and GetUnitToUnitDistance(bot, a) < knob("smurf_fight_range", 3000) then
			local foes = a:GetNearbyHeroes(1000, true, BOT_MODE_NONE)
			if foes ~= nil and #foes > 0 then
				n = n + 1
				if GetUnitToUnitDistance(bot, a) < 1500 then close = true end
			end
		end
	end
	return n >= knob("smurf_fight_allies", 2) or close
end

-- The desire to farm this way right now, or nil to leave it to Open Hyper AI.
function F.Desire(bot, base)
	if okS and S and S.Closing then                 -- the team is closing out: nobody farms through it
		local okC, lane = pcall(S.Closing, bot)
		if okC and lane ~= nil then bot.kuroFarm = nil return nil end
	end
	if okS and S and S.Group then                   -- nor while the team is grouping to finish
		local okG, gl = pcall(S.Group, bot)
		if okG and gl ~= nil then bot.kuroFarm = nil return nil end
	end
	if okS and S and S.PlanOf and S.PlanMember then  -- nor while it follows one of the team's plans
		local okP, pl = pcall(S.PlanOf, bot)
		if okP and pl ~= nil and pl.goal ~= "gank" and pl.goal ~= "smoke" then
			local okM, on = pcall(S.PlanMember, bot)
			if okM and on then bot.kuroFarm = nil return nil end
		end
	end
	if okS and S and S.RoshanState then             -- nor through a Roshan that is being killed
		local okR, rs = pcall(S.RoshanState, bot)
		if okR and type(rs) == "table" and (rs.latch ~= nil or (rs.call ~= nil and S.RoshanBusy and S.RoshanBusy(bot))) then bot.kuroFarm = nil return nil end
	end
	bot.kuroFarm = nil
	if not (okS and S) then return nil end
	local s = S.Skill(bot)
	if s == nil then return nil end
	if type(base) == "number" and base >= 0.9 then return nil end          -- running from something: their call
	local t = DotaTime()
	-- Drifting: after the lanes break up a weak player spends stretches doing nothing useful (stands, wanders a
	-- little). Most of it at the bottom of the ladder, none from about Crusader up. Never with an enemy in sight.
	local drift = knob("drift_lo", 0.08) * (1 - s / math.max(0.01, knob("drift_until", 0.3)))
	if drift > 0 and t > 600 and t < 60 * knob("kfarm_end", 32) then
		local chunk = math.floor(t / 6)
		if ((chunk * 7919 + bot:GetPlayerID() * 104729 + 7) % 100) / 100 < drift and safe(bot) then
			bot.kuroFarm = { kind = "idle" }
			return knob("drift_desire", 0.6)
		end
	end
	bot.kuroS = s
	-- Overextending: a weak core sometimes walks up the lane that is pushed furthest and farms there alone, without
	-- looking at the map. It is the mistake that gets low-rank players picked off (and gives the other team its
	-- numbers lead). Most at the bottom of the ladder, gone by about Ancient. Stops short of the enemy tower.
	local careless = knob("careless_lo", 0.25) * (1 - s / math.max(0.01, knob("careless_until", 0.6)))
	-- nobody is above it: the best still get caught farming a lane too far up now and then, the greedy and the
	-- unaware most of all
	careless = math.max(careless, knob("careless_min", 0.04))
	if okS and S and S.Persona and knob("persona", 1) == 1 then
		local okP, p = pcall(S.Persona, bot)
		if okP and type(p) == "table" then careless = careless * (0.5 + p.greed) * (1.5 - p.aware) end
	end
	if careless > 0 and t > 60 * knob("careless_from", 12) and (bot.assignedRole or 1) <= 3
	and bot:IsAlive() and bot:GetHealth() > 0.4 * bot:GetMaxHealth() then
		local minute = math.floor(t / 60)
		if ((minute * 3571 + bot:GetPlayerID() * 9973 + 29) % 100) / 100 < careless then
			local best, bestA = nil, 0
			for _, lane in ipairs(LANES) do
				local a = GetLaneFrontAmount(bot:GetTeam(), lane, false)
				if a > bestA and a <= knob("careless_depth", 0.82) then best, bestA = lane, a end
			end
			if best ~= nil then
				bot.kuroFarm = { kind = "deep", loc = GetLaneFrontLocation(bot:GetTeam(), best, 0) }
				return knob("careless_desire", 0.66)
			end
		end
	end
	if not onNow(bot, s) then return nil end
	-- From when: real cores start taking camps between waves at minute 11 (Herald) to 8 (Immortal) on position 1,
	-- 16 to 11 on mid and 16 to 9 on the offlane (dota-laning L2, 487 ranked 7.42 games). kfarm_by_pos 0 = the old
	-- 12 to 7 for every core.
	local role = bot.assignedRole or 1
	if role > 3 then return nil end
	local lo, hi = knob("kfarm_start_lo", 12), knob("kfarm_start_hi", 7)
	if knob("kfarm_by_pos", 1) == 1 then
		lo = knob("kfarm_start" .. role .. "_lo", role == 1 and 11 or 16)
		hi = knob("kfarm_start" .. role .. "_hi", role == 1 and 8 or role == 2 and 11 or 9)
	end
	local start = lo + (hi - lo) * s
	-- A smurf has his lane won early and takes the camps beside it from smurf_start minutes, and he keeps farming
	-- the map between fights for the whole game (the loop hands over to Open Hyper AI at kfarm_end for everyone
	-- else); his team's plans, the close-out and Roshan still come first (see F.Desire above).
	local f = smurf(bot)
	local stop = knob("kfarm_end", 32)
	if f > 0 then
		-- (SM3, 3.0: from 8.5 the 6200 Ember spent 1.5 of his first 10 minutes in this loop, 76% of it walking to
		-- camps, while the wave he left died to the 935 Kunkka's; real Immortal mids take a first camp at 10.7)
		start = math.min(start, start + (knob("smurf_start", 10.5) - start) * f)
		stop = stop + knob("smurf_end_add", 45) * f
	end
	if t < 60 * start or t > 60 * stop then return nil end
	if not safe(bot) then return nil end
	-- His team fighting near him: he leaves the camp for the fight (SM3: Ember 163 neutral kills, his team lost
	-- 4-on-5 fights all game). From smurf_fight_from minutes; the fight itself is Open Hyper AI's.
	if f > 0 and t > 60 * knob("smurf_fight_from", 16) and teamFighting(bot) then return nil end
	campCap = nil
	if f > 0 and t < 60 * knob("smurf_lane_until", 12) then campCap = knob("smurf_early_camp", 1800) end   -- only the camp beside his lane
	local target = pick(bot)
	campCap = nil
	if target == nil then return nil end
	bot.kuroFarm = target
	-- committed: on its way to a camp it set off for, a bot keeps going unless something more pressing comes up
	if target.kind == "camp" and bot.kuroCamp ~= nil and bot.kuroCamp.arrived == nil then return knob("kfarm_commit", 0.78) end
	return knob("kfarm_desire", 0.7) + knob("smurf_farm_want", 0.08) * f
end

function F.Active(bot)
	return bot.kuroFarm ~= nil
end

local function weakest(list)
	local best, hp = nil, 1e9
	for _, u in pairs(list) do
		if u ~= nil and not u:IsNull() and u:IsAlive() and u:GetHealth() < hp then best, hp = u, u:GetHealth() end
	end
	return best
end

function F.Think(bot)
	local target = bot.kuroFarm
	if target == nil then return end
	local now = DotaTime()
	local kc = bot.kuroCamp
	if kc ~= nil and kc.arrived == nil and target.kind == "camp" and bot.kuroFarmThinkAt ~= nil and now >= bot.kuroFarmThinkAt then
		kc.walked = (kc.walked or 0) + math.min(0.5, now - bot.kuroFarmThinkAt)
	end
	bot.kuroFarmThinkAt = now
	-- for the trace line: how much of this farming is walking or waiting rather than hitting something
	bot.kuroFarmN = (bot.kuroFarmN or 0) + 1
	if target.kind == "walk" or target.kind == "idle" or (target.kind == "camp" and GetUnitToLocationDistance(bot, target.loc) > 450) then
		bot.kuroFarmW = (bot.kuroFarmW or 0) + 1
		-- where the walking goes (trace: wl to a lane's wave, wt standing at a lane with no wave, wc to a camp)
		local fw = bot.kuroFarmWhy or {}
		bot.kuroFarmWhy = fw
		local k = target.kind == "camp" and "wc" or (target.kind == "walk" and (GetUnitToLocationDistance(bot, target.loc) < 300 and "wt" or "wl")) or "wi"
		fw[k] = (fw[k] or 0) + 1
	end
	if target.kind == "lane" then
		local u = weakest(target.creeps)
		if u ~= nil then
			bot:SetTarget(u)
			bot:Action_AttackUnit(u, true)
		end
		return
	end
	if target.kind == "idle" then
		if bot.kuroIdleAt == nil or DotaTime() - bot.kuroIdleAt > 3 then
			bot.kuroIdleAt = DotaTime()
			bot:Action_MoveToLocation(bot:GetLocation() + RandomVector(180))
		end
		return
	end
	if target.kind == "deep" then
		local towers = bot:GetNearbyTowers(900, true)
		if towers ~= nil and #towers > 0 then return end                     -- waits outside tower range
		local creeps = bot:GetNearbyLaneCreeps(900, true)
		local u = creeps and weakest(creeps) or nil
		if u ~= nil then
			bot:SetTarget(u)
			bot:Action_AttackUnit(u, true)
		else
			bot:Action_MoveToLocation(target.loc)
		end
		return
	end
	if target.kind == "walk" then
		bot:Action_MoveToLocation(target.loc)
		return
	end
	local d = GetUnitToLocationDistance(bot, target.loc)
	if d > 450 then
		bot:Action_MoveToLocation(target.loc)
		return
	end
	local neutrals = bot:GetNearbyNeutralCreeps(800)
	local u = neutrals and weakest(neutrals) or nil
	if u == nil then
		-- empty: look elsewhere until the next minute (trace: e = found empty on arrival, c = cleared by this bot)
		local fw = bot.kuroFarmWhy or {}
		bot.kuroFarmWhy = fw
		if bot.kuroCampHit ~= target.idx then fw.e = (fw.e or 0) + 1 else fw.c = (fw.c or 0) + 1 end
		bot.kuroCampHit = nil
		cleared[target.idx] = math.floor(DotaTime() / 60)
		bot.kuroCamp, bot.kuroCampDone = nil, DotaTime()
		return
	end
	bot.kuroCampHit = target.idx
	bot:SetTarget(u)
	bot:Action_AttackUnit(u, true)
end

return F
