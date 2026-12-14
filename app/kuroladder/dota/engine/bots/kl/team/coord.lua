-- KuroLadder engine, team brain: what the rating does to a team's coordination. Three things, and only these:
--   * how good a call is: the caller's skill, but never more than kl_call_over above the team's mean rating (a smurf
--     can call the shots; the four who carry them out are still who they are; SM1/SM2), and the caller's own picture
--     of the map (its World view, which the rating already thins out) and its own misreads;
--   * how many follow it: a chance per bot and plan, higher the better and the more team-minded the bot, never near
--     none (Will: low ranks coherent, their mistakes in execution, not chaos); low-rank followers drift off;
--   * how fast they follow it: a delay before a bot acts on a call (hearing it, looking at the map, deciding).
-- Everything is seeded per bot (Rating.Roll / Rating.Noise / U.rand), never math.random, so a game replays the same.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}
local max, min, floor = math.max, math.min, math.floor

local function S() return U.skill() end
M.knob = U.knob
function M.slope(name, lo, hi, s)
	local a = U.knob(name .. "_lo", lo)
	return a + (U.knob(name .. "_hi", hi) - a) * s
end

-- ------------------------------------------------------------------------------------------------ who is who
function M.MMR(unit)
	local K = S()
	if K and K.MMR then
		local ok, v = pcall(K.MMR, unit)
		if ok and type(v) == "number" then return v end
	end
	local C = U.Customize
	local t = C and C.KuroSkill
	if type(t) ~= "table" then return nil end
	local v = t[unit:GetUnitName()]
	if v == nil then v = t[unit:GetTeam() == TEAM_RADIANT and "radiant" or "dire"] end
	return tonumber(v)
end
-- rating alone, 0..1 (what team-mates know from the lobby)
function M.Rated(unit)
	local m = M.MMR(unit)
	if m == nil then return nil end
	return U.clamp(m / 6000, 0, 1)
end
-- rating with form and tilt (0.5 when the lineup has none)
function M.Skill(unit)
	if Rating.IsPerfect() then return 1 end
	local s = Rating.Skill(unit)
	if type(s) == "number" then return s end
	return M.Rated(unit) or 0.5
end
function M.Persona(unit)
	if Rating.IsPerfect() then return { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5, form = 0 } end
	return Rating.Persona(unit)
end
function M.Pos(unit)
	local K = S()
	if K and K.Position then
		local ok, p = pcall(K.Position, unit)
		if ok and p ~= nil then return p end
	end
	local r = tonumber(unit.assignedRole)
	if r ~= nil and r >= 1 and r <= 5 then return floor(r) end
	for i = 1, 5 do if GetTeamMember(i) == unit then return i end end
	return 1
end
function M.IsSupport(unit) return M.Pos(unit) >= 4 end

-- the team's mean rating (from the lobby)
function M.TeamSkill()
	local sum, n = 0, 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() then
			local v = M.Rated(m)
			if v ~= nil then sum, n = sum + v, n + 1 end
		end
	end
	if n == 0 then return nil end
	return sum / n
end
-- the skill a team's call is made with (SM1/SM2: a 6200 mid with four 935s is a 1990 team)
function M.CallSkill(s)
	if Rating.IsPerfect() then return 1 end
	if U.knob("smurf", 1) ~= 1 then return s end
	local ts = M.TeamSkill()
	if ts == nil then return s end
	return min(s, ts + U.knob("smurf_call_over", 0.15))
end

