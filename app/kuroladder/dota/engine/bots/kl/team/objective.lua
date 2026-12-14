-- KuroLadder engine, team brain: buildings. Going up their high ground, which lane to take, closing out after picks,
-- grouping to finish, defending our buildings, the team's objective, and the end of the game. Ported from
-- kuro/skill.lua (script 3.1); the comments keep the game ids (S6, Q9, L1, W1, O1, O2, P2, M1, N1, I2 ...) that
-- record why each rule is the way it is. All of it reads only the team picture (state.lua).
local U = require(GetScriptDirectory() .. "/kl/util")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local M = {}
local max, min, floor = math.max, math.min, math.floor
local knob, slope = U.knob, Coord.slope
local NAME = St.LANE_NAME
local PING = { rosh_call = 1, rosh_start = 2, rosh_end = 3, rosh_lapsed = 4, hg_go = 5, hg_no = 6, hg_out = 7, close_lane = 8,
	end_target = 9, group = 10, plan = 15 }
M.PING = PING

local function note(S, text, kind, value)
	local b = S.caller
	if b == nil then return end
	S.notes = S.notes or {}
	S.notes[#S.notes + 1] = text
	U.note(b, text, kind, value)
end
M.Note = note

local function hgMem(S)
	local tm = St.Mem(S.team)
	tm.hg = tm.hg or { cache = {} }
	return tm.hg
end

-- ------------------------------------------------------------------------------------------------ high ground
-- Going up their high ground. Real attackers walk in with two or more heroes up, or the Aegis; an entry that takes
-- nothing is over in about 20 seconds, and the attackers come off worse in under one entry in ten. The bots went
-- up on a two-hero lead with 20 seconds left on it and were still there when five defenders were back. So a team
-- may go up a lane when
--   it holds the Aegis; or
--   its lead of two (one, once a barracks of theirs is down) will still be there for hg_min_edge seconds after the
--   third of them has got to the lane, and its creep wave is there (or the lead is long enough to bring it); or
--   a barracks is already down, it is ahead on the scoreboard and not behind on heroes; or
--   the game is very late (so that every game ends).
-- Once up, the team stays until the lead has hg_leave_before seconds left (longer if a building is nearly dead).
-- Returns allowed, why, lead, seconds of lead left, seconds to get there. One answer per lane a second.
function M.MayGoUp(S, lane, s)
	local hg = hgMem(S)
	local t = S.t
	local c = hg.cache[lane]
	if c ~= nil and c.at == t then return c.ok, c.why, c.lead, c.edge, c.travel end
	local ok, why, lead, edge, travel = false, "no lead", 0, 0, 0
	local latched = hg.latch == lane
	local late = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * (s or 0.5)
	-- An entry that gets nothing is over in 20 seconds in real games: nothing of theirs has fallen and nobody of theirs
	-- has died since the team went up, or it is now outnumbered: out, and no new entry for a minute (90 s once a
	-- barracks is down). Unless a building in front of them is nearly dead.
	if latched and hg.since ~= nil and knob("hg_try_rule", 1) == 1 then
		local died = S.lastTheirDeath > hg.since
		local tried = t - hg.since
		local limit = knob("hg_try_lo", 25) + (knob("hg_try_hi", 20) - knob("hg_try_lo", 25)) * (s or 0.5)
		-- (W1, Will's 935 game on 2.8: his team took a barracks at 41 and 44 min, stayed on their high ground while the
		-- defenders came back to five, and lost three or four heroes each time; then lost its own base. Level on heroes
		-- is not enough to stay: out, unless a building is nearly dead or the Aegis is held.)
		local diff = S.mine - S.theirs
		-- (but not once the game is late: "late" lets a level team in, and leaving it at once made the team walk up and
		-- out every second, Q9 2700 on 2.9d, 57-63 min "go: late" / "out: outnumbered after 1s")
		-- (review 15, F19a 37:34: "go: level (a gamble)" then "out: outnumbered after 0s" and a 60-90 s lockout. Level
		-- counts as behind only for an entry that was made on a hero lead; an entry made level on purpose (the
		-- gamble, the scoreboard lead with a wave, late) leaves when it is outnumbered or takes nothing.)
		local onLead = hg.entryWhy == "lead lasts" or hg.entryWhy == "still up" or hg.entryWhy == nil
		local behind = diff < 0 or (diff <= 0 and onLead and knob("hg_out_level", 1) == 1 and not S.aegis and not (knob("end_open", 1) == 1 and S.t4sDown)
			and t / 60 <= late + knob("late_all", 9))
		-- (an entry with the Aegis is not timed: it lasts until the Aegis is used or something falls; N1 37:34 walked
		-- out after 3 s with it. The Ancient does not fall in 20 s: with their T4s down only being outnumbered counts.)
		local aegisIn = (knob("hg_aegis_stay", 1) == 1 and S.aegis) or (knob("end_open", 1) == 1 and S.t4sDown)
		if (behind or (tried > limit and not died and S.theirStanding >= (hg.standing or S.theirStanding) and not aegisIn)) and not S.finishing then
			hg.latch, hg.since, hg.entryWhy = nil, nil, nil
			hg.outUntil = t + (S.anyRaxOpen and knob("hg_reentry", 90) or knob("hg_out", 60))
			note(S, "KLH " .. (NAME[lane] or "?") .. " out: " .. (behind and "outnumbered" or "nothing taken") .. " after " .. floor(tried) .. "s", PING.hg_out, tried)
			latched = false
		end
	end
	-- (the lockout used to end at the late minute, so after it a team told "out: outnumbered" was let back in the same
	-- second, every second: M1 48:02-48:05. It holds then too, and "late" does not send an outnumbered team up.)
	local lockLate = knob("hg_late_lock", 1) == 1
	if hg.outUntil ~= nil and t < hg.outUntil and (lockLate or t / 60 <= late + knob("late_all", 9)) then
		why = "just left"
	elseif S.aegis then ok, why = true, "aegis"
	elseif t / 60 > late + knob("late_all", 9) and not (lockLate and S.mine < S.theirs) then ok, why = true, "late"
	else
		local open = S.anyRaxOpen
		local need = open and knob("hg_need_open", 1) or knob("hg_need", 2)
		edge, lead = St.Edge(S, need)
		travel = St.Travel(S, S.frontLoc[lane])
		local left = edge - travel
		if lead >= need and left >= (open and knob("hg_min_edge_open", 15) or knob("hg_min_edge", 22)) then
			if S.front[lane] >= knob("hg_wave", 0.6) or lead >= 4 or left >= knob("hg_wave_wait", 45) then ok, why = true, "lead lasts"
			else why = "no wave" end
		elseif latched and lead >= need and edge > knob("hg_leave_before", 4) then ok, why = true, "still up"
		elseif latched and lead >= 0 and edge > -knob("hg_finish_time", 8) and S.finishing then ok, why = true, "finishing"
		elseif open and lead >= knob("hg_open_lead", 1) and S.ahead then ok, why = true, "ahead, barracks down"
		elseif lead >= need then why = "lead too short"
		-- (review 15: F19a's Radiant led 52-33 and took no tier 3 in 48 minutes. Real pubs go up at 25 to 35 minutes
		-- with a clear scoreboard lead and a wave at the tier 3, without waiting for a two-hero edge.) Clearly ahead
		-- on kills or towers, not down on heroes, our wave at the building: go.
		elseif t / 60 >= knob("hg_ahead_from", 25) and S.mine >= S.theirs and S.creepsAt[lane]
			and ((S.kills - S.theirKills) >= knob("hg_ahead_kills", 10) or (S.towersUp - S.theirTowersUp) >= knob("hg_ahead_towers", 3)) then
			ok, why = true, "ahead with a wave"
		elseif not open and t / 60 >= knob("hg_first", 24) and S.front[lane] >= knob("hg_wave", 0.6) then
			-- Fewer than two up. One up: real teams go when they are also ahead on the scoreboard (it works about half
			-- the time: always at the top, three in four in the middle, one in two at the bottom). Level: about one real
			-- entry in eight is made level without the Aegis (one in fourteen at Immortal); a roll a minute.
			local minute = floor(t / 60)
			local roll = ((minute * 7333 + S.team * 911 + lane * 53) % 100) / 100
			local e1, l1 = St.Edge(S, 1)
			if l1 >= 1 and e1 - travel >= knob("hg_min_edge", 22) and S.ahead
			and roll < knob("hg_one_lo", 0.5) + (knob("hg_one_hi", 1.0) - knob("hg_one_lo", 0.5)) * min(1, (s or 0.5) / 0.77) then ok, why = true, "one up and ahead"
			elseif l1 == 0 and roll < knob("hg_level_lo", 0.05) + (knob("hg_level_hi", 0.025) - knob("hg_level_lo", 0.05)) * (s or 0.5) then ok, why = true, "level (a gamble)"
			end
		end
	end
	-- No entry without our creeps at the building (only to start one: one under way is ended by the 20-second rule).
	-- Not with two or more heroes up, the Aegis counting as one: a team that strong dives without a wave (S6, script
	-- 2.7: Dire were up 2-5 heroes for long spells of 36-55 min, twice with the Aegis; every entry was refused "no
	-- creeps at it" because the defenders cleared each wave first, and the game ran 59 minutes). The Aegis alone with
	-- even numbers still waits for a wave (O1 on 1.7: such entries took nothing).
	local up = S.mine - S.theirs + (S.aegis and 1 or 0)
	local strong = up >= knob("hg_creeps_skip_up", 2)
	if ok and not latched and why ~= "still up" and why ~= "finishing" and not strong and knob("hg_creeps", 1) == 1
	and S.front[lane] >= knob("hg_amount", 0.7) and not S.creepsAt[lane] then ok, why = false, "no creeps at it" end
	-- the lane the team is up: the first one allowed with the wave at their base, kept until it is no longer allowed
	if ok and hg.latch == nil and S.front[lane] >= knob("hg_amount", 0.7) then
		hg.latch = lane
		hg.entryWhy = why
	elseif not ok and latched then hg.latch, hg.since, hg.entryWhy = nil, nil, nil end
	-- the entry's clock starts when the first of the team is on their high ground
	if hg.latch == lane and hg.since == nil and (knob("hg_creeps", 1) ~= 1 or strong or S.creepsAt[lane]) then
		for _, a in ipairs(S.allies) do
			if a.alive and a.onHG then hg.since, hg.standing = t, S.theirStanding break end
		end
	end
	local last = hg.last and hg.last[lane]
	hg.cache[lane] = { at = t, ok = ok, why = why, lead = lead, edge = edge, travel = travel }
	hg.last = hg.last or {}
	hg.last[lane] = ok
	if last ~= ok and S.front[lane] >= knob("hg_amount", 0.7) then
		note(S, "KLH " .. (NAME[lane] or "?") .. (ok and " go: " or " no: ") .. why .. ", lead " .. lead .. ", lasts " .. floor(edge) .. "s, there in " .. floor(travel) .. "s",
			ok and PING.hg_go or PING.hg_no, max(0, min(5, lead)) * 100 + max(0, min(99, edge)))
	end
	return ok, why, lead, edge, travel
end
function M.HGLatch(S) return hgMem(S).latch end
-- The team may not be on their high ground at all now (every lane says no): bots up there walk off it
function M.MayBeUp(S, s)
	for _, l in ipairs(St.LANES) do
		if M.MayGoUp(S, l, s) then return true end
	end
	return hgMem(S).latch ~= nil
end
-- A push on this lane is held off: the lane is their high ground (the wave is at their base) and the team may not go up.
-- A bot in an "over" misread goes anyway (the classic bad call: "we can go high ground").
function M.HoldOffHG(S, lane, s, mis)
	if knob("highground", 1) ~= 1 then return false end
	if S.t / 60 < knob("hg_from", 12) then return false end
	if S.front[lane] < knob("hg_amount", 0.7) then return false end
	if mis == "over" then return false end
	return not M.MayGoUp(S, lane, s)
end

-- ------------------------------------------------------------------------------------------------ which lane
-- Real winners take the outermost standing tower nearest the fight in more than half of all conversions; the bots
-- took the lane pushed furthest, which late in a game is the lane with nothing left but high ground. So: with the
-- right to go up and a barracks of theirs already down, that lane, to finish; otherwise the nearest lane the team may
-- take: one with a tier-1 or tier-2 tower standing (distance to that tower), or one it may go up (to its wave).
function M.PickLane(S, s)
	if knob("lane_pick", 1) ~= 1 then return nil end
	local c = St.Centroid(S)
	if c == nil then return nil end
	local best, bestD, why = nil, 1e9, nil
	for _, lane in ipairs({ LANE_MID, LANE_TOP, LANE_BOT }) do
		local tw = S.outer[lane]
		local loc, kind = nil, nil
		if tw ~= nil then loc, kind = tw:GetLocation(), "outer tower"
		elseif M.MayGoUp(S, lane, s) then
			loc, kind = S.frontLoc[lane], "high ground"
			if S.raxOpen[lane] then return lane, "open barracks" end
		end
		if loc ~= nil then
			local d = U.dist(loc, c)
			if d < bestD then best, bestD, why = lane, d, kind end
		end
	end
	return best, why
end
-- the lane a team pushes when nothing else picked one: the one already pushed furthest, held a minute
function M.TeamLane(S, s)
	local tm = St.Mem(S.team)
	local minute = floor(S.t / 60)
	if tm.teamLane ~= nil and tm.teamLane.minute == minute then return tm.teamLane.lane end
	local best, bestA = LANE_MID, -1
	for _, lane in ipairs({ LANE_MID, LANE_TOP, LANE_BOT }) do
		if S.front[lane] > bestA + 0.03 then best, bestA = lane, S.front[lane] end
	end
	local pl = M.PickLane(S, s or 0.5)
	if pl ~= nil then best = pl end
	tm.teamLane = { minute = minute, lane = best }
	return best
end

-- ------------------------------------------------------------------------------------------------ closing out
-- When the other team is missing heroes for long enough to lose buildings, the whole team drops what it is doing and
-- takes the lane together: towers, barracks, the Ancient. Not a style choice: three more alive at any time after the
-- lanes, two more from the mid game, and from minute 28 (when respawns are long) even one more for a team already
-- ahead (or with the Aegis). Only those gone a while yet count; once under way, anyone still dead does. Returns the
-- lane or nil, and the lead.
function M.Closing(S)
	if knob("closing", 1) ~= 1 then return nil end
	local tm = St.Mem(S.team)
	tm.close = tm.close or {}
	local cs = tm.close
	local t, minute = S.t, S.t / 60
	local gone = St.GoneFor(S, cs.lane ~= nil and 0 or knob("close_min_dead", 18))
	local lead = gone - (5 - S.mine)
	local go = false
	if S.mine >= 3 and minute >= knob("close_from", 8) then
		if lead >= 3 then go = true
		elseif lead >= 2 and minute >= knob("close_two_from", 15) then go = true
		elseif lead >= 1 and minute >= knob("close_one_from", 28) and (S.ahead or S.aegis) then go = true
		elseif S.theirs == 0 and gone >= 4 then go = true end
	end
	-- Real teams do not drop the push the moment the head count evens out: the first building falls 26 to 51 seconds
	-- after the last death. A close-out under way is held until the team is outnumbered or the usual time for it has
	-- passed since the last of them died (the real 75th percentile, by minute band).
	if not go and cs.lane ~= nil and knob("close_hold", 1) == 1 and S.mine >= S.theirs and S.mine >= 3 then
		local hold = minute < 20 and knob("close_hold_10", 105) or minute < 30 and knob("close_hold_20", 65) or minute < 40 and knob("close_hold_30", 50) or knob("close_hold_40", 60)
		if t - S.lastTheirDeath < hold then go = true end
	end
	if not go then cs.lane, cs.held, cs.start = nil, nil, nil return nil, lead end
	if cs.start == nil then
		-- a new close-out: how many of the far ones teleport to it (one in half of them, a second in one of ten)
		local roll1 = ((floor(t) * 7919 + S.team * 31) % 100) / 100
		local roll2 = ((floor(t) * 104729 + S.team * 17) % 100) / 100
		cs.start = { at = t, tp = (roll1 < knob("close_tp_one", 0.5) and 1 or 0) + (roll2 < knob("close_tp_two", 0.1) and 1 or 0), used = 0 }
	end
	local s = S.callSkill
	local hg = knob("highground", 1) == 1
	-- the lane is picked when the chance opens and kept while it is still one the team may take: when its last outer
	-- tower falls and the team has no right to go on up, it turns to another lane instead of walking in
	local cl = cs.lane
	if cl ~= nil and hg and S.outer[cl] == nil and not M.MayGoUp(S, cl, s) then cl = nil end
	if cl == nil then
		local lane, why = M.PickLane(S, s)
		if lane ~= nil then
			cl = lane
			note(S, "KLC " .. (NAME[lane] or "?") .. ": " .. tostring(why) .. ", lead " .. lead, PING.close_lane, lane * 100 + max(0, min(5, lead)))
		elseif not hg or knob("lane_pick", 1) ~= 1 then
			local best, bestA = LANE_MID, -1
			for _, l2 in ipairs({ LANE_MID, LANE_TOP, LANE_BOT }) do
				if S.front[l2] > bestA + 0.05 then best, bestA = l2, S.front[l2] end
			end
			cl = best
		end
	end
	cs.lane = cl
	if cl == nil then cs.held = true return nil, lead end       -- nothing the team may take: Roshan, farm, the map
	cs.held = nil
	return cl, lead
end
-- Who answers a close-out. From minute 20 the whole team. Before that a tower is taken by whoever is near it: at most
-- three, those within reach (real towers at 10-20 fall with 4 or more attackers near one time in eight). A wipe or
-- four of them dead is everyone's at any minute.
function M.CloseMember(S, a, lane)
	if S.t / 60 >= knob("close_team_from", 20) or knob("close_few", 1) ~= 1 then return true end
	if S.theirs <= 1 then return true end
	local tw = S.outer[lane]
	local loc = tw ~= nil and tw:GetLocation() or S.frontLoc[lane]
	local mine = U.dist(a.loc, loc)
	if mine > knob("close_near", 3500) then return false end
	local nearer = 0
	for _, o in ipairs(S.allies) do
		if o ~= a and o.alive and U.dist(o.loc, loc) < mine then nearer = nearer + 1 end
	end
	return nearer < knob("close_few_n", 3)
end
-- Getting there: a team that wins a fight at its own base teleports to its building nearest the lane front instead
-- of walking the map while their dead respawn; not a team move (real winners teleport 0.4 to 0.6 heroes per won
-- fight, two or more one time in ten): each close-out has its number of teleports (Closing), the first far bots
-- that ask get them. Returns true when this bot may teleport now.
function M.CloseTP(S, a, ctx, lane)
	if knob("close_tp", 1) ~= 1 then return false end
	local tm = St.Mem(S.team)
	local cs = tm.close and tm.close.start
	if cs == nil then return false end
	local front = S.frontLoc[lane]
	if U.dist(a.loc, front) < knob("close_tp_min", 4500) then return false end
	if ctx.me.hpPct < 0.5 or ctx.me.lastHitByHero < 3 or #ctx.foes > 0 then return false end
	local m = ctx.mem.team
	if m.closeTpAt ~= nil and S.t - m.closeTpAt < 60 then return false end
	if knob("close_tp_team", 0) ~= 1 then
		if cs.used >= cs.tp then return false end
		if not M.CloseMember(S, a, lane) then return false end
		cs.used = cs.used + 1
	end
	m.closeTpAt = S.t
	return true
end

-- ------------------------------------------------------------------------------------------------ grouping to finish
-- A team clearly ahead late in the game, with the Aegis or a way into their base (a tier-3 or barracks of theirs
-- down), takes buildings together: real barracks fall with 3 to 4 attackers near, and real teams are four or more
-- together a fifth of the time after minute 30. (Before this an Immortal team 12k ahead spent eight minutes on three
-- lanes at once. O1, 6000 on 1.7: the Aegis holder went in alone at 29:07 and died, and a team 9-14k ahead took
-- nothing for ten minutes because there was no T3 down to group on: now the Aegis groups the team at any minute, and
-- from group_ahead_from a team ahead takes its next outer tower or T3 together, with its creep wave there.)
function M.GroupLane(S)
	if knob("group", 1) ~= 1 then return nil end
	local t = S.t
	local tm = St.Mem(S.team)
	local function off() tm.lastGroup = nil return nil end
	local aegis = S.aegis and knob("group_aegis", 1) == 1
	if t < 60 * knob("group_from", 30) and not aegis and t < 60 * knob("group_ahead_from", 24) then return off() end
	if S.mine < max(knob("group_min", 3), S.theirs) then return off() end
	-- their Ancient open (both base towers down): everyone on it, by mid, whoever is "ahead"
	if knob("end_open", 1) == 1 and S.t4sDown and St.Standing(S.ancient) then
		if tm.lastGroup ~= LANE_MID then note(S, "KLG group mid: the Ancient", PING.group, LANE_MID) end
		tm.lastGroup = LANE_MID
		return LANE_MID
	end
	if not (aegis or S.ahead) then return off() end
	local wayIn = aegis or S.anyRaxOpen or (knob("group_t3", 1) == 1 and S.t3Down and t >= 60 * knob("group_from", 30))
	local early = not wayIn and knob("group_ahead", 1) == 1
	if not wayIn and not early then return off() end
	local lane = M.PickLane(S, S.callSkill) or M.TeamLane(S, S.callSkill)
	if lane == nil then return off() end
	if early and S.front[lane] < knob("group_wave", 0.5) then return off() end
	if S.outer[lane] == nil and S.front[lane] >= knob("hg_amount", 0.7) then
		local may, why = M.MayGoUp(S, lane, S.callSkill)
		-- (the team gathers for the siege while its wave is on the way: "no creeps at it" does not call it off)
		if not (may or why == "no creeps at it") then return off() end
	end
	if tm.lastGroup ~= lane then note(S, "KLG group " .. (NAME[lane] or "?"), PING.group, lane) end
	tm.lastGroup = lane
	return lane
end

-- ------------------------------------------------------------------------------------------------ defending
-- A building of ours that two or more of theirs (in sight) are at, with no fewer of us alive than of them there:
-- (lane, location, how many, in the base). An outer tower is given up to more of them than there are of us; the base
-- is not (W1: three alive walked out of a base five of theirs were in, because "outnumbered" meant "no defence").
local DEF = nil
function M.Threatened(S)
	local team = S.team
	if DEF == nil then
		local tw = St.Tables()
		DEF = {}
		for _, l in ipairs(St.LANES) do for k = 1, 3 do DEF[#DEF + 1] = { l, tw[l][k], k == 3 } end end
	end
	local foes = S.visible or {}
	if #foes < knob("def_min", 2) then return nil end
	local best, bestN, bestLane, bestBase = nil, 0, nil, false
	local range = knob("def_range", 1600)
	local function look(u, lane, base)
		if not St.Standing(u) then return end
		local l, n = u:GetLocation(), 0
		for _, f in ipairs(foes) do
			if U.dist(f:GetLocation(), l) < range then n = n + 1 end
		end
		if n > bestN or (n == bestN and n > 0 and base and not bestBase) then best, bestN, bestLane, bestBase = u, n, lane, base end
	end
	for _, e in ipairs(DEF) do look(GetTower(team, e[2]), e[1], e[3]) end
	local _, rx = St.Tables()
	for _, l in ipairs(St.LANES) do for _, id in ipairs(rx[l]) do look(GetBarracks(team, id), l, true) end end
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do look(GetTower(team, id), LANE_MID, true) end
	look(GetAncient(team), LANE_MID, true)
	if best == nil or bestN < knob("def_min", 2) then return nil end
	if S.mine < bestN and not (bestBase and knob("def_base_always", 1) == 1) then return nil end
	return bestLane, best:GetLocation(), bestN, bestBase, best
end

-- ------------------------------------------------------------------------------------------------ the objective
-- What every action is weighed against. One per team, worked out every 2 s, kept at least obj_hold seconds unless a
-- defence, the Aegis or Roshan's death changes it:
--   defend <lane>      two or more of theirs at one of our buildings (kept obj_def_hold s after they leave)
--   highground <lane>  the Aegis, or a barracks lane open while not behind (or the Ancient open)
--   roshan             from the rank's Roshan minute, not behind on heroes, Roshan up, no Aegis
--   farm               behind on the board with no numbers lead, or outnumbered: farm our half, wait for a pick
--   tower <lane>       otherwise: the next building (PickLane)
local OBJ_CODE = { tower = 11, highground = 12, roshan = 13, defend = 14, farm = 15 }
function M.Objective(S, rosh)
	if knob("objective", 1) ~= 1 then return nil end
	local tm = St.Mem(S.team)
	local t = S.t
	local o = tm.obj
	if o ~= nil and t - o.at < 2 and t >= o.at then return o end
	if t < 60 * knob("obj_from", 10) then return nil end
	local s = S.callSkill
	local kind, lane, loc, why
	local dl, dloc = M.Threatened(S)
	-- a defence is called once they have stayed obj_def_wait s (heroes walking past a tower are not a siege: Q3, 1500,
	-- flipped defend / tower 48 times)
	if dl ~= nil then
		tm.objThreat = tm.objThreat or t
		if t - tm.objThreat < knob("obj_def_wait", 4) and not (o ~= nil and o.kind == "defend") then dl = nil end
	else
		tm.objThreat = nil
	end
	rosh = rosh or {}
	if dl ~= nil and knob("defend", 1) == 1 then
		kind, lane, loc, why = "defend", dl, dloc, "they are at our building"
	elseif knob("end_open", 1) == 1 and S.t4sDown and S.mine >= S.theirs - 1 and St.Standing(S.ancient) then
		kind, lane, loc, why = "highground", LANE_MID, S.ancientLoc, "the Ancient: both base towers are down"
	elseif S.aegis or (S.anyRaxOpen and not S.behind and S.mine >= S.theirs) then
		lane = M.PickLane(S, s) or M.TeamLane(S, s)
		kind, loc, why = "highground", S.frontLoc[lane], S.aegis and "the Aegis" or "a barracks is down"
	elseif not S.roshDead and t >= 60 * max(knob("roshan_from", 18), slope("roshan_start", 31, 26, s)) and S.mine >= S.theirs and not S.behind
	and knob("roshan", 1) == 1 and not rosh.never and not (rosh.restAt ~= nil and t < rosh.restAt)
	and not (S.ahead and knob("siege_before_rosh", 1) == 1 and S.t2Open) then
		-- (L1, 935 on 2.9: a team ahead with a lane open to their high ground sieges before Roshan)
		kind, loc, why = "roshan", S.pit, "Roshan is up"
	elseif S.behind and S.mine - S.theirs < 1 then
		kind, why = "farm", "behind: farm and wait for a pick"
	elseif S.mine < S.theirs and knob("hold_outnumbered", 1) == 1 then
		kind, why = "farm", "outnumbered: wait for the others"
	else
		lane = M.PickLane(S, s) or M.TeamLane(S, s)
		local tw = lane and S.outer[lane] or nil
		kind, loc, why = "tower", tw and tw:GetLocation() or (lane and S.frontLoc[lane]), tw and "next tower" or "next building"
	end
	-- hysteresis: the old one is kept a while, unless something that cannot wait came up
	if o ~= nil and o.kind == "defend" and kind ~= "defend" and t - o.since < knob("obj_def_hold", 15) and not S.aegis then
		o.at = t
		return o
	end
	if o ~= nil and o.kind ~= kind and t - o.since < knob("obj_hold", 45) and kind ~= "defend" and not (kind == "highground" and S.aegis)
	and not (o.kind == "roshan" and S.roshDead) and o.kind ~= "defend" then
		o.at = t
		return o
	end
	-- the lane is kept too (P2: the objective's lane went top / mid / bot every few seconds, and plans, ganks and wards
	-- followed it). A tower objective keeps its lane while that lane's outer tower stands, a high-ground one while
	-- obj_lane_hold has not run out (and a "next building" one, whose lane has no outer tower left, the same: Q3).
	if o ~= nil and o.kind == kind and o.lane ~= nil and lane ~= nil and o.lane ~= lane and kind ~= "defend" then
		local keep = (kind == "tower" and S.outer[o.lane] ~= nil)
			or ((kind == "highground" or (kind == "tower" and S.outer[lane] == nil)) and t - o.since < knob("obj_lane_hold", 90))
		if keep then
			lane = o.lane
			local tw = S.outer[lane]
			loc = (kind == "tower" and tw) and tw:GetLocation() or S.frontLoc[lane]
		end
	end
	local changed = o == nil or o.kind ~= kind or o.lane ~= lane
	o = { kind = kind, lane = lane, loc = loc, why = why, at = t, since = (changed or o == nil) and t or o.since }
	tm.obj = o
	if changed then note(S, "KLO " .. kind .. (lane and (" " .. (NAME[lane] or "?")) or "") .. ": " .. why, PING.plan, OBJ_CODE[kind] * 10 + (lane or 0)) end
	return o
end
function M.ObjLane(S)
	local o = St.Mem(S.team).obj
	if o ~= nil and o.lane ~= nil and (o.kind == "tower" or o.kind == "highground") then return o.lane end
	return M.TeamLane(S, S.callSkill)
end
-- How much a bot weighs the objective: more the better it is; a bold, unaware bot (the one that chases kills into the
-- fog) less. obj_focus_lo 0.1 .. obj_focus_hi 0.5, x (1.2 - aggr x (1 - aware)), at most 0.6.
function M.Focus(s, per)
	if knob("objective", 1) ~= 1 then return 0 end
	local f = slope("obj_focus", 0.1, 0.5, s)
	if per then f = f * (1.2 - (per.aggr or 0.5) * (1 - (per.aware or 0.5))) end
	return max(0, min(knob("obj_focus_max", 0.6), f))
end

-- The tower a team should take together now, from the caller's view: lane, "push" | "tempo", or nil.
function M.PushWanted(S)
	local t = S.t / 60
	local s = S.callSkill
	if t < knob("objective_from", 10) then return nil end
	local numbers = S.mine - S.theirs + (S.aegis and 1 or 0)
	local lead = numbers + (S.ahead and 1 or 0)
	local need = knob("objective_lead", 2)
	if t > knob("one_lo", 20) + (knob("one_hi", 14) - knob("one_lo", 20)) * s then need = 1 end
	local late = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * s
	if t > late + knob("late_all", 9) then need = 0 end
	if S.aegis and knob("aegis_push", 1) == 1 then need = min(need, 1) end
	-- a team behind on the board goes together only with two up (O2: Radiant's push plans had a median of one hero
	-- and lasted 12 s)
	local least = knob("obj_team_numbers", 1)
	if S.behind then least = max(least, knob("obj_team_behind", 2)) end
	if lead >= need and knob("obj_team", 1) == 1 and numbers >= least then return M.ObjLane(S), "push" end
	-- Tempo: between minutes 20 and 30 a better team, not behind on heroes, also goes for an outer tower together
	-- without a pick, a minute at a time (N1, 6000 on script 1.6: outer T1s on time, then the first T2 at 32.9 against
	-- a real 23.7). Share of minutes tempo_lo 0 .. tempo_hi 0.3; real Immortal teams are four together 16% of 20-30.
	if knob("tempo", 1) == 1 and t >= knob("tempo_from", 20) and (t < knob("tempo_until", 30) or (t < knob("tempo_late_until", 50) and not S.t3Down))
	and numbers >= 0 and S.mine >= 4 then
		local m = floor(t)
		if ((m * 2909 + S.team * 61 + 5) % 100) / 100 < slope("tempo", 0, 0.3, s) and S.outer[M.ObjLane(S)] ~= nil then return M.ObjLane(S), "tempo" end
	end
	return nil
end

-- ------------------------------------------------------------------------------------------------ the end
-- After minute 30 with three or more of them dead (for a while yet), a bot inside their base goes for the Ancient:
-- the base towers first while they stand, then the Ancient itself (real fights won on their high ground at 30-40 end
-- at the Ancient 61% of the time, 80% after 40:00). The game's own rules, which every player knows: the base towers
-- can be hit once a tier-3 of theirs is down, the Ancient once both base towers are (M1 37:47: "end: ancient" with
-- every T3 and T4 standing). A base tower is the target only with our creeps at it or the other one down (O2: a T4
-- fell to heroes alone at 40:48 while the barracks stood until 43), and only while a barracks stands (P2: with all six
-- down, megacreeps die at the T4s and that held almost never: 18 minutes from the last T4 to the Ancient).
function M.EndTarget(S, a)
	if knob("end_target", 1) ~= 1 or not a.alive then return nil end
	if S.t < 60 * knob("end_from", 30) then return nil end
	local anc = S.ancient
	if not St.Standing(anc) or U.dist(a.loc, S.ancientLoc) > knob("end_range", 3600) then return nil end
	local open = knob("end_open", 1) == 1 and S.t4sDown and S.mine >= S.theirs
	if not open and St.GoneFor(S, knob("end_min_dead", 12)) < knob("end_dead", 3) then return nil end
	if S.mine < 2 then return nil end
	local best, bestD = nil, 1e9
	local rules = knob("end_rules", 1) ~= 1 or S.t3Down
	for _, tw in ipairs(S.t4) do
		if rules and not tw:IsInvulnerable() then
			local d = U.dist(a.loc, tw:GetLocation())
			if d < bestD then best, bestD = tw, d end
		end
	end
	if best ~= nil and knob("end_t4_creeps", 1) == 1 and S.t4up >= 2 and S.anyRaxStanding then
		local creeps = GetUnitList(UNIT_LIST_ALLIED_CREEPS) or {}
		if not St.CreepsNear(best, creeps) then best = nil end
	end
	if best == nil and (S.t4up == 0 or knob("end_rules", 1) ~= 1) and not anc:IsInvulnerable() then best = anc end
	if best ~= nil then
		local tm = St.Mem(S.team)
		if tm.endNoted == nil or S.t - tm.endNoted > 60 then
			tm.endNoted = S.t
			note(S, "KLA end: " .. (best == anc and "ancient" or "base tower") .. ", " .. (5 - S.theirs) .. " of theirs dead", PING.end_target, (best == anc and 100 or 0) + 5 - S.theirs)
		end
	end
	return best
end

-- ------------------------------------------------------------------------------------------------ towers by one or two
-- A free tower: an outer tower of theirs with our wave at it and no hero of theirs seen near. Real towers fall on the
-- same clock at every rank, mostly to one or two heroes with nobody defending (1.4-2.0 buildings every five minutes
-- before 20:00 at every medal), so this does not depend on skill: anyone near hits it. Returns the lane and tower.
function M.FreeTower(S, a, ctx)
	if knob("free_towers", 1) ~= 1 or S.t < 60 * knob("free_from", 9) then return nil end
	if a.hpPct < knob("free_hp", 0.5) then return nil end
	for _, lane in ipairs(St.LANES) do
		local tw = S.outer[lane]
		if tw ~= nil and U.dist(a.loc, tw:GetLocation()) <= knob("free_range", 2600) and U.dist(tw:GetLocation(), S.frontLoc[lane]) <= knob("free_wave", 900) then
			local clear = true
			for _, v in ipairs(ctx and ctx.foes or S.seen) do
				if v.loc ~= nil and U.dist(v.loc, tw:GetLocation()) < knob("free_clear", 2000) then clear = false break end
			end
			if clear then
				for _, v in ipairs(S.seen) do
					if v.loc ~= nil and U.dist(v.loc, tw:GetLocation()) < knob("free_clear", 2000) then clear = false break end
				end
			end
			if clear then return lane, tw end
		end
	end
	return nil
end
-- Split push: with the teams even, the offlaner (and the carry) takes a stretch pushing the side lane nearest him, so
-- the other team has to send someone. Real split pushing falls with rank and the clock (building damage by one or two
-- heroes away from the team: two thirds at every rank in minutes 10-20; at 20-30 64% at Herald and 27% at Immortal;
-- 38% and 17% after that), and the carry does it at every rank. Minute-long stretches, never into heroes.
function M.Split(S, a, s, ctx)
	if knob("split", 1) ~= 1 or S.t < 60 * knob("split_from", 14) then return nil end
	if a.pos ~= 1 and a.pos ~= 3 then return nil end
	local m = S.t / 60
	local share
	if m < 20 then share = knob("split_share_10", 0.5)
	elseif m < 30 then share = slope("split_share_20", 0.6, 0.3, s)
	else share = slope("split_share_30", 0.4, 0.2, s) end
	if share <= 0 then return nil end
	local minute = floor(S.t / 60)
	if ((minute * 6007 + a.pid * 7919 + 3) % 100) / 100 >= share then return nil end
	if math.abs(S.mine - S.theirs) > 1 or a.hpPct < 0.6 then return nil end
	if ctx ~= nil and #ctx.foes > 0 then return nil end
	local best, bd
	for _, lane in ipairs({ LANE_TOP, LANE_BOT }) do
		if S.front[lane] <= knob("split_depth", 0.75) then
			local d = U.dist(a.loc, S.frontLoc[lane])
			if bd == nil or d < bd then best, bd = lane, d end
		end
	end
	return best
end

return M
