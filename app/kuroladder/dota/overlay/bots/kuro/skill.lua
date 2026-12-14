-- KuroLadder skill layer. Each bot gets an MMR from the lineup file (by seat, else by hero, else its team's average).
-- No lineup skill table = layer off, and Open Hyper AI plays as it normally does.
local M = {}
local C = nil
local ok, c = pcall(require, "game/Customize/general")
if ok and type(c) == "table" then C = c end

local function knob(name, default)
	local k = C and C.KuroKnobs
	if type(k) == "table" and tonumber(k[name]) then return tonumber(k[name]) end
	return default
end

-- Which seat a bot sits in: its team and the position (1..5) it plays. The lineup file lists every bot's rating
-- and leanings under that (Customize.KuroSeats), because the hero is not a safe key: when the person picks a hero
-- the lineup had given to a bot, Open Hyper AI hands that bot another one, and a rating kept under the hero's name
-- is lost (or, worse, found under a hero meant for someone else). Hero names are still read when no seat is listed.
local Role = nil
function M.Position(bot)
	local r = tonumber(bot.assignedRole)
	if r == nil and bot:GetTeam() == GetTeam() then
		if Role == nil then
			local okR, mod = pcall(require, GetScriptDirectory() .. "/FunLib/aba_role")
			Role = (okR and type(mod) == "table") and mod or false
		end
		if Role and type(Role.GetPosition) == "function" then
			local okP, v = pcall(Role.GetPosition, bot)
			if okP then r = tonumber(v) end
		end
	end
	if r == nil or r < 1 or r > 5 then return nil end
	return math.floor(r)
end
function M.Seat(bot)
	local t = C and C.KuroSeats
	if type(t) ~= "table" or knob("seats", 1) ~= 1 then return nil end
	local side = t[bot:GetTeam() == TEAM_RADIANT and "radiant" or "dire"]
	if type(side) ~= "table" then return nil end
	local okP, pos = pcall(M.Position, bot)
	if not okP or pos == nil then return nil end
	local seat = side[pos]
	if type(seat) ~= "table" then return nil end
	return seat
end

function M.MMR(bot)
	local t = C and C.KuroSkill
	if type(t) ~= "table" then return nil end
	local seat = M.Seat(bot)
	local v = seat and tonumber(seat.mmr) or nil
	if v == nil then v = t[bot:GetUnitName()] end
	if v == nil then
		if bot:GetTeam() == TEAM_RADIANT then v = t.radiant else v = t.dire end
	end
	return tonumber(v)
end

-- A line in all chat for whoever reads the replay afterwards (test games only: knob trace = 1).
-- The same, as a map ping a replay keeps (test games only: knob trace_ping = 1). The replay parser the reviewer
-- uses shows no bot chat, but every map ping is in a replay with its player and its exact spot. So each event is
-- a danger ping outside the playing area, off the west edge of the map: x = -8200 + 50 x kind, y = -8200 + 25 x
-- value (kind 1..15, value 0..599). tools/replay_trace.py reads them back. KINDS there must match the numbers here.
M.PING = { rosh_call = 1, rosh_start = 2, rosh_end = 3, rosh_lapsed = 4, hg_go = 5, hg_no = 6, hg_out = 7, close_lane = 8,
	end_target = 9, group = 10, lh10 = 11, lh20 = 12, lh30 = 13, farm_walk = 14, plan = 15 }
-- The engine keeps one ping per player per second (M1: the smallest gap between two pings of one player was 30
-- ticks, and every second event of a bot in the same second was lost). So each bot keeps a queue and sends at most
-- one ping every trace_ping_gap seconds; the queue is emptied from the bot's own frame (M.Track) and from here.
-- A queued event reaches the replay late by the gap times its place in the queue (a 10:00 line: about a second).
-- A team call's own map ping (M.Call) goes through the same queue while trace_ping is on.
local function flush(bot)
	local q = bot.kuroPingQ
	if q == nil or #q == 0 then return end
	local t = DotaTime()
	if bot.kuroPingAt ~= nil and t - bot.kuroPingAt < knob("trace_ping_gap", 1.1) and t >= bot.kuroPingAt then return end
	local p = table.remove(q, 1)
	bot.kuroPingAt = t
	pcall(bot.ActionImmediate_Ping, bot, p[1], p[2], p[3])
end
local function ping(bot, x, y, normal)
	bot.kuroPingQ = bot.kuroPingQ or {}
	local q = bot.kuroPingQ
	if #q >= knob("trace_ping_queue", 60) then table.remove(q, 1) end      -- a stuck queue keeps the newest
	q[#q + 1] = { x, y, normal }
	flush(bot)
end
local function code(bot, kind, value)
	if knob("trace_ping", 0) ~= 1 or kind == nil then return end
	local v = math.max(0, math.min(599, math.floor((tonumber(value) or 0) + 0.5)))
	ping(bot, -8200 + 50 * kind, -8200 + 25 * v, false)
end
M.Code = code
M.FlushPings = function(bot) if bot.kuroPingQ ~= nil then pcall(flush, bot) end end
local function note(bot, text, kind, value)
	if knob("trace", 0) == 1 then pcall(bot.ActionImmediate_Chat, bot, text, true) end
	code(bot, kind, value)
end
M.Note = note

-- Who this bot is. No two bots play the same: each has its own leanings (0..1), from the lineup file when the
-- ladder knows the bot, otherwise rolled when the game starts, and its own form on the day.
--   aggr  how readily it fights, dives and chases        greed  how much it puts its own farm first
--   aware how well it reads the map and the fight        team   how readily it follows the team's call
local TRAITS = { "aggr", "greed", "aware", "team" }
function M.Persona(bot)
	local p = bot.kuroPersona
	if p ~= nil then return p end
	local given = M.Seat(bot)
	if given == nil or tonumber(given.aggr) == nil then given = C and type(C.KuroTraits) == "table" and C.KuroTraits[bot:GetUnitName()] or nil end
	p = {}
	for _, name in ipairs(TRAITS) do
		local v = type(given) == "table" and tonumber(given[name]) or nil
		if v == nil then v = (RandomFloat(0, 1) + RandomFloat(0, 1)) / 2 end
		p[name] = math.max(0, math.min(1, v))
	end
	p.form = (RandomFloat(0, 1) + RandomFloat(0, 1) - 1) * knob("form_spread", 0.08)     -- a good day or a bad one
	p.deaths, p.wasAlive = {}, true
	bot.kuroPersona = p
	return p
end

-- Tilt: a bot that keeps dying plays worse for a while (more for some than for others).
local function tilt(bot, p)
	local t = DotaTime()
	local alive = bot:IsAlive()
	if p.wasAlive and not alive then p.deaths[#p.deaths + 1] = t end
	p.wasAlive = alive
	local n = 0
	for i = #p.deaths, 1, -1 do
		if t - p.deaths[i] < 60 * knob("tilt_minutes", 4) then n = n + 1 else break end
	end
	if n < 2 then return 0 end
	return knob("tilt", 0.03) * math.min(3, n - 1) * (0.5 + (1 - p.aware))
end

-- 0 (bottom of Herald) .. 1 (top of Immortal): the bot's rating, moved by its form today and by tilt
function M.Skill(bot)
	local m = M.MMR(bot)
	if m == nil then return nil end
	local s = m / 6000
	if knob("persona", 1) == 1 then
		local ok, p = pcall(M.Persona, bot)
		if ok and type(p) == "table" then
			s = s + p.form
			local okT, v = pcall(tilt, bot, p)
			if okT and type(v) == "number" then s = s - v end
		end
	end
	return math.max(0, math.min(1, s))
end

-- The bot's rating alone (0..1, no form or tilt): what its teammates know of it from the lobby.
local function rated(bot)
	local m = M.MMR(bot)
	if m == nil then return nil end
	return math.max(0, math.min(1, m / 6000))
end
-- How good this bot's team is: the mean rating of the five (SM1/SM2: a 6200 mid with four 935s is a 1990 team, and
-- the team's calls are that team's calls, not an Immortal team's).
function M.TeamSkill(bot)
	local sum, n = 0, 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() then
			local v = rated(m)
			if v ~= nil then sum, n = sum + v, n + 1 end
		end
	end
	if n == 0 then return nil end
	return sum / n
end
-- The skill a team's call is made with: the caller's own, but no more than smurf_call_over above the team's mean.
-- A smurf can call the shots; the four who carry them out are still who they are.
function M.CallSkill(bot, s)
	if knob("smurf", 1) ~= 1 then return s end
	local okT, ts = pcall(M.TeamSkill, bot)
	if not okT or ts == nil then return s end
	return math.min(s, ts + knob("smurf_call_over", 0.15))
end
-- Smurf: how far a core is above the rest of its team (0 = no more than smurf_from above the others' mean,
-- 1 = smurf_from + smurf_span or more). A player like that in a weak game farms the map and takes the space the
-- game gives him, and joins his team only for what decides the game (SM1/SM2: a 6200 mid with four 935s ended
-- with 184-194 last hits at 47-57 minutes, a real one has 400+). Supports are never smurfs here. Worked out once
-- every 5 s per bot from the lineup's ratings (which every player knows from the lobby).
function M.Smurf(bot)
	if knob("smurf", 1) ~= 1 then return 0 end
	local t = DotaTime()
	if bot.kuroSmurfAt ~= nil and t - bot.kuroSmurfAt < 5 and t >= bot.kuroSmurfAt then return bot.kuroSmurf end
	bot.kuroSmurfAt = t
	bot.kuroSmurf = 0
	local me = rated(bot)
	if me == nil then return 0 end
	local sum, n = 0, 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and m ~= bot then
			local v = rated(m)
			if v ~= nil then sum, n = sum + v, n + 1 end
		end
	end
	if n == 0 then return 0 end
	local edge = me - sum / n
	local f = (edge - knob("smurf_from", 0.15)) / math.max(0.01, knob("smurf_span", 0.35))
	if f <= 0 then return 0 end
	local okP, pos = pcall(M.Position, bot)
	pos = (okP and pos) or tonumber(bot.assignedRole) or 1
	if pos > 3 then return 0 end
	bot.kuroSmurf = math.min(1, f)
	return bot.kuroSmurf
end

-- A misread: for a short while the bot judges the situation wrongly. "over" = it thinks things are better than
-- they are (stays in a lost fight, pushes without the numbers, starts Roshan with enemies about); "under" = it
-- hangs back from something that was there to take. Everyone has them, the best players too, only less often:
-- never zero at any rating.
function M.Misread(bot, s)
	if knob("persona", 1) ~= 1 then return nil end
	local t = DotaTime()
	if t < 60 * knob("misread_from", 5) then return nil end
	if bot.kuroMisUntil ~= nil and t < bot.kuroMisUntil then return bot.kuroMis end
	if bot.kuroMisRoll ~= nil and t < bot.kuroMisRoll then return nil end
	bot.kuroMisRoll = t + knob("misread_every", 30)
	bot.kuroMis = nil
	local p = M.Persona(bot)
	local a, b = knob("misread_lo", 0.24), knob("misread_hi", 0.07)
	local chance = (a + (b - a) * s) * (1.35 - 0.7 * p.aware)
	if RandomFloat(0, 1) < chance then
		bot.kuroMis = RandomFloat(0, 1) < (0.3 + 0.5 * p.aggr) and "over" or "under"
		bot.kuroMisUntil = t + RandomFloat(knob("misread_min", 10), knob("misread_max", 28))
		bot.kuroMisCount = (bot.kuroMisCount or 0) + 1
	end
	return bot.kuroMis
end

M.Knob = knob

-- What the ladder has learned: a correction per skill band (seven bands up the ladder), written by the app after
-- each of your games from how the bots of that band did against real players of that medal ("lh_shift@3").
function M.Band(s) return math.max(0, math.min(6, math.floor(s * 7))) end
function M.Learned(name, s, default)
	return knob(name .. "@" .. M.Band(s), default)
end

-- chance to take a last hit that is there to be taken
function M.LastHitChance(s) return math.max(0.3, math.min(1, knob("lh_base", 0.76) + knob("lh_gain", 0.4) * s + M.Learned("lh_shift", s, 0))) end
-- One roll per creep: on a miss this bot does not get its timed hit on that creep (it may still die to a stray attack).
function M.TakeLastHit(bot, creep)
	local s = M.Skill(bot)
	if s == nil then return creep end
	if creep.kuroRolledLH == nil then
		creep.kuroRolledLH = true
		bot.kuroLHSeen = (bot.kuroLHSeen or 0) + 1
		if RandomFloat(0, 1) > M.LastHitChance(s) then
			creep.kuroSkipLH = true
			bot.kuroLHSkip = (bot.kuroLHSkip or 0) + 1
		end
	end
	if creep.kuroSkipLH then return nil end
	return creep
end
-- chance to deny an allied creep that could be denied (real players deny 3-8 by 10 minutes at every medal)
function M.DenyChance(s) return knob("deny_base", 0.35) + knob("deny_gain", 0.25) * s end
-- from this skill (0..1) up, a bot holds its attack until a creep can be killed, instead of hitting it early
function M.PatienceFrom() return knob("patience_from", 0.42) end

-- A knob that runs from one value at skill 0 to another at skill 1: name_lo .. name_hi
local function slope(name, lo, hi, s) local a = knob(name .. "_lo", lo) return a + (knob(name .. "_hi", hi) - a) * s end

-- How much a bot wants a mode (farm, push, roam, ward, fight). Urgent desires (0.9 and up) and "no" are left alone.
local DESIRE = { farm = { 1, 1 }, push = { 1, 1 }, roam = { 1, 1 }, ward = { 1, 1 }, fight = { 1, 1 } }
-- which leaning moves which desire, and by how much either way (0.5 = no change)
local LEAN = { farm = { "greed", 0.3 }, push = { "aggr", 0.2 }, roam = { "aggr", 0.3 }, fight = { "aggr", 0.3 }, ward = { "team", 0.3 } }
local PUSH_LANE = { push_top = LANE_TOP, push_mid = LANE_MID, push_bot = LANE_BOT }
local LANE_WORD = { push_top = "top", push_mid = "mid", push_bot = "bot" }
local LANE_NAME = {}
for word, lane in pairs({ top = LANE_TOP, mid = LANE_MID, bot = LANE_BOT }) do LANE_NAME[lane] = word end

local function aliveCount(team)
	local n = 0
	for _, pid in pairs(GetTeamPlayers(team)) do
		if IsHeroAlive(pid) then n = n + 1 end
	end
	return n
end

-- Calls: what a player would say or ping to their team. One call per team every so often, never spam.
local lastCall = {}
function M.Call(bot, text, loc)
	local team, t = bot:GetTeam(), DotaTime()
	if lastCall[team] ~= nil and t - lastCall[team] < knob("call_gap", 45) then return end
	lastCall[team] = t
	if knob("calls", 1) ~= 1 then return end
	bot:ActionImmediate_Chat(text, false)
	if loc ~= nil then
		if knob("trace_ping", 0) == 1 then ping(bot, loc.x, loc.y, true)
		else bot:ActionImmediate_Ping(loc.x, loc.y, true) end
	end
end

-- The lane a team pushes when nothing else has picked one: the one already pushed furthest (the same answer for
-- every bot on the team, so they arrive together instead of one per lane). Held for a minute at a time.
local teamLane = {}
function M.TeamLane(bot)
	local team, minute = bot:GetTeam(), math.floor(DotaTime() / 60)
	local c = teamLane[team]
	if c ~= nil and c.minute == minute then return c.lane end
	local best, bestA = LANE_MID, -1
	for _, lane in ipairs({ LANE_MID, LANE_TOP, LANE_BOT }) do
		local a = GetLaneFrontAmount(team, lane, false)
		if a > bestA + 0.03 then best, bestA = lane, a end
	end
	-- better: the nearest lane with something the team may take (M.PickLane); the furthest-pushed lane only when
	-- that has no answer
	if M.PickLane then
		local okS, sk = pcall(M.Skill, bot)
		local okP, lane = pcall(M.PickLane, bot, (okS and type(sk) == "number") and sk or 0.5)
		if okP and lane ~= nil then best = lane end
	end
	teamLane[team] = { minute = minute, lane = best }
	return best
end

-- Ahead on what everyone can see: the kill score and the towers standing. A team that is clearly ahead plays like
-- it has an extra hero (it pushes without waiting for a pick). Worked out once every ten seconds per team.
local aheadAt, aheadIs = {}, {}
local TOWERS = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3, TOWER_MID_1, TOWER_MID_2, TOWER_MID_3, TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 }
local function towersUp(team)
	local n = 0
	for _, t in ipairs(TOWERS) do
		local u = GetTower(team, t)
		if u ~= nil and not u:IsNull() and u:IsAlive() then n = n + 1 end
	end
	return n
end
local function teamKills(team)
	local n = 0
	for _, pid in pairs(GetTeamPlayers(team)) do n = n + (GetHeroKills(pid) or 0) end
	return n
end
function M.Ahead(bot)
	local team, t = bot:GetTeam(), DotaTime()
	if t < 60 * knob("ahead_from", 18) then return false end
	if aheadAt[team] ~= nil and t - aheadAt[team] < 10 then return aheadIs[team] end
	local other = GetOpposingTeam()
	local kills = teamKills(team) - teamKills(other)
	local towers = towersUp(team) - towersUp(other)
	aheadAt[team] = t
	aheadIs[team] = (kills >= knob("ahead_kills", 8) and towers >= 0) or towers >= knob("ahead_towers", 2)
	return aheadIs[team]
end

-- The other team is clearly ahead on what everyone can see (the same test as M.Ahead, the other way round).
function M.Behind(bot)
	local team, t = bot:GetTeam(), DotaTime()
	if t < 60 * knob("ahead_from", 18) then return false end
	local other = GetOpposingTeam()
	local kills = teamKills(other) - teamKills(team)
	local towers = towersUp(other) - towersUp(team)
	return (kills >= knob("ahead_kills", 8) and towers >= 0) or towers >= knob("ahead_towers", 2)
end

-- Closing out. When the other team is missing heroes for long enough to lose buildings, the whole team drops what
-- it is doing and takes the lane together: towers, barracks, the Ancient. This is not a style choice and no bot
-- talks itself out of it: three more alive at any time after the lanes, two more from the mid game, and from
-- minute 28 (when respawns are long) even one more for a team that is already ahead. Returns the lane, or nil.
local closeAt, closeLane, closeHeld, closeStart = {}, {}, {}, {}
-- How long the other team's dead stay dead. Nobody is told a respawn timer, so it is worked out the way a player
-- does it: who died when, and roughly how long a hero of that level is gone. A hero about to come back does not
-- count as missing (a "5v3" that is a 5v5 in ten seconds is not a chance to take a base).
local seenAlive, diedAt = {}, {}
local function respawnGuess(pid)
	local lvl = nil
	local okL, v = pcall(GetHeroLevel, pid)
	if okL and type(v) == "number" and v > 0 then lvl = v end
	if lvl == nil then lvl = math.min(30, 1 + DotaTime() / 100) end
	return math.min(100, knob("respawn_base", 6) + knob("respawn_per_level", 3.7) * lvl)
end
local function missingFor(team, atLeast)
	local t, n = DotaTime(), 0
	for _, pid in pairs(GetTeamPlayers(team)) do
		local alive = IsHeroAlive(pid)
		if seenAlive[pid] ~= false and not alive then diedAt[pid] = t end
		seenAlive[pid] = alive
		if not alive then
			local back = (diedAt[pid] or t) + respawnGuess(pid)
			if atLeast <= 0 or back - t >= atLeast then n = n + 1 end
		end
	end
	return n
end
-- How long a numbers lead will last: the seconds until enough of their dead are back that the lead is below
-- `need`, by the same reckoning (who died when, how long a hero of that level is gone). Returns seconds, lead now.
function M.Edge(bot, need)
	local t, backs = DotaTime(), {}
	for _, pid in pairs(GetTeamPlayers(GetOpposingTeam())) do
		local alive = IsHeroAlive(pid)
		if seenAlive[pid] ~= false and not alive then diedAt[pid] = t end
		seenAlive[pid] = alive
		if not alive then backs[#backs + 1] = math.max(0, (diedAt[pid] or t) + respawnGuess(pid) - t) end
	end
	table.sort(backs)
	local lead = #backs - (5 - aliveCount(bot:GetTeam()))
	if lead < need or need < 1 then return 0, lead end
	return backs[lead - need + 1] or 0, lead
end

-- What is standing (everyone sees the buildings on the map).
-- (built on first use: the lane and building numbers are the game's, and a table keyed by one that is missing
-- would stop this whole file from loading)
local LANE_TOWERS, LANE_RAX = nil, nil
local function laneTables()
	if LANE_TOWERS == nil then
		local tw, rx = {}, {}
		if LANE_TOP ~= nil then tw[LANE_TOP], rx[LANE_TOP] = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3 }, { BARRACKS_TOP_MELEE, BARRACKS_TOP_RANGED } end
		if LANE_MID ~= nil then tw[LANE_MID], rx[LANE_MID] = { TOWER_MID_1, TOWER_MID_2, TOWER_MID_3 }, { BARRACKS_MID_MELEE, BARRACKS_MID_RANGED } end
		if LANE_BOT ~= nil then tw[LANE_BOT], rx[LANE_BOT] = { TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 }, { BARRACKS_BOT_MELEE, BARRACKS_BOT_RANGED } end
		LANE_TOWERS, LANE_RAX = tw, rx
	end
	return LANE_TOWERS, LANE_RAX
end
local function standing(u) return u ~= nil and not u:IsNull() and u:IsAlive() end
-- their outermost tier-1 or tier-2 tower still standing in this lane, or nil when only the high ground is left
local function outerTower(lane)
	local ids = laneTables()[lane] or {}
	for i = 1, 2 do
		if ids[i] ~= nil then
			local tw = GetTower(GetOpposingTeam(), ids[i])
			if standing(tw) then return tw end
		end
	end
	return nil
end
local function raxOpen(lane)
	local _, rax = laneTables()
	for _, id in pairs(rax[lane] or {}) do
		if not standing(GetBarracks(GetOpposingTeam(), id)) then return true end
	end
	return false
end
local function anyRaxOpen()
	return raxOpen(LANE_TOP) or raxOpen(LANE_MID) or raxOpen(LANE_BOT)
end
M.OuterTower, M.RaxOpen = outerTower, raxOpen

-- Going up their high ground. Real attackers walk in with two or more heroes up, or the Aegis; an entry that takes
-- nothing is over in about 20 seconds, and the attackers come off worse in under one entry in ten. The bots went
-- up on a two-hero lead with 20 seconds left on it and were still there when five defenders were back. So: a
-- team may go up a lane when
--   it holds the Aegis; or
--   its lead of two (one, once a barracks of theirs is down) will still be there for hg_min_edge seconds after the
--   third of them has got to the lane, and its creep wave is there (or the lead is long enough to bring it); or
--   a barracks is already down, it is ahead on the scoreboard and not behind on heroes; or
--   the game is very late (so that every game ends).
-- Being ahead on the scoreboard alone is no longer enough before a barracks falls. Once up, the team stays until
-- the lead has hg_leave_before seconds left (a little longer if a building in front of it is nearly dead).
-- Returns allowed, why, lead, seconds of lead left, seconds to get there. One answer per team and lane a second.
-- Our lane creeps at the building of theirs this lane's entry would hit (its T3, else a barracks, else a base tower
-- or the Ancient): without them a tower takes little damage (backdoor protection) and an entry takes nothing (O1:
-- 2132 damage to a T3 with no wave, nothing fell).
-- Both of their base towers are down: the Ancient is open (Q6, 2700: 20 minutes from the T4s to the Ancient).
local function t4sDown()
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
		if id ~= nil and standing(GetTower(GetOpposingTeam(), id)) then return false end
	end
	return true
end
M.T4sDown = t4sDown
local creepSeen = {}
local function creepsAtTarget(team, lane)
	if knob("end_open", 1) == 1 and t4sDown() then return true end           -- the Ancient is open: heroes take it
	local tw, rx = laneTables()
	local other = (team == TEAM_RADIANT) and TEAM_DIRE or TEAM_RADIANT
	local target = GetTower(other, (tw[lane] or {})[3])
	if not standing(target) then
		target = nil
		for _, id in pairs(rx[lane] or {}) do
			local b = GetBarracks(other, id)
			if standing(b) then target = b break end
		end
	end
	if target == nil then
		for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
			local b = id ~= nil and GetTower(other, id) or nil
			if standing(b) then target = b break end
		end
	end
	if target == nil then target = GetAncient(other) end
	if not standing(target) then return true end
	-- a wave there in the last hg_creep_mem seconds counts (P2, 4600: waves come and die every 30 s, and the answer
	-- flipped every few seconds, which broke entries and sieges that were under way)
	local key, t = team * 10 + lane, DotaTime()
	if M.CreepsNear(target) then creepSeen[key] = t return true end
	return creepSeen[key] ~= nil and t - creepSeen[key] <= knob("hg_creep_mem", 25) and t >= creepSeen[key]
end
-- Any barracks of theirs still standing
local function anyRaxStanding()
	local _, rx = laneTables()
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		for _, id in pairs(rx[l] or {}) do
			if standing(GetBarracks(GetOpposingTeam(), id)) then return true end
		end
	end
	return false
end
-- Our creeps at this building (within hg_creep_range)
function M.CreepsNear(u)
	local range = knob("hg_creep_range", 1100)
	for _, c in pairs(GetUnitList(UNIT_LIST_ALLIED_CREEPS) or {}) do
		if c ~= nil and not c:IsNull() and c:IsAlive() and GetUnitToUnitDistance(c, u) < range then return true end
	end
	return false
end
M.CreepsAtTarget = creepsAtTarget
local upLatch, upCache, upState = {}, {}, {}
local function teamTravel(bot, loc)
	local ds = {}
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then ds[#ds + 1] = GetUnitToLocationDistance(m, loc) end
	end
	table.sort(ds)
	local d = ds[math.min(3, #ds)] or 99999
	local secs = d / knob("hg_speed", 330)
	if d > knob("close_tp_min", 4500) then secs = math.min(secs, knob("hg_tp_time", 999)) end   -- (8 = assume the team teleports, with close_tp_team 1)
	return secs
end
local function finishing(bot)
	-- a tower or barracks of theirs in front of someone on the team is nearly dead
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then
			for _, list in ipairs({ m:GetNearbyTowers(1000, true) or {}, m:GetNearbyBarracks(1000, true) or {} }) do
				for _, b in pairs(list) do
					if standing(b) and b:GetHealth() < knob("hg_finish", 0.25) * b:GetMaxHealth() then return true end
				end
			end
		end
	end
	return false
end
function M.MayGoUp(bot, lane, s)
	local team, t = bot:GetTeam(), DotaTime()
	local key = team * 10 + lane
	local c = upCache[key]
	if c ~= nil and t - c.at < 1 and t >= c.at then return c.ok, c.why, c.lead, c.edge, c.travel end
	local ok, why, lead, edge, travel = false, "no lead", 0, 0, 0
	local latched = upLatch[team] == lane
	local late = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * (s or 0.5)
	local st = upState[team]
	if st == nil then st = {} upState[team] = st end
	M.Edge(bot, 1)                                   -- (who of theirs is dead, and since when, is up to date from here on)
	-- An entry that gets nothing is over in 20 seconds in real games: nothing of theirs has fallen and nobody of theirs
	-- has died since the team went up, or it is now outnumbered: out, and no new entry for a minute (90 s once a
	-- barracks is down). Unless a building in front of them is nearly dead.
	local standingNow = 0
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local tw, rx = laneTables()
		if standing(GetTower(GetOpposingTeam(), (tw[l] or {})[3])) then standingNow = standingNow + 1 end
		for _, id in pairs(rx[l] or {}) do
			if standing(GetBarracks(GetOpposingTeam(), id)) then standingNow = standingNow + 1 end
		end
	end
	if latched and st.since ~= nil and knob("hg_try_rule", 1) == 1 then
		local died = false
		for _, pid in pairs(GetTeamPlayers(GetOpposingTeam())) do
			if diedAt[pid] ~= nil and diedAt[pid] > st.since then died = true end
		end
		local tried = t - st.since
		local limit = knob("hg_try_lo", 25) + (knob("hg_try_hi", 20) - knob("hg_try_lo", 25)) * (s or 0.5)
		-- (W1, Will's 935 game on 2.8: his team took a barracks at 41 and 44 min, stayed on their high ground while the
		-- defenders came back to five, and lost three or four heroes each time; then lost its own base. Level on
		-- heroes is no longer enough to stay: out, unless a building is nearly dead or the Aegis is held.)
		local diff = aliveCount(team) - aliveCount(GetOpposingTeam())
		-- (but not once the game is late: "late" lets a level team in, and leaving it at once made the team walk up and
		-- out every second, Q9 2700 on 2.9d, 57-63 min "go: late" / "out: outnumbered after 1s")
		local behind = diff < 0 or (diff <= 0 and knob("hg_out_level", 1) == 1 and not M.TeamHasAegis(bot) and not (knob("end_open", 1) == 1 and t4sDown())
			and t / 60 <= late + knob("late_all", 14))
		-- (an entry with the Aegis is not timed: it lasts until the Aegis is used or something falls; N1 37:34 walked out
		-- after 3 s with it)
		-- (the Ancient does not fall in 20 s: with their T4s down only being outnumbered sends the team out)
		local aegisIn = (knob("hg_aegis_stay", 1) == 1 and M.TeamHasAegis(bot)) or (knob("end_open", 1) == 1 and t4sDown())
		if (behind or (tried > limit and not died and standingNow >= (st.standing or standingNow) and not aegisIn)) and not finishing(bot) then
			upLatch[team], st.since = nil, nil
			st.outUntil = t + (anyRaxOpen() and knob("hg_reentry", 90) or knob("hg_out", 60))
			note(bot, "KLH " .. (LANE_NAME[lane] or "?") .. " out: " .. (behind and "outnumbered" or "nothing taken") .. " after " .. math.floor(tried) .. "s", M.PING.hg_out, tried)
			latched = false
		end
	end
	-- (the lockout used to end at the late minute, so after it a team told "out: outnumbered" was let back in the same
	-- second, every second: M1 48:02-48:05. Now it holds then too, and "late" does not send an outnumbered team up.)
	local lockLate = knob("hg_late_lock", 1) == 1
	if st.outUntil ~= nil and t < st.outUntil and (lockLate or t / 60 <= late + knob("late_all", 14)) then
		why = "just left"
	elseif M.TeamHasAegis(bot) then ok, why = true, "aegis"
	elseif t / 60 > late + knob("late_all", 14) and not (lockLate and aliveCount(team) < aliveCount(GetOpposingTeam())) then ok, why = true, "late"
	else
		local open = anyRaxOpen()
		local need = open and knob("hg_need_open", 1) or knob("hg_need", 2)
		edge, lead = M.Edge(bot, need)
		travel = teamTravel(bot, GetLaneFrontLocation(team, lane, 0))
		local left = edge - travel
		if lead >= need and left >= (open and knob("hg_min_edge_open", 15) or knob("hg_min_edge", 22)) then
			if GetLaneFrontAmount(team, lane, false) >= knob("hg_wave", 0.6) or lead >= 4 or left >= knob("hg_wave_wait", 45) then ok, why = true, "lead lasts"
			else why = "no wave" end
		elseif latched and lead >= need and edge > knob("hg_leave_before", 4) then ok, why = true, "still up"
		elseif latched and lead >= 0 and edge > -knob("hg_finish_time", 8) and finishing(bot) then ok, why = true, "finishing"
		elseif open and lead >= knob("hg_open_lead", 1) and M.Ahead(bot) then ok, why = true, "ahead, barracks down"
		elseif lead >= need then why = "lead too short"
		elseif not open and t / 60 >= knob("hg_first", 24) and GetLaneFrontAmount(team, lane, false) >= knob("hg_wave", 0.6) then
			-- Fewer than two up. One up: real teams go when they are also ahead on the scoreboard (and it works about half
			-- the time: always at the top, three times in four in the middle, one in two at the bottom). Level: about one
			-- real entry in eight is made level without the Aegis (one in fourteen at Immortal); a roll a minute.
			local minute = math.floor(t / 60)
			local roll = ((minute * 7333 + team * 911 + lane * 53) % 100) / 100
			local e1, l1 = M.Edge(bot, 1)
			if l1 >= 1 and e1 - travel >= knob("hg_min_edge", 22) and M.Ahead(bot)
			and roll < knob("hg_one_lo", 0.5) + (knob("hg_one_hi", 1.0) - knob("hg_one_lo", 0.5)) * math.min(1, (s or 0.5) / 0.77) then ok, why = true, "one up and ahead"
			elseif l1 == 0 and roll < knob("hg_level_lo", 0.05) + (knob("hg_level_hi", 0.025) - knob("hg_level_lo", 0.05)) * (s or 0.5) then ok, why = true, "level (a gamble)"
			end
		end
	end
	-- no entry without our creeps at the building (not for one already up and finishing it)
	-- (only to start an entry: one under way is ended by the 20-second rule, not by a wave that died)
	-- (not when two or more heroes up, the Aegis counting as one: a team that strong dives without a wave. S6, script
	-- 2.7: Dire were up 2-5 heroes for long spells of 36-55 min, twice with the Aegis; every entry was refused "no
	-- creeps at it" because the defenders cleared each wave before it reached the tower, and the game ran 59 minutes.
	-- The Aegis alone with even numbers still waits for a wave: O1 on 1.7, such entries took nothing.)
	local up = aliveCount(team) - aliveCount(GetOpposingTeam()) + (M.TeamHasAegis(bot) and 1 or 0)
	local strong = up >= knob("hg_creeps_skip_up", 2)
	if ok and not latched and why ~= "still up" and why ~= "finishing" and not strong and knob("hg_creeps", 1) == 1 and GetLaneFrontAmount(team, lane, false) >= knob("hg_amount", 0.7)
	and not creepsAtTarget(team, lane) then ok, why = false, "no creeps at it" end
	-- the lane the team is up: the first one allowed with the wave at their base, kept until it is no longer allowed
	if ok and upLatch[team] == nil and GetLaneFrontAmount(team, lane, false) >= knob("hg_amount", 0.7) then
		upLatch[team] = lane
	elseif not ok and latched then upLatch[team], st.since = nil, nil end
	-- the entry's clock starts when the first of the team is actually on their high ground
	if upLatch[team] == lane and st.since == nil and (knob("hg_creeps", 1) ~= 1 or strong or creepsAtTarget(team, lane)) then
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if m ~= nil and m:IsAlive() and M.OnTheirHighGround(m) then st.since, st.standing = t, standingNow break end
		end
	end
	local last = c and c.ok
	upCache[key] = { at = t, ok = ok, why = why, lead = lead, edge = edge, travel = travel }
	-- for the replay reader: each time the answer for a lane the wave has reached changes
	if last ~= ok and GetLaneFrontAmount(team, lane, false) >= knob("hg_amount", 0.7) then
		note(bot, "KLH " .. (LANE_NAME[lane] or "?") .. (ok and " go: " or " no: ") .. why .. ", lead " .. lead .. ", lasts " .. math.floor(edge) .. "s, there in " .. math.floor(travel) .. "s",
			ok and M.PING.hg_go or M.PING.hg_no, math.max(0, math.min(5, lead)) * 100 + math.max(0, math.min(99, edge)))
	end
	return ok, why, lead, edge, travel
end
-- Is this bot standing on their high ground?
function M.OnTheirHighGround(bot)
	local anc = GetAncient(GetOpposingTeam())
	return anc ~= nil and GetUnitToUnitDistance(bot, anc) < knob("hg_zone", 4400)
end

-- Which lane a team with the numbers takes. Real winners take the outermost standing tower nearest the fight in
-- more than half of all conversions; the bots took the lane pushed furthest, which late in a game is the lane with
-- nothing left but high ground. So: with the right to go up (M.MayGoUp) and a barracks of theirs already down,
-- that lane, to finish; otherwise the nearest lane the team may take: one with a tier-1 or tier-2 tower standing
-- (the distance is to that tower), or one it may go up (the distance is to its creep wave). Nil when there is
-- neither: no outer tower anywhere and no right to go up.
function M.PickLane(bot, s)
	if knob("lane_pick", 1) ~= 1 then return nil end
	local team = bot:GetTeam()
	local cx, cy, n = 0, 0, 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then
			local l = m:GetLocation()
			cx, cy, n = cx + l.x, cy + l.y, n + 1
		end
	end
	if n == 0 then return nil end
	cx, cy = cx / n, cy / n
	local best, bestD, why = nil, 1e9, nil
	for _, lane in ipairs({ LANE_MID, LANE_TOP, LANE_BOT }) do
		local tw = outerTower(lane)
		local loc, kind = nil, nil
		if tw ~= nil then loc, kind = tw:GetLocation(), "outer tower"
		elseif M.MayGoUp(bot, lane, s) then
			loc, kind = GetLaneFrontLocation(team, lane, 0), "high ground"
			if raxOpen(lane) then return lane, "open barracks" end
		end
		if loc ~= nil then
			local dx, dy = loc.x - cx, loc.y - cy
			local d = math.sqrt(dx * dx + dy * dy)
			if d < bestD then best, bestD, why = lane, d, kind end
		end
	end
	return best, why
end

function M.Closing(bot)
	if knob("closing", 1) ~= 1 then return nil end
	local team, t = bot:GetTeam(), DotaTime()
	if closeAt[team] ~= nil and math.abs(t - closeAt[team]) < 2 then
		if closeHeld[team] then return nil end
		return closeLane[team]
	end
	closeAt[team] = t
	local mine, theirs = aliveCount(team), aliveCount(GetOpposingTeam())
	local minute = t / 60
	-- only those gone for a while yet count; once a close-out is under way, anyone still dead does
	local gone = missingFor(GetOpposingTeam(), closeLane[team] ~= nil and 0 or knob("close_min_dead", 18))
	local lead = gone - (5 - mine)
	local go = false
	if mine >= 3 and minute >= knob("close_from", 8) then
		if lead >= 3 then go = true
		elseif lead >= 2 and minute >= knob("close_two_from", 15) then go = true
		elseif lead >= 1 and minute >= knob("close_one_from", 28) and (M.Ahead(bot) or M.TeamHasAegis(bot)) then go = true
		elseif theirs == 0 and gone >= 4 then go = true end
	end
	-- Real teams do not drop the push the moment the head count evens out: the first building falls 26 to 51 seconds
	-- after the last death, later than the edge lasts. A close-out under way is held until the team is outnumbered
	-- or the usual time for it has passed since the last of them died (the real 75th percentile, by minute band).
	if not go and closeLane[team] ~= nil and knob("close_hold", 1) == 1 and mine >= theirs and mine >= 3 then
		local last = -1e9
		for _, pid in pairs(GetTeamPlayers(GetOpposingTeam())) do
			if diedAt[pid] ~= nil and diedAt[pid] > last then last = diedAt[pid] end
		end
		local hold = minute < 20 and knob("close_hold_10", 105) or minute < 30 and knob("close_hold_20", 65) or minute < 40 and knob("close_hold_30", 50) or knob("close_hold_40", 60)
		if t - last < hold then go = true end
	end
	if not go then closeLane[team], closeHeld[team], closeStart[team] = nil, nil, nil return nil end
	if closeStart[team] == nil then
		-- a new close-out: how many of the far ones teleport to it (one in half of them, a second in one of ten)
		closeStart[team] = { at = t, tp = (RandomFloat(0, 1) < knob("close_tp_one", 0.5) and 1 or 0) + (RandomFloat(0, 1) < knob("close_tp_two", 0.1) and 1 or 0), used = 0 }
	end
	local okS, sk = pcall(M.Skill, bot)
	sk = (okS and type(sk) == "number") and sk or 0.5
	local hg = knob("highground", 1) == 1
	-- The lane is picked when the chance opens and kept while it is still one the team may take: when its last outer
	-- tower falls and the team has no right to go on up, it turns to another lane instead of walking in.
	local cl = closeLane[team]
	if cl ~= nil and hg and outerTower(cl) == nil then
		local okU, may = pcall(M.MayGoUp, bot, cl, sk)
		if okU and not may then cl = nil end
	end
	if cl == nil then
		local okP, lane, why = pcall(M.PickLane, bot, sk)
		if okP and lane ~= nil then
			cl = lane
			note(bot, "KLC " .. (LANE_NAME[lane] or "?") .. ": " .. tostring(why) .. ", lead " .. lead, M.PING.close_lane, lane * 100 + math.max(0, math.min(5, lead)))
		elseif not hg or knob("lane_pick", 1) ~= 1 then
			local best, bestA = LANE_MID, -1                -- the older rule: the lane pushed furthest
			for _, lane2 in ipairs({ LANE_MID, LANE_TOP, LANE_BOT }) do
				local a = GetLaneFrontAmount(team, lane2, false)
				if a > bestA + 0.05 then best, bestA = lane2, a end
			end
			cl = best
		end
	end
	closeLane[team] = cl
	if cl == nil then closeHeld[team] = true return nil end       -- nothing the team may take: no close-out (Roshan, farm, the map)
	closeHeld[team] = nil
	return cl
end

-- Grouping up to finish. A team that is clearly ahead late in the game, with the Aegis or a way into their base
-- (a tier-3 or a barracks of theirs down), takes buildings together, four or five at once: real barracks fall with
-- 3 to 4 attackers near, and real teams are four or more together a fifth of the time after minute 30. Before
-- this rule each bot kept the lane the base script had given it (bot.laneToPush) or did its own thing on the
-- solo_share roll, and an Immortal team 12k ahead spent eight minutes on three lanes at once.
-- Returns the lane, or nil. Not while that lane is high ground the team may not go up (then it is the map or Roshan).
local groupAt, groupLane, lastGroup = {}, {}, {}
-- a lane of theirs with both outer towers down: their high ground is in reach there
local function t2Open()
	local tw = laneTables()
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local ids = tw[l] or {}
		if ids[2] ~= nil and not standing(GetTower(GetOpposingTeam(), ids[1])) and not standing(GetTower(GetOpposingTeam(), ids[2])) then return true end
	end
	return false
end
local function t3Down()
	local tw = laneTables()
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local id = (tw[l] or {})[3]
		if id ~= nil and not standing(GetTower(GetOpposingTeam(), id)) then return true end
	end
	return false
end
function M.GroupLane(bot)
	if knob("group", 1) ~= 1 then return nil end
	local team, t = bot:GetTeam(), DotaTime()
	if groupAt[team] ~= nil and t - groupAt[team] < 2 and t >= groupAt[team] then return groupLane[team] end
	groupAt[team] = t
	groupLane[team] = nil
	local function off() lastGroup[team] = nil return nil end
	-- (O1, 6000 on 1.7: the Aegis holder went in alone at 29:07 and died, and a team 9-14k ahead took nothing for ten
	-- minutes because there was no T3 down to group on. Now the Aegis groups the team at any minute, and from
	-- group_ahead_from a team ahead takes its next outer tower or T3 together, with its own creep wave there.)
	local aegis = M.TeamHasAegis(bot) and knob("group_aegis", 1) == 1
	if t < 60 * knob("group_from", 30) and not aegis and t < 60 * knob("group_ahead_from", 24) then return off() end
	if aliveCount(team) < math.max(knob("group_min", 4), aliveCount(GetOpposingTeam())) then return off() end
	-- their Ancient open (both base towers down): everyone on it, by mid, whoever is "ahead"
	if knob("end_open", 1) == 1 and t4sDown() and standing(GetAncient(GetOpposingTeam())) then
		if lastGroup[team] ~= LANE_MID then note(bot, "KLG group mid: the Ancient", M.PING.group, LANE_MID) end
		lastGroup[team], groupLane[team] = LANE_MID, LANE_MID
		return LANE_MID
	end
	if not (aegis or M.Ahead(bot)) then return off() end
	local wayIn = aegis or anyRaxOpen() or (knob("group_t3", 1) == 1 and t3Down() and t >= 60 * knob("group_from", 30))
	local early = not wayIn and knob("group_ahead", 1) == 1
	if not wayIn and not early then return off() end
	local okS, sk = pcall(M.Skill, bot)
	sk = (okS and type(sk) == "number") and sk or 0.5
	local okP, lane = pcall(M.PickLane, bot, sk)
	if not okP or lane == nil then lane = M.TeamLane(bot) end
	if lane == nil then return off() end
	if early and GetLaneFrontAmount(team, lane, false) < knob("group_wave", 0.5) then return off() end   -- with our wave there
	if outerTower(lane) == nil and GetLaneFrontAmount(team, lane, false) >= knob("hg_amount", 0.7) then
		local okU, may, why = pcall(M.MayGoUp, bot, lane, sk)
		-- (the team gathers for the siege while its wave is on the way: "no creeps at it" does not call it off)
		if not (okU and (may or why == "no creeps at it")) then return off() end
	end
	if lastGroup[team] ~= lane then note(bot, "KLG group " .. (LANE_NAME[lane] or "?"), M.PING.group, lane) end
	lastGroup[team] = lane
	groupLane[team] = lane
	return lane
end

-- The lane the team groups on, for this bot: with plans on, only when it follows the siege plan.
function M.Group(bot)
	if knob("plans", 1) == 1 then
		pcall(M.PlanThink, bot)
		local p = M.PlanOf(bot)
		if p == nil or p.goal ~= "siege" then return nil end
		if not M.PlanMember(bot, "siege") then return nil end
		return p.lane
	end
	return M.GroupLane(bot)
end

-- The end. After minute 30 with three or more of them dead (for a while yet), a bot inside their base goes for the
-- Ancient: the base towers first while they stand, then the Ancient itself, instead of the next barracks (the base
-- script ranks barracks first). Real fights won on their high ground at 30-40 end at the Ancient 61% of the time,
-- 80% after 40:00. Returns the building to hit, or nil (FunLib/aba_push.lua's PushThink asks, see setup.py).
local endNoted = {}
function M.EndTarget(bot)
	if knob("end_target", 1) ~= 1 or not bot:IsAlive() then return nil end
	local t = DotaTime()
	if t < 60 * knob("end_from", 30) then return nil end
	local anc = GetAncient(GetOpposingTeam())
	if not standing(anc) or GetUnitToUnitDistance(bot, anc) > knob("end_range", 3600) then return nil end
	local open = knob("end_open", 1) == 1 and t4sDown() and aliveCount(bot:GetTeam()) >= aliveCount(GetOpposingTeam())
	if not open and missingFor(GetOpposingTeam(), knob("end_min_dead", 12)) < knob("end_dead", 3) then return nil end
	if aliveCount(bot:GetTeam()) < 2 then return nil end
	-- The game's own rules, which every player knows: the base towers can be hit once a tier-3 tower of theirs is
	-- down, the Ancient once both base towers are. (M1 37:47: "end: ancient" with every T3 and T4 standing; the
	-- engine's IsInvulnerable is not to be trusted for this, so it is only an extra check.)
	local best, bestD, t4up = nil, 1e9, 0
	local open = knob("end_rules", 1) ~= 1 or t3Down()
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
		local tw = id ~= nil and GetTower(GetOpposingTeam(), id) or nil
		if standing(tw) then
			t4up = t4up + 1
			if open and not tw:IsInvulnerable() then
				local dd = GetUnitToUnitDistance(bot, tw)
				if dd < bestD then best, bestD = tw, dd end
			end
		end
	end
	-- (O2: a T4 fell to heroes alone at 40:48 while the barracks stood until 43.) A base tower is the target only with
	-- our creeps at it, or once the other one is down; otherwise the base script's order (barracks first) stands.
	-- (only while a barracks of theirs still stands: with all six down, megacreeps die at the T4s and the condition
	-- held almost never; P2 took 18 minutes from the last T4 to the Ancient)
	if best ~= nil and best ~= anc and knob("end_t4_creeps", 1) == 1 and t4up >= 2 and anyRaxStanding() and not M.CreepsNear(best) then best = nil end
	if best == nil and (t4up == 0 or knob("end_rules", 1) ~= 1) and not anc:IsInvulnerable() then best = anc end
	if best ~= nil and (endNoted[bot:GetTeam()] == nil or t - endNoted[bot:GetTeam()] > 60) then
		endNoted[bot:GetTeam()] = t
		note(bot, "KLA end: " .. (best == anc and "ancient" or "base tower") .. ", " .. (5 - aliveCount(GetOpposingTeam())) .. " of theirs dead", M.PING.end_target, (best == anc and 100 or 0) + 5 - aliveCount(GetOpposingTeam()))
	end
	return best
end

-- Who answers a close-out. From minute 20 the whole team. Before that a tower is taken by whoever is near it:
-- at most three, those within reach of it (real towers at 10-20 fall with 4 or more attackers near one time in
-- eight). A wipe or four of them dead is everyone's at any minute.
function M.CloseMember(bot, lane)
	local t = DotaTime() / 60
	if t >= knob("close_team_from", 20) or knob("close_few", 1) ~= 1 then return true end
	if aliveCount(GetOpposingTeam()) <= 1 then return true end
	local tw = outerTower(lane)
	local loc = tw ~= nil and tw:GetLocation() or GetLaneFrontLocation(bot:GetTeam(), lane, 0)
	local mine = GetUnitToLocationDistance(bot, loc)
	if mine > knob("close_near", 3500) then return false end
	local nearer = 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m ~= bot and m:IsAlive() and GetUnitToLocationDistance(m, loc) < mine then nearer = nearer + 1 end
	end
	return nearer < knob("close_few_n", 3)
end

-- Getting there: a team that wins a fight at its own base does not walk the length of the map while the dead
-- respawn. It teleports to its building nearest the lane front (Open Hyper AI's own rule only does so from far off
-- the lane). Returns where to teleport, or nil. Once a minute per bot at most.
function M.CloseTP(bot, pick)
	if knob("close_tp", 1) ~= 1 or not bot:IsAlive() then return nil end
	local lane = M.Closing(bot)
	if lane == nil then return nil end
	local t = DotaTime()
	if bot.kuroCloseTP ~= nil and t - bot.kuroCloseTP < 60 then return nil end
	if bot:GetHealth() < 0.5 * bot:GetMaxHealth() then return nil end
	if bot:HasModifier("modifier_teleporting") or bot:IsRooted() or bot:IsChanneling() then return nil end
	if bot:WasRecentlyDamagedByAnyHero(3) then return nil end
	local foes = bot:GetNearbyHeroes(1300, true, BOT_MODE_NONE)
	if foes ~= nil and #foes > 0 then return nil end
	local front = GetLaneFrontLocation(bot:GetTeam(), lane, 0)
	if GetUnitToLocationDistance(bot, front) < knob("close_tp_min", 4500) then return nil end
	local loc = nil
	if type(pick) == "function" then
		local okP, v = pcall(pick, lane)
		if okP and v ~= nil then loc = v end
	end
	if loc == nil then loc = front end
	-- not worth it unless it lands a good deal nearer the front than the bot already is
	if GetUnitToLocationDistance(bot, loc) < knob("close_tp_gain", 3000) then return nil end
	-- Not a team move: real winners teleport 0.4 to 0.6 heroes per won fight, two or more one time in ten. Each
	-- close-out has its number (see M.Closing); the first far bots to ask get them. close_tp_team = 1: everyone, as before.
	if knob("close_tp_team", 0) ~= 1 then
		local cs = closeStart[bot:GetTeam()]
		if cs == nil or cs.used >= cs.tp then return nil end
		local okM, member = pcall(M.CloseMember, bot, lane)
		if okM and member == false then return nil end
		cs.used = cs.used + 1
	end
	bot.kuroCloseTP = t
	return loc
end

-- The enemy high ground. Walking up it level is how a team hands the game back: the defenders have the hill, the
-- towers and short walks from the fountain. Without a real edge (numbers, the Aegis, a clear lead) a team stays
-- off it and takes Roshan, the outer towers and the map instead. Very late, the rule lapses so every game ends.
function M.HoldOffHighGround(bot, lane, s)
	if knob("highground", 1) ~= 1 then return false end
	local t = DotaTime() / 60
	if t < knob("hg_from", 12) then return false end
	if GetLaneFrontAmount(bot:GetTeam(), lane, false) < knob("hg_amount", 0.7) then return false end
	if M.Misread(bot, s) == "over" then return false end                  -- the classic bad call: "we can go high ground"
	local ok = M.MayGoUp(bot, lane, s)
	return not ok
end

function M.TeamHasAegis(bot)
	for i = 1, 5 do
		local mate = GetTeamMember(i)
		if mate ~= nil and mate:IsAlive() and mate:FindItemSlot("item_aegis") >= 0 then return true end
	end
	return false
end

-- Roshan. Real teams take him about minute 37 at Herald, 33 at Archon, 28 at Immortal, as often level on heroes as
-- after a pick, and then use the Aegis: a building follows within three minutes in most games.
-- Two parts. The call: one bot judges that he can be taken now and the team goes (each bot used to decide alone
-- every tick, so they arrived one at a time and left one at a time). The latch: once three of them are hitting
-- him nobody healthy leaves until he is dead, a fight starts at the pit, or more enemies than allies turn up;
-- only the one he is hitting steps out when low. While the latch holds nothing else outranks him: not a push on
-- the hero they just killed at the pit, not the close-out rule.
local rosh = {}
local function roshRec(bot)
	local r = rosh[bot:GetTeam()]
	if r == nil then
		r = { checkAt = -1000 }
		rosh[bot:GetTeam()] = r
	end
	return r
end
local function roshanOf(m)
	local tg = m:GetAttackTarget()
	if tg ~= nil and not tg:IsNull() and tg:IsAlive() and string.find(tg:GetUnitName(), "roshan", 1, true) then return tg end
	return nil
end
local function roshanDead()
	local killed = GetRoshanKillTime()
	return killed ~= nil and killed > 0 and DotaTime() - killed < 11 * 60 + 5
end
-- Where Roshan is now, as every player knows it: the pit he sits in by day and the one he sits in by night (7.41: by
-- day the Dire-side pit, at night the Radiant-side one; FunLib J.GetCurrentRoshanLocation). Where the team last
-- saw him being hit wins over that.
local PIT_DAY, PIT_NIGHT = nil, nil
local function pitLoc(r)
	if r ~= nil and r.loc ~= nil and r.hitAt ~= nil and DotaTime() - r.hitAt < 30 then return r.loc end
	-- (review 15, F19a replay: the day pit is the top-left one, and he stays there until 15:00; this had them swapped)
	if PIT_DAY == nil then PIT_DAY, PIT_NIGHT = Vector(-2984, 2349, 1092), Vector(2980, -2816, 1107) end
	local t = DotaTime()
	if t < 900 or t % 600 < 300 then return PIT_DAY end
	return PIT_NIGHT
end
local function isSupport(m)
	local okP, pos = pcall(M.Position, m)
	return okP and pos ~= nil and pos >= 4
end
-- seconds for a hero to walk there
local function eta(m, loc)
	local sp = 330
	local okS, v = pcall(m.GetCurrentMovementSpeed, m)
	if okS and type(v) == "number" and v > 100 then sp = v end
	return GetUnitToLocationDistance(m, loc) / sp
end
-- Healthy enough to answer a call (a support needs more: Roshan hits whoever is in front, and a support is the one
-- who dies to him).
local function answers(m)
	if m == nil or not m:IsAlive() then return false end
	local hp = m:GetHealth() / math.max(1, m:GetMaxHealth())
	return hp >= (isSupport(m) and knob("rosh_go_hp_sup", 0.55) or knob("rosh_go_hp", 0.45))
end
-- ... and, with plans on, follows the team's Roshan plan
local function follows(m)
	if not answers(m) then return false end
	if knob("plans", 1) ~= 1 then return true end
	local p = M.PlanOf(m)
	if p == nil or p.goal ~= "roshan" then return true end      -- (a call without a plan: everyone, as before)
	return M.PlanMember(m, "roshan")
end
M.RoshanPit = function() return pitLoc(nil) end
-- The team's Roshan state, looked at twice a second: { call = until when, latch = since when, loc }.
function M.RoshanState(bot)
	local r, t = roshRec(bot), DotaTime()
	if t - r.checkAt < 0.5 and t >= r.checkAt then return r end
	r.checkAt = t
	if knob("roshan", 1) ~= 1 then r.call, r.latch = nil, nil return r end
	-- who is hitting him: an ally counts for a few seconds after its last swing (attack targets flicker while a
	-- hero casts, moves round him or is bashed, so a count at one instant missed most of the hitters)
	-- Spells count too (N1, 6000: four heroes damaged him in the same five seconds, two of them with spells, and no
	-- latch started): Roshan, seen by someone near him, says which of them hurt him in the last few seconds.
	r.hit = r.hit or {}
	local hitting, unit = 0, nil
	local seen = nil
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then
			local u = roshanOf(m)
			if u ~= nil then unit, seen, r.hit[i] = u, u, t end
		end
	end
	if seen == nil and knob("rosh_by_damage", 1) == 1 then
		local pit = pitLoc(r)
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if seen == nil and m ~= nil and m:IsAlive() and GetUnitToLocationDistance(m, pit) < knob("rosh_pit", 1300) + 300 then
				for _, c in pairs(m:GetNearbyNeutralCreeps(1600) or {}) do
					if c ~= nil and not c:IsNull() and c:IsAlive() and string.find(c:GetUnitName(), "roshan", 1, true) then seen = c break end
				end
			end
		end
	end
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then
			if seen ~= nil and knob("rosh_by_damage", 1) == 1 and seen:WasRecentlyDamagedByHero(m, knob("rosh_hit_mem", 3)) then
				r.hit[i] = math.max(r.hit[i] or -1000, t - 0.01)
				unit = seen
			end
			if r.hit[i] ~= nil and t - r.hit[i] <= knob("rosh_hit_mem", 3) then hitting = hitting + 1 end
		else
			r.hit[i] = nil
		end
	end
	if unit ~= nil then r.loc, r.hitAt = unit:GetLocation(), t end
	r.hitting = hitting
	local function stop(why)
		if r.latch ~= nil then note(bot, "KLR end " .. why .. " after " .. math.floor(t - r.latch) .. "s", M.PING.rosh_end, t - r.latch) end
		local wasOn = r.latch ~= nil
		r.latch, r.call = nil, nil
		-- no new call straight after one that broke; an attempt that was driven off is not tried again for five minutes
		r.restAt = t + ((wasOn and why ~= "dead") and knob("rosh_retry", 300) or knob("rosh_rest", 20))
	end
	if roshanDead() then
		if r.latch ~= nil or r.call ~= nil then stop("dead") r.restAt = nil end
		return r
	end
	if r.call ~= nil and t > r.call and r.latch == nil then                -- called, and it never got going
		r.call = nil
		-- a call nobody could act on is not repeated every minute: the second in a row buys a long pause
		r.lapsed = (r.lapsed or 0) + 1
		-- (L1, 935 on 2.9: three lapsed calls at 37, 38 and 42 min, each pulling the team off a won map; Roshan was
		-- never killed and the game ran 54 minutes. A lapse now costs a real pause, and the third ends the calls for
		-- eight minutes, unless the person on the team calls him.)
		r.restAt = t + (r.lapsed >= 3 and knob("rosh_giveup", 480) or r.lapsed >= 2 and knob("rosh_backoff", 150) or knob("rosh_lapse_rest", 90))
		note(bot, "KLR call lapsed (" .. r.lapsed .. ")", M.PING.rosh_lapsed, r.lapsed)
	end
	-- the latch: three hitting, or two hitting with two more healthy ones on their way to him (the call brought them)
	local coming = 0
	if r.latch == nil and hitting >= 2 and hitting < knob("rosh_latch_n", 3) then
		local loc = r.loc or pitLoc(r)
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if m ~= nil and (r.hit[i] == nil or t - r.hit[i] > knob("rosh_hit_mem", 3)) and follows(m)
				and (r.call ~= nil or GetUnitToLocationDistance(m, loc) < knob("rosh_pit", 1300))
				and eta(m, loc) <= knob("rosh_coming_s", 20) then coming = coming + 1 end
		end
	end
	if r.latch == nil and (hitting >= knob("rosh_latch_n", 3) or (hitting >= knob("rosh_latch_two", 2) and coming >= knob("rosh_latch_coming", 2))) then
		r.latch, r.lapsed = t, 0
		note(bot, "KLR start " .. hitting .. " hitting" .. (coming > 0 and (" " .. coming .. " coming") or "") .. ", alive " .. aliveCount(bot:GetTeam()) .. "v" .. aliveCount(GetOpposingTeam()),
			M.PING.rosh_start, hitting * 100 + aliveCount(bot:GetTeam()) * 10 + aliveCount(GetOpposingTeam()))
	end
	if r.latch ~= nil and r.loc ~= nil then
		-- who is there, on both sides (their heroes only when someone on the team can see them)
		local mates, foes, fought = 0, 0, false
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if m ~= nil and m:IsAlive() and GetUnitToLocationDistance(m, r.loc) < knob("rosh_pit", 1300) then
				mates = mates + 1
				if m:WasRecentlyDamagedByAnyHero(2) then fought = true end
			end
		end
		for _, u in pairs(GetUnitList(UNIT_LIST_ENEMY_HEROES)) do
			if u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() and GetUnitToLocationDistance(u, r.loc) < knob("rosh_foe_range", 1600) then foes = foes + 1 end
		end
		if foes > mates then stop("outnumbered " .. mates .. "v" .. foes)
		elseif fought and foes >= 2 then stop("fight at the pit " .. mates .. "v" .. foes)
		elseif mates < 2 then stop("only " .. mates .. " left")
		elseif t - (r.hitAt or r.latch) > knob("rosh_idle", 6) then stop("nobody hitting")
		elseif t - r.latch > knob("rosh_max", 100) then stop("too long") end
	end
	return r
end
-- This bot is on the team's Roshan right now: a latch, or a call it is healthy enough to answer. Our own loops
-- (farm, stacks, ganks) and the other modes give way to it.
function M.RoshanBusy(bot)
	if knob("roshan", 1) ~= 1 or not bot:IsAlive() then return false end
	local r = M.RoshanState(bot)
	if r.latch ~= nil then return bot:GetHealth() > knob("rosh_tank_hp", 0.4) * bot:GetMaxHealth() end
	if r.call ~= nil and knob("rosh_call_pull", 1) == 1 then return follows(bot) end
	return false
end
-- Roshan is hitting this bot (someone on the team sees whom he is attacking)
local function tankingOf(bot)
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then
			local u = roshanOf(m)
			if u ~= nil and u:GetAttackTarget() == bot then return true end
		end
	end
	return false
end
-- Steps out of Roshan: the one he is hitting when low (a support sooner), anyone very low.
function M.RoshanStepOut(bot)
	if not bot:IsAlive() then return false end
	local hp = bot:GetHealth() / math.max(1, bot:GetMaxHealth())
	local sup = isSupport(bot)
	if hp < (sup and knob("rosh_min_hp_sup", 0.3) or knob("rosh_min_hp", 0.2)) then return true end
	return hp < (sup and knob("rosh_tank_hp_sup", 0.6) or knob("rosh_tank_hp", 0.4)) and tankingOf(bot)
end


-- Team plans (knob plans 1). One plan at a time per team: Roshan, a tower taken together (after a pick, or for tempo
-- at 20-30), or a siege after minute 30 (M.Group's conditions). One bot, the team's caller, makes the calls; each bot
-- decides once per plan whether it follows (better and more team-minded bots nearly always do; at the bottom about
-- half to two thirds, never near none: Will wants low ranks coherent, their mistakes in execution, not chaos), and
-- low-rank followers sometimes drift off. What each plan makes a bot do is the same as the rule it replaced (the
-- Roshan call and latch, the team-lane push, the group). plans 0 = those rules as they were, every bot answering.
local plans, planNo = {}, 0
local GOAL_CODE = { roshan = 1, push = 2, tempo = 3, siege = 4, gank = 5, smoke = 6, defend = 7 }
local function persona(bot)
	if knob("persona", 1) ~= 1 then return nil end
	local ok, p = pcall(M.Persona, bot)
	if ok and type(p) == "table" then return p end
	return nil
end
-- the team's caller: the most team-minded of the better players alive (a support first among equals)
local ownerAt, ownerIs = {}, {}
function M.PlanOwner(bot)
	local team, t = bot:GetTeam(), DotaTime()
	if ownerAt[team] ~= nil and t - ownerAt[team] < 1 and t >= ownerAt[team] and ownerIs[team] ~= nil and ownerIs[team]:IsAlive() then return ownerIs[team] end
	ownerAt[team] = t
	local best, bestV = nil, -1
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() and m:IsHero() then
			local okS, sk = pcall(M.Skill, m)
			local p = persona(m)
			local v = ((okS and type(sk) == "number") and sk or 0.5) * (0.5 + (p and p.team or 0.5))
			if isSupport(m) then v = v + knob("plan_owner_sup", 0.1) end
			v = v + 0.001 * i
			if v > bestV then best, bestV = m, v end
		end
	end
	ownerIs[team] = best
	return best
end
function M.PlanOf(bot)
	if knob("plans", 1) ~= 1 then return nil end
	local p = plans[bot:GetTeam()]
	if p == nil then return nil end
	if p.expires ~= nil and DotaTime() > p.expires then plans[bot:GetTeam()] = nil return nil end
	return p
end
local function planNote(bot, p)
	note(bot, "KLP " .. p.goal .. (p.lane and (" " .. (LANE_NAME[p.lane] or "?")) or "") .. ": " .. (p.why or ""), M.PING.plan, GOAL_CODE[p.goal] * 10 + (p.lane or 0))
end
local function planMake(bot, goal, lane, secs, why, silent)
	planNo = planNo + 1
	local p = { id = planNo, goal = goal, lane = lane, made = DotaTime(), expires = secs and (DotaTime() + secs) or nil, members = {}, why = why }
	plans[bot:GetTeam()] = p
	if not silent then planNote(bot, p) end
	return p
end
M.PlanMake = function(bot, goal, lane, secs, why, silent) return planMake(bot, goal, lane, secs, why, silent) end
M.PlanAnnounce = function(bot) local p = plans[bot:GetTeam()] if p ~= nil then planNote(bot, p) end end
local function planDrop(bot, why, quiet)
	local p = plans[bot:GetTeam()]
	if p == nil then return end
	plans[bot:GetTeam()] = nil
	if knob("trace", 0) == 1 and not quiet then note(bot, "KLP drop " .. p.goal .. ": " .. why, nil, nil) end
end
-- (for kuro/gank.lua: a pick-off is the team's plan while it runs)
M.PlanDrop = function(bot, goal, why, quiet)
	local p = plans[bot:GetTeam()]
	if p ~= nil and (goal == nil or p.goal == goal) then planDrop(bot, why or "over", quiet) end
end
-- Does this bot follow the team's current plan? Decided once per plan (and, for the low ranks, a chance a minute
-- of drifting off it).
function M.PlanMember(bot, goal)
	local p = M.PlanOf(bot)
	if p == nil or (goal ~= nil and p.goal ~= goal) then return false end
	local pid = bot:GetPlayerID()
	local okS, sk = pcall(M.Skill, bot)
	sk = (okS and type(sk) == "number") and sk or 0.5
	local m = p.members[pid]
	if m == nil then
		local per = persona(bot)
		-- (a pick-off is a short walk with whoever is there: more answer it, at every rank)
		local quick = p.goal == "gank" or p.goal == "smoke"
		local lo, hi = knob("plan_join_lo", 0.55), knob("plan_join_hi", 0.95)
		if quick then lo, hi = knob("plan_join_gank_lo", 0.75), knob("plan_join_gank_hi", 0.95) end
		-- a siege is the five of them on one lane: fewer go than for a short call (O2: the leading team was four
		-- together 44% of 30-40 and 57% after 40, real 22-23%)
		if p.goal == "siege" then lo, hi = knob("plan_join_siege_lo", 0.55), knob("plan_join_siege_hi", 0.8) end
		local chance = lo + (hi - lo) * sk + ((per and per.team or 0.5) - 0.5) * knob("plan_join_team", 0.4)
		chance = math.max(knob("plan_join_min", 0.35), math.min(1, chance))
		-- A smurf core answers what decides the game (a siege, Roshan, a defence of the base or one he is near) and
		-- the calls on his doorstep; the rest of the time he farms and the team plays its own game.
		local okF, f = pcall(M.Smurf, bot)
		if okF and type(f) == "number" and f > 0 and (p.goal == "siege" or p.goal == "roshan") then
			chance = chance + (1 - chance) * knob("smurf_big_join", 0.7) * f        -- the fights that decide it: he is there
		elseif okF and type(f) == "number" and f > 0 then
			local where = p.loc
			if where == nil and p.lane ~= nil then where = GetLaneFrontLocation(bot:GetTeam(), p.lane, 0) end
			local d = where ~= nil and GetUnitToLocationDistance(bot, where) or 1e9
			local near = d < knob("smurf_join_near", 3000)
			if p.goal == "defend" then
				local anc = GetAncient(bot:GetTeam())
				local base = where ~= nil and anc ~= nil and GetUnitToLocationDistance(anc, where) < knob("smurf_def_base", 4500)
				if not (near or base or M.Behind(bot)) and d > knob("smurf_def_far", 5000) then chance = chance * (1 - knob("smurf_def_skip", 0.7) * f) end
			elseif not near then
				chance = chance * (1 - knob("smurf_skip", 0.85) * f)
			end
		end
		m = { on = RandomFloat(0, 1) < chance, at = DotaTime() }
		p.members[pid] = m
	end
	if m.on and DotaTime() - m.at >= 60 then
		m.at = DotaTime()
		if RandomFloat(0, 1) < (1 - sk) * knob("plan_drift", 0.08) then m.on = false end
	end
	return m.on
end
-- The tower a team should take together right now, from the caller's view: (lane, kind) or nil.
local function pushWanted(bot, s)
	local t = DotaTime() / 60
	if t < knob("objective_from", 10) then return nil end
	local numbers = aliveCount(bot:GetTeam()) - aliveCount(GetOpposingTeam())
	local aegis = M.TeamHasAegis(bot)
	if aegis then numbers = numbers + 1 end
	local lead = numbers + (M.Ahead(bot) and 1 or 0)
	local need = knob("objective_lead", 2)
	if t > knob("one_lo", 20) + (knob("one_hi", 14) - knob("one_lo", 20)) * s then need = 1 end
	local late = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * s
	if t > late + knob("late_all", 14) then need = 0 end
	if aegis and knob("aegis_push", 1) == 1 then need = math.min(need, 1) end
	-- a team behind on the board goes together only with two up (O2: Radiant's push plans had a median of one hero
	-- and lasted 12 s)
	local least = knob("obj_team_numbers", 1)
	if M.Behind(bot) then least = math.max(least, knob("obj_team_behind", 2)) end
	if lead >= need and knob("obj_team", 1) == 1 and numbers >= least then return M.ObjLane(bot), "push" end
	if knob("tempo", 1) == 1 and t >= knob("tempo_from", 20) and (t < knob("tempo_until", 30) or (t < knob("tempo_late_until", 50) and not t3Down())) and numbers >= 0
	and aliveCount(bot:GetTeam()) >= 4 then
		local m = math.floor(t)
		if ((m * 2909 + bot:GetTeam() * 61 + 5) % 100) / 100 < slope("tempo", 0, 0.3, s) and outerTower(M.ObjLane(bot)) ~= nil then return M.ObjLane(bot), "tempo" end
	end
	return nil
end
-- A building of ours that two or more of theirs (in sight) are at, with no fewer of us alive than of them there:
-- (lane, location, how many), or nil. Towers, barracks and the Ancient; the most threatened one.
local DEF_IDS = nil
local function threatened(bot)
	if DEF_IDS == nil then
		DEF_IDS = {}
		for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
			local tw = laneTables()[l] or {}
			for k = 1, 3 do if tw[k] ~= nil then DEF_IDS[#DEF_IDS + 1] = { l, tw[k], k == 3 } end end
		end
	end
	local team = bot:GetTeam()
	local foes = {}
	for _, u in pairs(GetUnitList(UNIT_LIST_ENEMY_HEROES)) do
		if u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() then foes[#foes + 1] = u end
	end
	if #foes < knob("def_min", 2) then return nil end
	local best, bestN, bestLane = nil, 0, nil
	local function look(u, lane)
		if not standing(u) then return end
		local n = 0
		for _, f in ipairs(foes) do
			if GetUnitToUnitDistance(f, u) < knob("def_range", 1600) then n = n + 1 end
		end
		if n > bestN then best, bestN, bestLane = u, n, lane end
	end
	local inBase = {}
	for _, e in ipairs(DEF_IDS) do
		local u = GetTower(team, e[2])
		look(u, e[1])
		if e[3] and u ~= nil and best == u then inBase[u] = true end
	end
	local _, rx = laneTables()
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		for _, id in pairs(rx[l] or {}) do
			local u = GetBarracks(team, id)
			look(u, l)
			if u ~= nil and best == u then inBase[u] = true end
		end
	end
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
		if id ~= nil then
			local u = GetTower(team, id)
			look(u, LANE_MID)
			if u ~= nil and best == u then inBase[u] = true end
		end
	end
	local anc = GetAncient(team)
	look(anc, LANE_MID)
	if anc ~= nil and best == anc then inBase[anc] = true end
	if best == nil or bestN < knob("def_min", 2) then return nil end
	-- (an outer tower is given up to more of them than there are of us; the base is not: W1, three alive walked out
	-- of a base five of theirs were in, because "outnumbered" meant "no defence" and the next objective was a tower)
	if aliveCount(team) < bestN and not (inBase[best] and knob("def_base_always", 1) == 1) then return nil end
	return bestLane, best:GetLocation(), bestN
end


-- The team's objective (knob objective 1): what every action is weighed against. One per team, set every 2 s,
-- kept at least obj_hold seconds unless a defence, the Aegis or Roshan's death changes it:
--   defend <lane>      two or more of theirs at one of our buildings
--   highground <lane>  the Aegis, or a barracks lane open while not behind
--   roshan             from the rank's Roshan minute, not behind on heroes, Roshan up, no Aegis
--   farm               behind on the board with no numbers lead: farm our half, defend, wait for a pick
--   tower <lane>       otherwise: the next building (M.PickLane)
local objs, objThreat = {}, {}
local OBJ_CODE = { tower = 11, highground = 12, roshan = 13, defend = 14, farm = 15 }
function M.Objective(bot)
	if knob("objective", 1) ~= 1 then return nil end
	local team, t = bot:GetTeam(), DotaTime()
	local o = objs[team]
	if o ~= nil and t - o.at < 2 and t >= o.at then return o end
	if t < 60 * knob("obj_from", 10) then return nil end
	local okS, s = pcall(M.Skill, bot)
	s = (okS and type(s) == "number") and s or 0.5
	s = M.CallSkill(bot, s)                -- the team's objective is the team's, whoever works it out
	local kind, lane, loc, why
	local dl, dloc = threatened(bot)
	-- a defence is called once they have stayed at the building obj_def_wait s (heroes walking past a tower are not
	-- a siege: Q3, 1500, flipped defend / tower 48 times)
	if dl ~= nil then
		o = objs[team]
		objThreat[team] = objThreat[team] or t
		if t - objThreat[team] < knob("obj_def_wait", 4) and not (o ~= nil and o.kind == "defend") then dl = nil end
	else
		objThreat[team] = nil
	end
	o = objs[team]
	local aegis = M.TeamHasAegis(bot)
	local mine, theirs = aliveCount(team), aliveCount(GetOpposingTeam())
	local behind = M.Behind(bot)
	if dl ~= nil and knob("defend", 1) == 1 then
		kind, lane, loc, why = "defend", dl, dloc, "they are at our building"
	elseif knob("end_open", 1) == 1 and t4sDown() and mine >= theirs - 1 and standing(GetAncient(GetOpposingTeam())) then
		kind, lane, loc, why = "highground", LANE_MID, GetAncient(GetOpposingTeam()):GetLocation(), "the Ancient: both base towers are down"
	elseif aegis or (anyRaxOpen() and not behind and mine >= theirs) then
		local okP, pl = pcall(M.PickLane, bot, s)
		lane = (okP and pl) or M.TeamLane(bot)
		kind, loc, why = "highground", GetLaneFrontLocation(team, lane, 0), aegis and "the Aegis" or "a barracks is down"
	elseif not roshanDead() and t >= 60 * math.max(knob("roshan_from", 18), slope("roshan_start", 31, 26, s)) and mine >= theirs and not behind
	and knob("roshan", 1) == 1 and not (roshRec(bot).never) and not (roshRec(bot).restAt ~= nil and t < roshRec(bot).restAt)
	and not (M.Ahead(bot) and knob("siege_before_rosh", 1) == 1 and t2Open()) then
		kind, loc, why = "roshan", pitLoc(roshRec(bot)), "Roshan is up"
	elseif behind and mine - theirs < 1 then
		kind, why = "farm", "behind: farm and wait for a pick"
	elseif mine < theirs and knob("hold_outnumbered", 1) == 1 then
		kind, why = "farm", "outnumbered: wait for the others"
	else
		local okP, pl = pcall(M.PickLane, bot, s)
		lane = (okP and pl) or M.TeamLane(bot)
		local tw = lane and outerTower(lane) or nil
		kind, loc, why = "tower", tw and tw:GetLocation() or (lane and GetLaneFrontLocation(team, lane, 0)), tw and "next tower" or "next building"
	end
	-- hysteresis: the old one is kept for a while, unless something that cannot wait came up
	-- (a defence is kept obj_def_hold s after they leave, so the team does not turn round at every step back)
	if o ~= nil and o.kind == "defend" and kind ~= "defend" and t - o.since < knob("obj_def_hold", 15) and not aegis then
		o.at = t
		return o
	end
	if o ~= nil and o.kind ~= kind and t - o.since < knob("obj_hold", 45) and kind ~= "defend" and not (kind == "highground" and aegis)
	and not (o.kind == "roshan" and roshanDead()) and not (o.kind == "defend") then
		o.at = t
		return o
	end
	-- the lane is kept too: the nearest lane to the team's centre changes as the heroes move (P2: the objective's lane
	-- went top / mid / bot every few seconds, and plans, ganks and wards followed it). A tower objective keeps its
	-- lane while that lane's outer tower stands, a high-ground one while obj_lane_hold has not run out.
	if o ~= nil and o.kind == kind and o.lane ~= nil and lane ~= nil and o.lane ~= lane and kind ~= "defend" then
		-- (a tower objective whose lane has no outer tower left, "next building", is kept like a high-ground one: Q3)
		local keep = (kind == "tower" and outerTower(o.lane) ~= nil) or ((kind == "highground" or (kind == "tower" and outerTower(lane) == nil)) and t - o.since < knob("obj_lane_hold", 90))
		if keep then
			lane = o.lane
			local tw = outerTower(lane)
			loc = (kind == "tower" and tw) and tw:GetLocation() or GetLaneFrontLocation(team, lane, 0)
		end
	end
	local changed = o == nil or o.kind ~= kind or o.lane ~= lane
	o = { kind = kind, lane = lane, loc = loc, why = why, at = t, since = (changed or o == nil) and t or o.since }
	objs[team] = o
	if changed then note(bot, "KLO " .. kind .. (lane and (" " .. (LANE_NAME[lane] or "?")) or "") .. ": " .. why, M.PING.plan, OBJ_CODE[kind] * 10 + (lane or 0)) end
	return o
end
-- The objective's lane for a team push, or the old team lane.
local function objLane(bot)
	local okO, o = pcall(M.Objective, bot)
	if okO and o ~= nil and o.lane ~= nil and (o.kind == "tower" or o.kind == "highground") then return o.lane end
	return M.TeamLane(bot)
end
M.ObjLane = objLane
-- How much this bot weighs the objective: more the better it is; a bold, unaware bot (the one that chases kills
-- into the fog) less. obj_focus_lo 0.1 .. obj_focus_hi 0.5, x (1.2 - aggr x (1 - aware)), at most 0.6.
function M.ObjFocus(bot, s)
	if knob("objective", 1) ~= 1 then return 0 end
	if s == nil then
		local okS, v = pcall(M.Skill, bot)
		s = (okS and type(v) == "number") and v or 0.5
	end
	local f = slope("obj_focus", 0.1, 0.5, s)
	if knob("persona", 1) == 1 then
		local okP, p = pcall(M.Persona, bot)
		if okP and type(p) == "table" then f = f * (1.2 - p.aggr * (1 - p.aware)) end
	end
	return math.max(0, math.min(knob("obj_focus_max", 0.6), f))
end

-- The caller looks once a second: drops a plan that has gone (with a delay that is longer for weaker callers), and
-- makes the next one. Roshan calls are made in roshan() (by the caller only, with plans on).
local planLook = {}
function M.PlanThink(bot)
	if knob("plans", 1) ~= 1 then return end
	local team, t = bot:GetTeam(), DotaTime()
	if planLook[team] ~= nil and t - planLook[team] < 1 and t >= planLook[team] then return end
	local owner = M.PlanOwner(bot)
	if owner == nil or owner ~= bot then return end
	planLook[team] = t
	local okS, s = pcall(M.Skill, bot)
	s = (okS and type(s) == "number") and s or 0.5
	s = M.CallSkill(bot, s)                -- a smurf caller: the plan still has to suit the four who carry it out
	local p = M.PlanOf(bot)
	local r = roshRec(bot)
	-- a siege (the old group rule) holds while its conditions do
	local okG, glane = pcall(M.GroupLane, bot)
	if not okG then glane = nil end
	if p ~= nil and p.goal == "roshan" then
		if r.call == nil and r.latch == nil then planDrop(bot, "roshan over") end
		return
	end
	-- kuro/gank.lua ends those (but the Aegis does not wait for one: S2, 6200, a gank at 28:02 kept the team that had
	-- just taken the Aegis from ever making its siege)
	if p ~= nil and (p.goal == "gank" or p.goal == "smoke") and not (M.TeamHasAegis(bot) and knob("plan_aegis_first", 1) == 1) then return end
	-- defending: they are at one of our buildings; it comes before a push of our own (not before Roshan or a siege)
	if knob("defend", 1) == 1 and t >= 60 * knob("def_from", 12) then
		local dl, dloc, dn = threatened(bot)
		if p ~= nil and p.goal == "defend" then
			if dl ~= nil then p.loc, p.badSince = dloc, nil return end
			p.badSince = p.badSince or t
			if t - p.badSince > knob("plan_hold", 3) + (1 - s) * knob("plan_react", 8) then planDrop(bot, "they left") end
			return
		end
		if dl ~= nil and (p == nil or p.goal == "push" or p.goal == "tempo") and r.call == nil and r.latch == nil then
			local pl = planMake(bot, "defend", dl, knob("def_time", 60), dn .. " of theirs at our building")
			pl.loc = dloc
			return
		end
	end
	if r.call ~= nil or r.latch ~= nil then return end
	-- A siege is an event, not a state: it lasts plan_siege_time (with the Aegis, while the Aegis is held), and the
	-- next one waits plan_siege_gap (150 s at the bottom to 105 at the top).
	if glane ~= nil then
		local aegis = M.TeamHasAegis(bot) or (knob("end_open", 1) == 1 and t4sDown())   -- (no spacing at the Ancient either)
		if p ~= nil and p.goal == "siege" then
			p.lane, p.badSince = glane, nil
			return
		end
		local nextAt = planLook[team .. "siege"]
		if aegis or nextAt == nil or t >= nextAt then
			local secs = (not aegis) and knob("plan_siege_time", 75) or nil
			planMake(bot, "siege", glane, secs, (aegis and "aegis, " or "") .. "group " .. (LANE_NAME[glane] or "?"))
			planLook[team .. "siege"] = t + (secs or 0) + slope("plan_siege_gap", 150, 105, s)
			return
		end
	elseif p ~= nil and p.goal == "siege" then
		-- held a few seconds (longer for a weaker caller) before it is called off (P2: sieges lasted 3 s)
		p.badSince = p.badSince or t
		if t - p.badSince > knob("plan_hold", 3) + (1 - s) * knob("plan_react", 8) + knob("plan_siege_hold", 8) then planDrop(bot, "group over") p = nil
		else return end
	end
	if p ~= nil and p.goal == "siege" then return end
	local lane, kind = pushWanted(bot, s)
	if p ~= nil then
		if lane == p.lane and kind ~= nil then p.badSince = nil return end
		-- follow-through: a tempo plan runs its time and a push plan at least plan_push_min s, while the team is not
		-- outnumbered and its tower still stands (S2: tempo plans were dropped after 20 s, when the minute's roll
		-- changed, and no T2 fell from 25 to 53)
		if (p.goal == "tempo" or p.goal == "push") and p.lane ~= nil and outerTower(p.lane) ~= nil and knob("plan_follow", 1) == 1
		and aliveCount(team) >= aliveCount(GetOpposingTeam()) and (p.goal == "tempo" or t - p.made < knob("plan_push_min", 45)) then return end
		-- a plan is given the time to get there (the third-nearest's walk) before it can be dropped
		if p.lane ~= nil and p.walkUntil == nil then p.walkUntil = p.made + teamTravel(bot, GetLaneFrontLocation(team, p.lane, 0)) end
		if p.walkUntil ~= nil and t < p.walkUntil and knob("plan_walk_hold", 1) == 1 then return end
		p.badSince = p.badSince or t
		if t - p.badSince > knob("plan_hold", 3) + (1 - s) * knob("plan_react", 8) then planDrop(bot, "no longer on") end
		return
	end
	if lane == nil then planLook[team .. "wait"] = nil return end
	if planLook[team .. "wait"] ~= nil and t < planLook[team .. "wait"] then return end
	-- not every chance becomes a plan: the caller sees it, or not (the old per-minute "together" roll)
	if kind == "push" and RandomFloat(0, 1) >= slope("obj_team", 0.5, 0.95, s) then planLook[team .. "wait"] = t + 60 return end
	planMake(bot, kind, lane, kind == "tempo" and knob("plan_tempo_time", 75) or knob("plan_push_time", 120), kind == "push" and "after a pick" or "tempo")
end

local function roshan(bot, d, s)
	local t = DotaTime()
	if knob("roshan", 1) ~= 1 or not bot:IsAlive() then return d end
	local r = M.RoshanState(bot)
	local hp = bot:GetHealth() / math.max(1, bot:GetMaxHealth())
	if r.latch ~= nil then
		-- he is being killed: stay. Only the one he is hitting backs off when low (a support sooner: someone else
		-- takes the hits), and anyone very low.
		if M.RoshanStepOut(bot) then return math.min(d, knob("rosh_other", 0.3)) end
		return math.max(d, knob("rosh_latch_want", 0.95))
	end
	-- when a team of this rank starts thinking about him at all
	-- (earliest real attempts: minute 31 at Herald to 26 at Immortal; 22 only in pro games)
	local from = math.max(knob("roshan_from", 18), slope("roshan_start", 31, 26, s))
	if (t < 60 * from and not (r.human and r.call ~= nil)) or roshanDead() or M.TeamHasAegis(bot) then return d end
	local want = math.max(slope("roshan", 0.4, 0.84, s), knob("rosh_call_want", 0.78))
	if r.call ~= nil then
		-- called: everyone healthy goes, whatever they see from where they stand
		if not follows(bot) then return d end
		return math.max(d, want, knob("rosh_called_want", 0.86))
	end
	-- For the replay: why no call was made (the team's most recent reason, said at most once a minute).
	-- (O2: Dire's caller never called in 44 minutes with five chances; nobody could tell why.)
	local function wait(why)
		r.why = why
		if knob("trace", 0) == 1 and (r.whyAt == nil or t - r.whyAt >= knob("rosh_why_every", 60)) then
			r.whyAt = t
			note(bot, "KLR wait: " .. why, nil, nil)
		end
		return d
	end
	if r.restAt ~= nil and t < r.restAt then return wait("resting after the last try") end
	do
		local okO, o = pcall(M.Objective, bot)
		if okO and o ~= nil and o.kind == "defend" then return wait("defending") end
	end
	-- with plans on, any healthy bot that follows the team's current plan (or any bot, with none on) may call it;
	-- the planner still holds one plan. Not in the middle of a pick-off or a defence.
	if knob("plans", 1) == 1 then
		local pl = M.PlanOf(bot)
		if pl ~= nil and (pl.goal == "gank" or pl.goal == "smoke" or pl.goal == "defend") then return wait("a " .. pl.goal .. " is on") end
		if knob("rosh_any_member", 1) ~= 1 then
			if M.PlanOwner(bot) ~= bot then return d end
		elseif pl ~= nil and not M.PlanMember(bot) then return d end
	end
	-- some teams never take him: about half the Herald games have no Roshan at all, one in ten at Immortal
	if r.never == nil then
		-- (not on a team with a human on it: Will's 935 game, his four bots never took him with a 54-38 lead)
		local human = false
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if m ~= nil and not m:IsBot() then human = true end
		end
		r.never = not (human and knob("rosh_never_human", 0) ~= 1) and RandomFloat(0, 1) < slope("rosh_never", 0.4, 0.15, s)
		if r.never then note(bot, "KLR never: this team will not take him (rolled at skill " .. math.floor(100 * s + 0.5) / 100 .. ")", nil, nil) end
	end
	if r.never then return wait("never (team roll)") end
	local mine, theirs = aliveCount(bot:GetTeam()), aliveCount(GetOpposingTeam())
	local mis = M.Misread(bot, s)
	if mis == "under" then return wait("misread under") end                -- "not now", when it was there
	if mine < (mis == "over" and 3 or 4) then return wait("only " .. mine .. " alive") end
	if hp < 0.55 then return d end                                       -- (this bot's own health: another may call)
	local lead = mine - theirs
	if mis == "over" then lead = lead + 1 end                            -- a bad call: starts it without the numbers
	-- after a pick at any time from then on; level on heroes a little later (half of real Roshans are taken level)
	if not (lead >= knob("roshan_lead", 1) or (lead >= 0 and t > 60 * math.max(knob("roshan_level_from", 22), from + knob("roshan_level_wait", 0)))) then return wait("behind on heroes, " .. mine .. "v" .. theirs) end
	local foes = bot:GetNearbyHeroes(1400, true, BOT_MODE_NONE)
	if mis ~= "over" and foes ~= nil and #foes > 0 then return d end     -- (this bot sees one of them: another may call)
	-- the call lasts long enough for the team to get there: the third-nearest healthy ally's walk, plus a little
	local pit, ts = pitLoc(r), {}
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if answers(m) then ts[#ts + 1] = eta(m, pit) end         -- (who follows is decided as each one hears it)
	end
	table.sort(ts)
	local third = ts[math.min(3, math.max(1, #ts))] or 0
	r.call = t + math.max(knob("rosh_call", 40), math.min(knob("rosh_call_max", 75), third + knob("rosh_call_slack", 15)))
	note(bot, "KLR call alive " .. mine .. "v" .. theirs .. (mis == "over" and " (misread)" or ""), M.PING.rosh_call, (mis == "over" and 100 or 0) + mine * 10 + theirs)
	M.Call(bot, "roshan", pit)
	if knob("plans", 1) == 1 then
		local pl = planMake(bot, "roshan", nil, (r.call - t) + knob("rosh_max", 100) + 10, "alive " .. mine .. "v" .. theirs)
		pl.members[bot:GetPlayerID()] = { on = true, at = t }          -- the caller goes
	end
	return math.max(d, want, knob("rosh_called_want", 0.86))
end

-- Objectives: with a clear numbers lead after the laning stage, a better team goes for a tower instead of drifting.
local function objective(kind, bot, d, s)
	local lane = PUSH_LANE[kind]
	if lane == nil or DotaTime() < 60 * knob("objective_from", 10) or not bot:IsAlive() then return d end
	if bot:GetHealth() < 0.5 * bot:GetMaxHealth() then return d end
	local okR, rs = pcall(M.RoshanState, bot)
	if okR and type(rs) == "table" and (rs.latch ~= nil or rs.call ~= nil) then return d end   -- the team is on Roshan: no push call now
	-- a team plan to take a tower together (M.PlanThink): its followers take the plan's lane, and no other
	if knob("plans", 1) == 1 then
		pcall(M.PlanThink, bot)
		local pl = M.PlanOf(bot)
		if pl ~= nil and (pl.goal == "push" or pl.goal == "tempo") and M.PlanMember(bot) then
			if lane ~= pl.lane then return d end
			local want = slope("objective", 0.76, 0.86, s)
			local late0 = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * s
			if DotaTime() / 60 > late0 then want = math.max(want, knob("late_want", 0.8)) end
			if M.TeamHasAegis(bot) and knob("aegis_push", 1) == 1 then want = math.max(want, knob("aegis_want", 0.88)) end
			if want > d then
				M.Call(bot, "push " .. LANE_WORD[kind] .. ", together", GetLaneFrontLocation(bot:GetTeam(), lane, 0))
				return want
			end
			return d
		end
	end
	local lead = aliveCount(bot:GetTeam()) - aliveCount(GetOpposingTeam())
	local aegis = M.TeamHasAegis(bot)
	-- with plans on, the Aegis is the siege plan's (the team goes together); on its own no bot pushes on it
	if aegis and knob("plans", 1) == 1 and knob("group_aegis", 1) == 1 then aegis = false end
	if aegis then lead = lead + 1 end                                     -- a second life is worth a hero
	local numbers = lead                                                  -- (heroes and the Aegis only)
	if M.Ahead(bot) then lead = lead + 1 end                              -- so is a clear lead on the scoreboard
	local mis, p = M.Misread(bot, s), M.Persona(bot)
	if mis == "under" then return d end                                   -- hangs back from a push that was on
	if mis == "over" then lead = lead + 1 end                             -- goes without the numbers
	-- doing its own thing instead of answering the call: a minute at a time, more for the less team-minded
	local minuteNow = math.floor(DotaTime() / 60)
	if not aegis and knob("persona", 1) == 1 and ((minuteNow * 4409 + bot:GetPlayerID() * 6113 + 11) % 100) / 100 < (1 - p.team) * knob("solo_share", 0.3) then return d end
	-- Early in the mid game a team waits for two kills before it goes for a tower; later one is enough (sooner for
	-- better teams). Level teams do not group up: they split push, look for a pick or take Roshan (below). Only
	-- very late, so that no game lasts forever, does a level team walk down mid together.
	local t, need = DotaTime() / 60, knob("objective_lead", 2)
	if t > knob("one_lo", 20) + (knob("one_hi", 14) - knob("one_lo", 20)) * s then need = 1 end
	local late = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * s
	if t > late + knob("late_all", 14) then need = 0 end
	-- The Aegis is for now: the team that holds it goes for a building with the heroes it has (real teams are on
	-- the enemy high ground within three minutes of two Roshans in three).
	if aegis and knob("aegis_push", 1) == 1 then need = math.min(need, 1) end
	-- Tempo: between minutes 20 and 30 a better team, not behind on heroes, also goes for an outer tower together
	-- without a pick, a minute at a time (N1, 6000 on script 1.6: outer T1s on time, then the first T2 at 32.9
	-- against a real 23.7 and one building in 25-35; free towers need nobody of theirs near, the group rule a T3).
	-- Share of minutes tempo_lo 0 .. tempo_hi 0.3 by skill; real Immortal teams are four together 16% of 20-30.
	local tempo = false
	if lead < need then
		if knob("tempo", 1) == 1 and t >= knob("tempo_from", 20) and (t < knob("tempo_until", 30) or (t < knob("tempo_late_until", 50) and not t3Down())) and numbers >= 0
		and aliveCount(bot:GetTeam()) >= 4 then
			local m = math.floor(t)
			if ((m * 2909 + bot:GetTeam() * 61 + 5) % 100) / 100 < slope("tempo", 0, 0.3, s) and outerTower(M.TeamLane(bot)) ~= nil then tempo = true end
		end
		if not tempo then return d end
	end
	-- Before the mid game is over a tower taken on a pick is taken by whoever is near it. The carry and the mid stay
	-- on their farm unless the lane is close by or the lead is a big one (real teams have four or more heroes
	-- together 7% of the time in minutes 10-20, and four in ten towers there fall with one attacker or none near).
	if t < knob("objective_core_until", 20) and lead < knob("objective_core_lead", 3) and not aegis then
		local okPos, pos = pcall(M.Position, bot)
		if okPos and pos ~= nil and pos <= knob("objective_core_pos", 2)
		and GetUnitToLocationDistance(bot, GetLaneFrontLocation(bot:GetTeam(), lane, 0)) > knob("objective_core_range", 3500) then return d end
	end
	-- Which lane. The base script keeps each bot on the lane of its own last push (bot.laneToPush), so five bots can
	-- hold five answers and a tower is hit by whoever is there. That is low-rank play (building damage by one or two
	-- heroes away from the team, minutes 20-30: 64% at Herald, 27% at Immortal). A better team takes the building
	-- together: with a pick or the Aegis (not on the scoreboard alone: then each keeps its lane and its farm, which
	-- is how real ahead teams spend most of the time), in a minute the team's roll says so, everyone answers for the
	-- team's lane (M.TeamLane) instead.
	-- with plans on, going together is the team plan's (M.PlanThink): a follower takes the plan's lane only, the
	-- others push as before, each on its own lane, and only with the lead
	-- a smurf core does not leave his farm for a push he is not near (his team's plans still have him for a siege)
	if not aegis and knob("smurf", 1) == 1 then
		local okF, fS = pcall(M.Smurf, bot)
		if okF and type(fS) == "number" and fS > 0
		and GetUnitToLocationDistance(bot, GetLaneFrontLocation(bot:GetTeam(), lane, 0)) > knob("smurf_join_near", 3000)
		and ((minuteNow * 5113 + bot:GetPlayerID() * 3301 + 17) % 100) / 100 < knob("smurf_skip", 0.85) * fS then return d end
	end
	if knob("plans", 1) == 1 then
		if tempo then return d end
		if bot.laneToPush ~= nil and bot.laneToPush ~= lane then return d end
		if bot.laneToPush == nil and lane ~= M.TeamLane(bot) then return d end
		local want = slope("objective", 0.76, 0.86, s)
		if t > late then want = math.max(want, knob("late_want", 0.8)) end
		if aegis and knob("aegis_push", 1) == 1 then want = math.max(want, knob("aegis_want", 0.88)) end
		if want > d then return want end
		return d
	end
	local together = tempo
	if not together and knob("obj_team", 1) == 1 and numbers >= knob("obj_team_numbers", 1) then
		local m = math.floor(DotaTime() / 60)
		local roll = ((m * 3571 + bot:GetTeam() * 197 + 7) % 100) / 100        -- the team's roll, the same for all five
		together = roll < slope("obj_team", 0.5, 0.95, s)
	end
	if together then
		if lane ~= M.TeamLane(bot) then return d end
	else
		if bot.laneToPush ~= nil and bot.laneToPush ~= lane then return d end
		if bot.laneToPush == nil and lane ~= M.TeamLane(bot) then return d end   -- no agreed lane: everyone takes the same one
	end
	-- (was 0.55 at the bottom to 0.86 at the top: below the farm loop's 0.70 under about 3000 MMR, so low-rank teams
	-- with the numbers farmed instead; real towers fall on the same clock at every rank)
	local want = slope("objective", 0.76, 0.86, s)
	if t > late then want = math.max(want, knob("late_want", 0.8)) end
	if aegis and knob("aegis_push", 1) == 1 then want = math.max(want, knob("aegis_want", 0.88)) end
	if want > d then
		M.Call(bot, "push " .. LANE_WORD[kind] .. ", " .. (5 - aliveCount(GetOpposingTeam())) .. " of them are dead", GetLaneFrontLocation(bot:GetTeam(), lane, 0))
		return want
	end
	return d
end

-- A free tower: an outer tower of theirs (tier 1 or 2) with this bot's creep wave at it and no hero of theirs in
-- sight anywhere near. Real towers fall on the same clock at every rank, mostly to one or two heroes with nobody
-- defending (1.4-2.0 buildings every five minutes before 20:00 at every medal), so this does not depend on skill:
-- anyone near hits it. Returns the desire for this lane, or nil.
local function freeTower(kind, bot, d)
	local lane = PUSH_LANE[kind]
	if lane == nil or knob("free_towers", 1) ~= 1 or not bot:IsAlive() then return nil end
	local t = DotaTime()
	if t < 60 * knob("free_from", 9) then return nil end
	if bot:GetHealth() < knob("free_hp", 0.5) * bot:GetMaxHealth() then return nil end
	local tw = outerTower(lane)
	if tw == nil then return nil end
	if GetUnitToUnitDistance(bot, tw) > knob("free_range", 2600) then return nil end
	-- its wave is there: the lane front within reach of the tower
	if GetUnitToLocationDistance(tw, GetLaneFrontLocation(bot:GetTeam(), lane, 0)) > knob("free_wave", 900) then return nil end
	for _, u in pairs(GetUnitList(UNIT_LIST_ENEMY_HEROES)) do
		if u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() and GetUnitToUnitDistance(u, tw) < knob("free_clear", 2000) then return nil end
	end
	return knob("free_want", 0.76)
end
M.FreeTower = function(kind, bot, d) local ok, v = pcall(freeTower, kind, bot, d) if ok then return v end return nil end

-- Split push: with the teams even, a better offlaner (and at the top, the carry) takes a stretch to push the side
-- lane nearest to them, so the other team has to send someone. Comes in minute-long stretches, never into heroes.
local function split(kind, bot, d, s)
	local lane = PUSH_LANE[kind]
	if lane == nil or lane == LANE_MID or not bot:IsAlive() then return d end
	local t = DotaTime()
	if t < 60 * knob("split_from", 14) then return d end
	local pos = bot.assignedRole or 1
	local share
	if knob("split_by_rank", 1) == 1 then
		-- Real split pushing falls with rank and with the clock (building damage by one or two heroes away from the
		-- team: two thirds at every rank in minutes 10-20; at 20-30 64% at Herald and 27% at Immortal; 38% and 17%
		-- after that), and the carry does it at every rank.
		if pos ~= 1 and pos ~= 3 then return d end
		local m = t / 60
		if m < 20 then share = knob("split_share_10", 0.5)
		elseif m < 30 then share = slope("split_share_20", 0.6, 0.3, s)
		else share = slope("split_share_30", 0.4, 0.2, s) end
	else
		if not (pos == 3 or (pos == 1 and s >= knob("split_carry_from", 0.6))) then return d end
		share = (s - knob("split_skill", 0.2)) * knob("split_share", 0.9)
	end
	if share <= 0 then return d end
	local minute = math.floor(t / 60)
	if ((minute * 6007 + bot:GetPlayerID() * 7919 + 3) % 100) / 100 >= share then return d end
	if math.abs(aliveCount(bot:GetTeam()) - aliveCount(GetOpposingTeam())) > 1 then return d end
	if bot:GetHealth() < 0.6 * bot:GetMaxHealth() then return d end
	if GetLaneFrontAmount(bot:GetTeam(), lane, false) > knob("split_depth", 0.75) then return d end
	local foes = bot:GetNearbyHeroes(1600, true, BOT_MODE_NONE)
	if foes ~= nil and #foes > 0 then return d end
	local other = lane == LANE_TOP and LANE_BOT or LANE_TOP
	local here = GetUnitToLocationDistance(bot, GetLaneFrontLocation(bot:GetTeam(), lane, 0))
	if GetUnitToLocationDistance(bot, GetLaneFrontLocation(bot:GetTeam(), other, 0)) < here then return d end
	local want = slope("split", 0.5, 0.72, s)
	if want > d then
		M.Call(bot, "pushing " .. LANE_WORD[kind] .. ", keep them busy", GetLaneFrontLocation(bot:GetTeam(), lane, 0))
		return want
	end
	return d
end

-- Camps between waves (see the addition in mode_farm_generic.lua): from this skill up, a core with no lane creeps
-- nearby goes to the nearest jungle camp. Below it, Open Hyper AI's own early-game rule (walk to a safe lane).
function M.PreferCamps(bot)
	local s = M.Skill(bot)
	return s ~= nil and s >= knob("camps_from", 2)
end
-- Test games only (knob trace=1): once a second note which mode the bot is in, and at 10:00, 20:00 and 30:00 say the
-- shares in all chat, where the replay keeps them. Never on in a ladder game.
local MODE_NAMES = nil
local function modeName(m)
	if MODE_NAMES == nil then
		MODE_NAMES = {}
		for name, v in pairs({ laning = BOT_MODE_LANING, attack = BOT_MODE_ATTACK, roam = BOT_MODE_ROAM, retreat = BOT_MODE_RETREAT, shop = BOT_MODE_SECRET_SHOP,
			sideshop = BOT_MODE_SIDE_SHOP, pushT = BOT_MODE_PUSH_TOWER_TOP, pushM = BOT_MODE_PUSH_TOWER_MID, pushB = BOT_MODE_PUSH_TOWER_BOT,
			defT = BOT_MODE_DEFEND_TOWER_TOP, defM = BOT_MODE_DEFEND_TOWER_MID, defB = BOT_MODE_DEFEND_TOWER_BOT, assemble = BOT_MODE_ASSEMBLE,
			teamroam = BOT_MODE_TEAM_ROAM, farm = BOT_MODE_FARM, defally = BOT_MODE_DEFEND_ALLY, evasive = BOT_MODE_EVASIVE_MANEUVERS,
			roshan = BOT_MODE_ROSHAN, item = BOT_MODE_ITEM, ward = BOT_MODE_WARD, rune = BOT_MODE_RUNE, outpost = BOT_MODE_OUTPOST, none = BOT_MODE_NONE }) do
			if v ~= nil then MODE_NAMES[v] = name end
		end
	end
	return MODE_NAMES[m] or tostring(m)
end
local function say(bot, text, all)
	if knob("trace", 0) == 1 then bot:ActionImmediate_Chat(text, all) end
end
local function track(bot)
	local t = DotaTime()
	if t < 0 or not bot:IsHero() or bot:IsIllusion() then return end
	if bot.kuroTrackAt ~= nil and t - bot.kuroTrackAt < 1 then return end
	bot.kuroTrackAt = t
	bot.kuroModes = bot.kuroModes or {}
	local name = bot:IsAlive() and modeName(bot:GetActiveMode()) or "dead"
	bot.kuroModes[name] = (bot.kuroModes[name] or 0) + 1
	local window = math.floor(t / 600)
	if bot.kuroWindow == nil then bot.kuroWindow = window end
	if window ~= bot.kuroWindow and window <= 3 then
		-- only the cores speak (positions 1-3; the three richest when the position is unknown), with their biggest
		-- shares, so it fits on screen. (By net worth alone a pos 4 outranked the starving carry in M1.)
		local speak
		local okP, pos = pcall(M.Position, bot)
		if okP and pos ~= nil and knob("trace_by_pos", 1) == 1 then
			speak = pos <= 3
		else
			local richer = 0
			for i = 1, 5 do
				local mate = GetTeamMember(i)
				if mate ~= nil and mate ~= bot and mate:GetNetWorth() > bot:GetNetWorth() then richer = richer + 1 end
			end
			speak = richer < 3
		end
		if speak then
			local list, total = {}, 0
			for n, c in pairs(bot.kuroModes) do list[#list + 1] = { n, c } total = total + c end
			table.sort(list, function(x, y) return x[2] > y[2] end)
			local parts = {}
			for i = 1, math.min(6, #list) do parts[#parts + 1] = list[i][1] .. math.floor(100 * list[i][2] / math.max(1, total) + 0.5) end
			local hooks = 0
			for _, c in pairs(bot.kuroHooks or {}) do hooks = hooks + 1 end
			say(bot, "KL" .. bot.kuroWindow .. " " .. string.sub(bot:GetUnitName(), 15, 20) .. " " .. table.concat(parts, " ") .. " h" .. hooks .. " m" .. (bot.kuroMisCount or 0)
				-- last hits it has / creeps it saw become killable in reach / of those, given up by its miss roll: if "seen" is
				-- far above "lh" the timing is failing; if "seen" is low the bot was not at the wave (retreating, dead, pushed out)
				-- w: of the time in our farming loop, the share spent walking or waiting (not hitting anything)
				.. " lh" .. bot:GetLastHits() .. " s" .. (bot.kuroLHSeen or 0) .. " x" .. (bot.kuroLHSkip or 0)
				.. " w" .. math.floor(100 * (bot.kuroFarmW or 0) / math.max(1, bot.kuroFarmN or 0) + 0.5)
				-- the walking split (shares of all farm-loop time) and camps found empty / cleared, and the farm loop's
				-- share of the bot's frames (f): is it the measure, or the loop?
				.. (function()
					local fw, n = bot.kuroFarmWhy or {}, math.max(1, bot.kuroFarmN or 0)
					local pct = function(k) return math.floor(100 * (fw[k] or 0) / n + 0.5) end
					return " wl" .. pct("wl") .. " wt" .. pct("wt") .. " wc" .. pct("wc") .. " e" .. (fw.e or 0) .. " c" .. (fw.c or 0)
						.. " ga" .. (fw.ga or 0) .. " gw" .. (fw.gw or 0) .. " pa" .. (fw.pa or 0)
						.. " f" .. math.floor(100 * (bot.kuroFarmN or 0) / math.max(1, bot.kuroFrames or 0) + 0.5)
				end)(), true)
			code(bot, M.PING["lh" .. ((bot.kuroWindow + 1) * 10)], bot:GetLastHits())
			code(bot, M.PING.farm_walk, 100 * (bot.kuroFarmW or 0) / math.max(1, bot.kuroFarmN or 0))
			bot.kuroFarmW, bot.kuroFarmN, bot.kuroFarmWhy, bot.kuroFrames = 0, 0, {}, 0
		end
		bot.kuroModes = {}
		bot.kuroWindow = window
	end
end

function M.Track(bot)
	if knob("trace", 0) == 1 or knob("trace_ping", 0) == 1 then
		if bot:IsAlive() then bot.kuroFrames = (bot.kuroFrames or 0) + 1 end    -- (frames alive: the farm loop's share, f)
		if bot.kuroPingQ ~= nil then pcall(flush, bot) end
		pcall(track, bot)
	end
end

-- Orders from the person on the team (13 Dec 2026, Will: "the bots do not listen to pings or read text chat"; "I'd
-- rather mess up my play with bots doing it and it be my fault than nothing ever happen"). Every bot on the team
-- obeys, at every rank, with no roll: only a bot that is nearly dead does not.
--   chat:  "rosh" / "roshan" / "rs"                    -> Roshan, now
--          "push top|mid|bot", "go mid", "top" ...     -> all push that lane
--          "back" / "b" / "def" / "defend" / "base"    -> stop pushing, come home
--          "group" / "come" / "with me" / "follow"     -> push the lane the person is in
--   ping:  on the Roshan pit -> Roshan; a caution (alt) ping, or any ping in our base -> back; anywhere else -> push
--          the lane nearest the ping
-- A new order replaces the last. One bot answers in team chat so the person sees it was heard.
local orders, orderSeen, orderPoll = {}, {}, {}
local function humanOf(team)
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and not m:IsBot() then return m end
	end
	return nil
end
local function anyBot()
	local first = nil
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and m:IsBot() then
			if m:IsAlive() then return m end
			first = first or m
		end
	end
	return first
end
local function dist2(a, b) return math.sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2) end
local function laneNear(team, loc)
	local best, bd = nil, nil
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local okA, r = pcall(GetAmountAlongLane, l, loc)
		local d = (okA and type(r) == "table" and type(r.distance) == "number") and r.distance or nil
		if d == nil then d = dist2(GetLaneFrontLocation(team, l, 0), loc) end
		if bd == nil or d < bd then best, bd = l, d end
	end
	return best
end
function M.Order(kind, lane)
	if knob("orders", 1) ~= 1 then return false end
	local b = anyBot()
	if b == nil then return false end
	local team, t = b:GetTeam(), DotaTime()
	local say = nil
	if kind == "roshan" then
		if roshanDead() then orders[team] = { kind = "none", at = t, till = t + 5, say = "rosh is dead" } return false end
		local r = roshRec(b)
		r.never, r.restAt, r.human = false, nil, true
		r.call = t + knob("order_rosh_time", 90)
		local pl = planMake(b, "roshan", nil, knob("order_rosh_time", 90) + knob("rosh_max", 100) + 10, "the person called it")
		for i = 1, 5 do
			local m = GetTeamMember(i)
			if m ~= nil and m:IsBot() then pl.members[m:GetPlayerID()] = { on = true, at = t } end
		end
		orders[team] = { kind = "roshan", at = t, till = r.call }
		say = "ok, rosh"
	elseif kind == "push" and lane ~= nil then
		orders[team] = { kind = "push", lane = lane, at = t, till = t + knob("order_push_time", 75) }
		say = "ok, " .. (LANE_NAME[lane] or "going")
	elseif kind == "back" then
		orders[team] = { kind = "back", at = t, till = t + knob("order_back_time", 25) }
		say = "ok, back"
	else
		return false
	end
	-- (the answer is said by the next bot that thinks: the engine refuses chat from any bot but the one whose script
	-- is running, and this runs from the chat callback. T2, 13 Dec: "ActionImmediate_Chat called on an entity ...")
	orders[team].say = say
	return true
end
local ORDER_WORDS = {
	rosh = { "roshan" }, roshan = { "roshan" }, rs = { "roshan" }, ["rosh now"] = { "roshan" }, ["do rosh"] = { "roshan" }, ["go rosh"] = { "roshan" },
	back = { "back" }, b = { "back" }, def = { "back" }, defend = { "back" }, base = { "back" }, ["get back"] = { "back" }, ["fall back"] = { "back" },
	retreat = { "back" }, ["go back"] = { "back" }, ["back up"] = { "back" }, ["stop"] = { "back" },
	group = { "follow" }, come = { "follow" }, ["with me"] = { "follow" }, follow = { "follow" }, ["follow me"] = { "follow" }, ["group up"] = { "follow" },
	["come here"] = { "follow" }, help = { "follow" },
}
-- What the person typed (from kuro/report.lua's chat callback, their own team's script only).
function M.HumanChat(text)
	if type(text) ~= "string" then return false end
	local w = string.lower(text):gsub("^%s+", ""):gsub("%s+$", ""):gsub("[%.!%?]+$", "")
	local o = ORDER_WORDS[w]
	if o ~= nil and o[1] == "follow" then
		local b, h = anyBot(), nil
		if b ~= nil then h = humanOf(b:GetTeam()) end
		if b == nil or h == nil then return false end
		return M.Order("push", laneNear(b:GetTeam(), h:GetLocation()))
	end
	if o ~= nil then return M.Order(o[1]) end
	for word, lane in pairs({ top = LANE_TOP, mid = LANE_MID, bot = LANE_BOT, bottom = LANE_BOT, middle = LANE_MID }) do
		if w == word or w == "push " .. word or w == "go " .. word or w == "all " .. word or w == "group " .. word or w == word .. " push" then
			return M.Order("push", lane)
		end
	end
	return false
end
-- The person's pings, looked at three times a second by whichever bot is thinking.
local function orderPings(bot)
	local team, t = bot:GetTeam(), DotaTime()
	if orderPoll[team] ~= nil and t - orderPoll[team] < 0.3 and t >= orderPoll[team] then return end
	orderPoll[team] = t
	if knob("orders", 1) ~= 1 or knob("order_pings", 1) ~= 1 then return end
	local h = humanOf(team)
	if h == nil then return end
	local okP, pg = pcall(h.GetMostRecentPing, h)
	if not okP or type(pg) ~= "table" or pg.location == nil or type(pg.time) ~= "number" then return end
	if orderSeen[team] == nil then orderSeen[team] = pg.time return end      -- (whatever was pinged before we looked)
	if pg.time <= orderSeen[team] then return end
	orderSeen[team] = pg.time
	local loc = pg.location
	local anc = GetAncient(team)
	if dist2(loc, pitLoc(nil)) < knob("order_pit", 1500) then M.Order("roshan")
	elseif pg.normal_ping == false or (anc ~= nil and dist2(loc, anc:GetLocation()) < knob("order_base", 3500)) then M.Order("back")
	else M.Order("push", laneNear(team, loc)) end
end
-- The order in force for this bot's team, or nil.
function M.OrderOf(bot)
	pcall(orderPings, bot)
	local o = orders[bot:GetTeam()]
	if o == nil then return nil end
	if o.say ~= nil and bot:IsBot() then
		local text = o.say
		o.say = nil
		pcall(bot.ActionImmediate_Chat, bot, text, false)
		if knob("trace", 0) == 1 then note(bot, "KLU order " .. o.kind .. (o.lane and (" " .. (LANE_NAME[o.lane] or "?")) or ""), nil, nil) end
	end
	if o.kind == "none" then orders[bot:GetTeam()] = nil return nil end
	if DotaTime() > o.till or DotaTime() < o.at then orders[bot:GetTeam()] = nil return nil end
	return o
end

function M.Desire(kind, bot, d)
	if knob("trace", 0) == 1 then
		bot.kuroHooks = bot.kuroHooks or {}
		bot.kuroHooks[kind] = (bot.kuroHooks[kind] or 0) + 1
	end
	if type(d) ~= "number" then return d end
	if kind == "retreat" then
		-- Leaving a fight: a bot that misreads it stays too long (and dies) or runs from one it was winning.
		-- An outright "get out now" (1.0 and up) is always obeyed.
		local s0 = M.Skill(bot)
		if s0 == nil then return d end
		do
			local okOr, od = pcall(M.OrderOf, bot)
			local anc = GetAncient(bot:GetTeam())
			if okOr and od ~= nil and od.kind == "back" and bot:IsAlive() and anc ~= nil and d < knob("order_want", 0.92)
			and GetUnitToUnitDistance(bot, anc) > knob("order_back_dist", 4500) then return knob("order_want", 0.92) end
		end
		-- Off their high ground when the team has no right to be on it (the lead has run out, the defenders are about
		-- to be back): a team that stays is the team that loses three heroes there. A bot in an "over" misread stays.
		if d < 0.98 and knob("highground", 1) == 1 and knob("hg_leave", 1) == 1 and bot:IsAlive() and DotaTime() > 60 * knob("hg_from", 12) then
			local okZ, up = pcall(M.OnTheirHighGround, bot)
			if okZ and up and upLatch[bot:GetTeam()] == nil then
				local okM0, mis0 = pcall(M.Misread, bot, s0)
				local okU, any = pcall(function()
					return M.MayGoUp(bot, LANE_TOP, s0) or M.MayGoUp(bot, LANE_MID, s0) or M.MayGoUp(bot, LANE_BOT, s0)
				end)
				if okU and not any and not (okM0 and mis0 == "over") then d = math.max(d, knob("hg_leave_want", 0.85)) end
			end
		end
		-- Roshan is hitting a bot that should not take his hits (a support under 60%, anyone low): it walks out and
		-- someone else takes them
		if d < knob("rosh_step_want", 0.7) and bot:IsAlive() and knob("roshan", 1) == 1 then
			local okR, rs = pcall(M.RoshanState, bot)
			if okR and type(rs) == "table" and rs.latch ~= nil then
				local okO, out = pcall(M.RoshanStepOut, bot)
				if okO and out then d = knob("rosh_step_want", 0.7) end
			end
		end
		if d <= 0 or d >= 0.98 or knob("persona", 1) ~= 1 then return d end
		local okM, mis = pcall(M.Misread, bot, s0)
		if not okM then return d end
		if mis == "over" then return d * knob("over_retreat", 0.6) end
		if mis == "under" then return math.min(0.97, d * knob("under_retreat", 1.25)) end
		local okP, p = pcall(M.Persona, bot)
		if okP and type(p) == "table" then return math.min(0.97, d * (1.1 - 0.2 * p.aggr)) end      -- the bold leave later
		return d
	end
	local s = M.Skill(bot)
	if s == nil then return d end
	if kind ~= "fight" and bot:IsAlive() then
		local okOr, od = pcall(M.OrderOf, bot)
		if okOr and od ~= nil and bot:GetHealth() > knob("order_hp", 0.3) * bot:GetMaxHealth() then
			if od.kind == "push" then
				if PUSH_LANE[kind] == od.lane then return math.max(d, knob("order_want", 0.92)) end
				if d < 0.95 then return math.min(d, knob("order_other", 0.2)) end
			elseif od.kind == "back" and kind ~= "ward" then
				return math.min(d, knob("order_other", 0.2))
			end
		end
	end
	if kind ~= "fight" and bot:IsAlive() then
		-- Roshan being killed comes before everything but a fight or a retreat: the close-out rule would otherwise pull
		-- the team off him the moment a defender dies at the pit
		local okR, rs = pcall(M.RoshanState, bot)
		if okR and type(rs) == "table" and rs.latch ~= nil then
			if kind == "roshan" then
				local ok, v = pcall(roshan, bot, d, s)
				if ok and type(v) == "number" then return v end
				return d
			end
			if bot:GetHealth() > knob("rosh_tank_hp", 0.4) * bot:GetMaxHealth() then return math.min(d, knob("rosh_other", 0.3)) end
			return d
		end
		local okC, lane = pcall(M.Closing, bot)
		-- called: a bot healthy enough to answer leaves its farm, ward, roam, ganks and pushes to get there in time.
		-- A close-out (two or more of theirs dead) still wins: a won fight is turned into buildings first.
		if not (okC and lane ~= nil) and kind ~= "roshan" and okR and type(rs) == "table" and rs.call ~= nil and knob("rosh_call_pull", 1) == 1 then
			local okB, busy = pcall(M.RoshanBusy, bot)
			if okB and busy and d < 0.9 then return math.min(d, knob("rosh_call_other", 0.6)) end
		end
		local okM, member = true, true
		if okC and lane ~= nil then okM, member = pcall(M.CloseMember, bot, lane) end
		if okC and lane ~= nil and not (okM and member == false) and bot:GetHealth() > knob("close_hp", 0.35) * bot:GetMaxHealth() then
			if PUSH_LANE[kind] == lane then
				M.Call(bot, "they are down " .. (5 - aliveCount(GetOpposingTeam())) .. ", all " .. LANE_WORD[kind] .. " and end", GetLaneFrontLocation(bot:GetTeam(), lane, 0))
				return math.max(d, knob("close_want", 0.93))
			end
			return math.min(d, knob("close_other", 0.15))       -- farm, camps, wards, roaming, Roshan, other lanes: not now, however much the base script wants them
		end
	end
	-- outnumbered (after the laning stage): no pushing until the others are back. (W1: three alive against five chased
	-- them out of the base twice and died; the Ancient fell with the team ahead 59-48.)
	if PUSH_LANE[kind] and d > 0 and knob("hold_outnumbered", 1) == 1 and DotaTime() > 60 * knob("hold_from", 15)
	and aliveCount(bot:GetTeam()) < aliveCount(GetOpposingTeam()) and not M.TeamHasAegis(bot) then
		return math.min(d, knob("hold_cap", 0.15))
	end
	if PUSH_LANE[kind] and d > 0 then
		local okH, hold = pcall(M.HoldOffHighGround, bot, PUSH_LANE[kind], s)
		if okH and hold then return math.min(d, knob("hg_cap", 0.25)) end
	end
	if kind ~= "fight" and kind ~= "roshan" and bot:IsAlive() and bot:GetHealth() > knob("close_hp", 0.35) * bot:GetMaxHealth() then
		local okG, glane = pcall(M.Group, bot)
		if okG and glane ~= nil then
			if PUSH_LANE[kind] == glane then
				if d < knob("group_want", 0.84) then M.Call(bot, "group " .. LANE_WORD[kind] .. ", all of us", GetLaneFrontLocation(bot:GetTeam(), glane, 0)) end
				local gw = knob("group_want", 0.84)
				if knob("aegis_push", 1) == 1 and M.TeamHasAegis(bot) then gw = math.max(gw, knob("aegis_want", 0.88)) end
				return math.max(d, gw)
			end
			if d < 0.9 then return math.min(d, knob("group_other", 0.4)) end      -- other lanes, farm, camps, wards, roaming
		end
	end
	if d >= 0.9 and kind ~= "roshan" then return d end
	if kind == "roshan" then
		local ok, v = pcall(roshan, bot, d, s)
		if ok and type(v) == "number" then return v end
		return d
	end
	local base = PUSH_LANE[kind] and "push" or kind
	local def = DESIRE[base]
	if def == nil then return d end
	if d > 0 then
		local mult = slope(base, def[1], def[2], s)
		if knob("persona", 1) == 1 then
			local lean = LEAN[base]
			local okP, p = pcall(M.Persona, bot)
			if lean and okP and type(p) == "table" then mult = mult * (1 + (p[lean[1]] - 0.5) * 2 * lean[2] * knob("lean", 1)) end
			if base == "push" or base == "roam" then
				-- a smurf core's own pushes and roams give way to his farm (the plans, the close-out and the objective
				-- below still bring him for what matters)
				local okF, fS = pcall(M.Smurf, bot)
				if okF and type(fS) == "number" and fS > 0 then mult = mult * (1 - (base == "push" and knob("smurf_push_cut", 0.35) or knob("smurf_roam_cut", 0.5)) * fS) end
			end
			if base == "fight" and DotaTime() > 60 * knob("smurf_fight_from", 16) then
				-- and once he has items, a fight his team is in is his to win (SM3: his team lost 4-on-5 all game)
				local okF, fS = pcall(M.Smurf, bot)
				if okF and type(fS) == "number" and fS > 0 then mult = mult * (1 + knob("smurf_fight_gain", 0.3) * fS) end
			end
			if base == "fight" or base == "roam" then
				local okM, mis = pcall(M.Misread, bot, s)
				if okM and mis == "over" then mult = mult * knob("over_fight", 1.35) end
				if okM and mis == "under" then mult = mult * knob("under_fight", 0.55) end
			end
		end
		d = math.min(0.89, d * mult)
	end
	if PUSH_LANE[kind] and knob("objectives", 1) == 1 then
		local ok, v = pcall(objective, kind, bot, d, s)
		if ok and type(v) == "number" then d = v end
	end
	if PUSH_LANE[kind] and knob("split", 1) == 1 then
		local ok, v = pcall(split, kind, bot, d, s)
		if ok and type(v) == "number" then d = v end
	end
	if PUSH_LANE[kind] then
		local v = M.FreeTower(kind, bot, d)
		if type(v) == "number" and v > d then d = v end
	end
	-- Weighed against the team's objective: pushes on other lanes count for less, and so does a fight that is a
	-- chase into the fog or far from the objective (fights at it, and anything urgent, are untouched).
	if knob("objective", 1) == 1 and d > 0 and d < 0.9 and (PUSH_LANE[kind] or kind == "fight") then
		local okO, o = pcall(M.Objective, bot)
		if okO and o ~= nil then
			local f = M.ObjFocus(bot, s)
			if PUSH_LANE[kind] and o.lane ~= nil and (o.kind == "tower" or o.kind == "highground") and PUSH_LANE[kind] ~= o.lane then
				d = d * (1 - knob("obj_push_cut", 0.5) * f)
			elseif kind == "fight" then
				local tg = bot:GetTarget()
				local chase = tg ~= nil and not tg:IsNull() and tg:IsHero() and not tg:CanBeSeen()
				local far = o.loc ~= nil and GetUnitToLocationDistance(bot, o.loc) > knob("obj_far", 4500)
				if chase or far then d = d * (1 - f) end
			end
		end
	end
	return d
end

-- When laning ends (seconds on the game clock): lane_end_lo .. lane_end_hi, in minutes. Not set = Open Hyper AI's own rule
-- (10 minutes, or up to 14 while a bot is under 8000 net worth).
function M.LaneEnd(bot)
	local s = M.Skill(bot)
	if s == nil or knob("lane_end_lo", nil) == nil then return nil end
	return 60 * slope("lane_end", 14, 10, s)
end

-- Defending a lane (Open Hyper AI's mode_defend_tower_*): a smurf core far from the lane leaves an outer tower to his
-- team (a tier-1 nearly always, a tier-2 often) and keeps farming; the high ground, the base and anything the base
-- script calls urgent (0.9 and up) he answers like everyone else. Not a smurf: unchanged.
function M.SmurfDefend(bot, lane, d)
	if type(d) ~= "number" or d <= 0 or d >= 0.9 then return d end
	local okF, f = pcall(M.Smurf, bot)
	if not okF or type(f) ~= "number" or f <= 0 or not bot:IsAlive() then return d end
	local ids = (laneTables()[lane]) or {}
	local tier, at = nil, nil
	for k = 1, 3 do
		local tw = ids[k] ~= nil and GetTower(bot:GetTeam(), ids[k]) or nil
		if standing(tw) then tier, at = k, tw break end
	end
	if tier == nil or tier >= 3 then return d end
	if GetUnitToUnitDistance(bot, at) < knob("smurf_def_far", 5000) then return d end
	-- a team that is behind needs him at its tier-2s
	if tier == 2 and M.Behind(bot) then return d end
	local cut = tier == 1 and knob("smurf_def_t1", 0.8) or knob("smurf_def_t2", 0.5)
	return d * (1 - cut * f)
end

-- Lapses: the share of the time a bot uses no spell or item at all, in short stretches.
function M.Lapse(bot)
	local s = M.Skill(bot)
	if s == nil then return false end
	local share = slope("lapse", 0.07, 0.012, s)                            -- never zero: everybody fumbles a spell sometimes
	if share <= 0 then return false end
	local t = DotaTime()
	if bot.kuroLapseUntil and t < bot.kuroLapseUntil then return true end
	if bot.kuroLapseRoll == nil or t >= bot.kuroLapseRoll then
		bot.kuroLapseRoll = t + 3.0
		if RandomFloat(0, 1) < 0.5 then
			bot.kuroLapseUntil = t + math.min(3.0, 6.0 * share)
			return true
		end
	end
	return false
end

return M