-- Smurf: how far a core is above the rest of its team, 0 (no more than smurf_from above the others' mean) .. 1
-- (smurf_from + smurf_span or more). Such a player in a weak game farms the map and takes the space the game gives
-- him, and joins his team only for what decides the game (SM1/SM2: a 6200 mid with four 935s ended with 184-194
-- last hits at 47-57 minutes; a real one has 400+). Supports are never smurfs here. From the lobby ratings only.
function M.Smurf(unit)
	if U.knob("smurf", 1) ~= 1 or Rating.IsPerfect() then return 0 end
	local t = DotaTime()
	if unit.klSmurfAt ~= nil and t - unit.klSmurfAt < 5 and t >= unit.klSmurfAt then return unit.klSmurf end
	unit.klSmurfAt, unit.klSmurf = t, 0
	local me = M.Rated(unit)
	if me == nil then return 0 end
	local sum, n = 0, 0
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and m ~= unit then
			local v = M.Rated(m)
			if v ~= nil then sum, n = sum + v, n + 1 end
		end
	end
	if n == 0 then return 0 end
	local f = (me - sum / n - U.knob("smurf_from", 0.15)) / max(0.01, U.knob("smurf_span", 0.35))
	if f <= 0 or M.Pos(unit) > 3 then return 0 end
	unit.klSmurf = min(1, f)
	return unit.klSmurf
end

-- ------------------------------------------------------------------------------------------------ the caller
-- The team's caller: the most team-minded of the better players alive (a support first among equals). Bots only:
-- the person on the team gives orders (orders.lua), he is not asked to call.
local callerAt, callerIs = {}, {}
function M.Caller(team)
	local t = DotaTime()
	local c = callerIs[team]
	if callerAt[team] ~= nil and t - callerAt[team] < 1 and t >= callerAt[team] and c ~= nil and c:IsAlive() then return c end
	callerAt[team] = t
	local best, bestV = nil, -1
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and m:IsAlive() and m:IsBot() then
			local p = M.Persona(m)
			local v = M.Skill(m) * (0.5 + (p.team or 0.5))
			if M.IsSupport(m) then v = v + U.knob("plan_owner_sup", 0.1) end
			v = v + 0.001 * i
			if v > bestV then best, bestV = m, v end
		end
	end
	callerIs[team] = best
	return best
end
function M.Reset() callerAt, callerIs = {}, {} end

-- ------------------------------------------------------------------------------------------------ following a call
-- Does this bot follow this plan? Decided once per plan and bot (and, for the low ranks, a chance a minute of
-- drifting off it). kind: the plan's goal; where: its place (for the smurf rule).
function M.Joins(unit, plan)
	if plan.all then return true end                                   -- the person's order: everyone, no roll
	local pid = unit:GetPlayerID()
	plan.members = plan.members or {}
	local m = plan.members[pid]
	local t = DotaTime()
	if m == nil then
		local s = M.Skill(unit)
		local per = M.Persona(unit)
		local quick = plan.goal == "gank" or plan.goal == "smoke"
		local lo, hi = U.knob("plan_join_lo", 0.55), U.knob("plan_join_hi", 0.95)
		-- (a pick-off is a short walk with whoever is there: more answer it, at every rank)
		if quick then lo, hi = U.knob("plan_join_gank_lo", 0.75), U.knob("plan_join_gank_hi", 0.95) end
		-- (a siege is the five of them on one lane: fewer go than for a short call. O2: the leading team was four
		-- together 44% of 30-40 and 57% after 40, real 22-23%)
		-- (review 15: after 25:00 F19a's biggest group averaged 1.5 to 3.5 heroes and 9 of 31 Radiant deaths had no ally
		-- within 1500. A siege and Roshan are what end a game: most of the team goes, at every rank.)
		if plan.goal == "siege" then lo, hi = U.knob("plan_join_siege_lo", 0.75), U.knob("plan_join_siege_hi", 0.92) end
		if plan.goal == "roshan" then lo, hi = U.knob("plan_join_rosh_lo", 0.75), U.knob("plan_join_rosh_hi", 0.95) end
		local chance = lo + (hi - lo) * s + ((per.team or 0.5) - 0.5) * U.knob("plan_join_team", 0.4)
		chance = max(U.knob("plan_join_min", 0.35), min(1, chance))
		-- A defence of the base and a close-out are everyone's (W1: three walked out of a base five of theirs were in)
		if plan.goal == "base" or plan.goal == "closeout" then chance = 1 end
		-- A smurf core answers what decides the game (a siege, Roshan, a defence of the base or one he is near) and
		-- the calls on his doorstep; the rest of the time he farms and the team plays its own game.
		local f = M.Smurf(unit)
		if f > 0 and chance < 1 then
			if plan.goal == "siege" or plan.goal == "roshan" or plan.goal == "highground" then
				chance = chance + (1 - chance) * U.knob("smurf_big_join", 0.7) * f
			else
				local d = plan.loc ~= nil and GetUnitToLocationDistance(unit, plan.loc) or 1e9
				local near = d < U.knob("smurf_join_near", 3000)
				if plan.goal == "defend" then
					local anc = GetAncient(unit:GetTeam())
					local base = plan.loc ~= nil and anc ~= nil and GetUnitToLocationDistance(anc, plan.loc) < U.knob("smurf_def_base", 4500)
					if not (near or base or plan.behind) and d > U.knob("smurf_def_far", 5000) then chance = chance * (1 - U.knob("smurf_def_skip", 0.7) * f) end
				elseif not near then
					chance = chance * (1 - U.knob("smurf_skip", 0.85) * f)
				end
			end
		end
		if plan.leader == pid then chance = 1 end
		m = { on = U.rand(unit) < chance, at = t, chance = chance }
		plan.members[pid] = m
	end
	if m.on and t - m.at >= 60 and not (plan.goal == "base" or plan.goal == "closeout") then
		m.at = t
		if U.rand(unit) < (1 - M.Skill(unit)) * U.knob("plan_drift", 0.08) then m.on = false end
	end
	return m.on
end

-- Seconds before this bot acts on a call: hearing it (chat or a ping), a look at the map, deciding. 0.3 s at the
-- top to 3 s at the bottom (knobs call_hear_lo/_hi), more for the unaware, plus the bot's reaction time; held per
-- call so one bot is not early on one look and late on the next.
function M.HearDelay(unit, key)
	if Rating.IsPerfect() then return 0 end
	local s = M.Skill(unit)
	local per = M.Persona(unit)
	local P = Rating.Profile(unit)
	local base = M.slope("call_hear", 3.0, 0.3, s) * (1.3 - 0.6 * (per.aware or 0.5))
	local n = Rating.Noise(unit, "hear" .. tostring(key), 600)
	return max(0, base * (1 + 0.35 * n) + (P.react or 0))
end
function M.Heard(unit, key, since)
	if since == nil then return true end
	return DotaTime() - since >= M.HearDelay(unit, key)
end

-- ------------------------------------------------------------------------------------------------ misreads
-- For a short while a bot judges the team's situation wrongly. "over" = better than it is (pushes without the
-- numbers, starts Roshan with enemies about, stays on their high ground); "under" = hangs back from what was there.
-- Everyone has them, the best too, less often: never zero at any rating (kl_perfect turns them off).
function M.Misread(unit)
	if U.knob("persona", 1) ~= 1 or Rating.IsPerfect() then return nil end
	local t = DotaTime()
	if t < 60 * U.knob("misread_from", 5) then return nil end
	local r = unit.klTeamMis
	if r == nil then r = {} unit.klTeamMis = r end
	if r.untilT ~= nil and t < r.untilT and t >= (r.from or 0) then return r.kind end
	if r.roll ~= nil and t < r.roll and t >= (r.from or 0) then return nil end
	r.roll, r.kind, r.from = t + U.knob("misread_every", 30), nil, t
	local s = M.Skill(unit)
	local p = M.Persona(unit)
	local a, b = U.knob("misread_lo", 0.24), U.knob("misread_hi", 0.07)
	local chance = (a + (b - a) * s) * (1.35 - 0.7 * (p.aware or 0.5))
	if U.rand(unit) < chance then
		r.kind = U.rand(unit) < (0.3 + 0.5 * (p.aggr or 0.5)) and "over" or "under"
		local lo, hi = U.knob("misread_min", 10), U.knob("misread_max", 28)
		r.untilT = t + lo + (hi - lo) * U.rand(unit)
		r.count = (r.count or 0) + 1
	end
	return r.kind
end

-- a value that is the same for the whole team this minute (a team's "roll", e.g. tempo minutes): 0..1
function M.TeamRoll(team, salt, minute)
	minute = minute or floor(DotaTime() / 60)
	return ((minute * 2909 + team * 61 + (salt or 5) * 131) % 100) / 100
end

return M
