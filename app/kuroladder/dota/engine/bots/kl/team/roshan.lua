-- KuroLadder engine, team brain: Roshan. Real teams take him about minute 37 at Herald, 33 at Archon, 28 at Immortal,
-- as often level on heroes as after a pick, and then use the Aegis: a building follows within three minutes in most
-- games. Two parts. The call: the team's caller judges he can be taken now and the team goes (bots that each decided
-- alone arrived one at a time and left one at a time). The latch: once three are hitting him nobody healthy leaves
-- until he is dead, a fight starts at the pit, or more enemies than allies turn up; only the one he is hitting steps
-- out when low. While the latch holds nothing else outranks him. Ported from kuro/skill.lua (script 3.1).
local U = require(GetScriptDirectory() .. "/kl/util")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local Obj = require(GetScriptDirectory() .. "/kl/team/objective")
local M = {}
local max, min, floor = math.max, math.min, math.floor
local knob, slope = U.knob, Coord.slope
local PING = Obj.PING
local note = Obj.Note

function M.Rec(team)
	local tm = St.Mem(team)
	tm.rosh = tm.rosh or { hit = {} }
	return tm.rosh
end

local function isRoshan(u) return u ~= nil and not u:IsNull() and u:IsAlive() and string.find(u:GetUnitName(), "roshan", 1, true) ~= nil end
local function roshanOf(u)
	local tg = u:GetAttackTarget()
	if isRoshan(tg) then return tg end
	return nil
end
function M.Pit(S)
	local r = M.Rec(S.team)
	if r.loc ~= nil and r.hitAt ~= nil and S.t - r.hitAt < 30 then return r.loc end
	return S.pit
end
-- healthy enough to answer a call (a support needs more: Roshan hits whoever is in front, and a support dies to him)
function M.Answers(a)
	if a == nil or not a.alive then return false end
	return a.hpPct >= (a.pos >= 4 and knob("rosh_go_hp_sup", 0.55) or knob("rosh_go_hp", 0.45))
end

-- The team's Roshan state, looked at every team tick: { call = until when, latch = since when, loc, hitting }.
function M.Update(S)
	local r, t = M.Rec(S.team), S.t
	if knob("roshan", 1) ~= 1 then r.call, r.latch = nil, nil return r end
	-- who is hitting him: an ally counts for a few seconds after its last swing (attack targets flicker while a hero
	-- casts or is bashed); spells count too (N1, 6000: four heroes damaged him in five seconds, two with spells, and no
	-- latch started): Roshan, seen by someone near him, says which of us hurt him lately.
	local hitting, unit, seen = 0, nil, nil
	for _, a in ipairs(S.allies) do
		if a.alive then
			local u = roshanOf(a.unit)
			if u ~= nil then unit, seen, r.hit[a.pid] = u, u, t end
		end
	end
	local pit = M.Pit(S)
	if seen == nil and knob("rosh_by_damage", 1) == 1 then
		for _, a in ipairs(S.allies) do
			if seen == nil and a.alive and U.dist(a.loc, pit) < knob("rosh_pit", 1300) + 300 then
				for _, c in ipairs(a.unit:GetNearbyNeutralCreeps(1600) or {}) do
					if isRoshan(c) then seen = c break end
				end
			end
		end
	end
	for _, a in ipairs(S.allies) do
		if a.alive then
			if seen ~= nil and knob("rosh_by_damage", 1) == 1 and seen:WasRecentlyDamagedByHero(a.unit, knob("rosh_hit_mem", 3)) then
				r.hit[a.pid] = max(r.hit[a.pid] or -1000, t - 0.01)
				unit = seen
			end
			if r.hit[a.pid] ~= nil and t - r.hit[a.pid] <= knob("rosh_hit_mem", 3) then hitting = hitting + 1 end
		else
			r.hit[a.pid] = nil
		end
	end
	if unit ~= nil then r.loc, r.hitAt = unit:GetLocation(), t end
	r.hitting = hitting
	local function stop(why)
		if r.latch ~= nil then note(S, "KLR end " .. why .. " after " .. floor(t - r.latch) .. "s", PING.rosh_end, t - r.latch) end
		local wasOn = r.latch ~= nil
		r.latch, r.call, r.human = nil, nil, nil
		-- no new call straight after one that broke; an attempt that was driven off is not tried again for five minutes
		r.restAt = t + ((wasOn and why ~= "dead") and knob("rosh_retry", 300) or knob("rosh_rest", 20))
	end
	if S.roshDead then
		if r.latch ~= nil or r.call ~= nil then stop("dead") r.restAt = nil end
		return r
	end
	if r.call ~= nil and t > r.call and r.latch == nil then                -- called, and it never got going
		r.call, r.human = nil, nil
		-- (L1, 935 on 2.9: three lapsed calls at 37, 38 and 42 min, each pulling the team off a won map; Roshan was
		-- never killed and the game ran 54 minutes. A lapse costs a real pause, and the third ends the calls for eight
		-- minutes, unless the person on the team calls him.)
		r.lapsed = (r.lapsed or 0) + 1
		r.restAt = t + (r.lapsed >= 3 and knob("rosh_giveup", 480) or r.lapsed >= 2 and knob("rosh_backoff", 150) or knob("rosh_lapse_rest", 90))
		note(S, "KLR call lapsed (" .. r.lapsed .. ")", PING.rosh_lapsed, r.lapsed)
	end
	-- the latch: three hitting, or two hitting with two more healthy ones on their way (the call brought them)
	local coming = 0
	if r.latch == nil and hitting >= 2 and hitting < knob("rosh_latch_n", 3) then
		local loc = r.loc or pit
		for _, a in ipairs(S.allies) do
			if (r.hit[a.pid] == nil or t - r.hit[a.pid] > knob("rosh_hit_mem", 3)) and M.Answers(a)
			and (r.call ~= nil or U.dist(a.loc, loc) < knob("rosh_pit", 1300))
			and U.dist(a.loc, loc) / max(100, a.ms) <= knob("rosh_coming_s", 20) then coming = coming + 1 end
		end
	end
	if r.latch == nil and (hitting >= knob("rosh_latch_n", 3) or (hitting >= knob("rosh_latch_two", 2) and coming >= knob("rosh_latch_coming", 2))) then
		r.latch, r.lapsed = t, 0
		note(S, "KLR start " .. hitting .. " hitting" .. (coming > 0 and (" " .. coming .. " coming") or "") .. ", alive " .. S.mine .. "v" .. S.theirs,
			PING.rosh_start, hitting * 100 + S.mine * 10 + S.theirs)
	end
	if r.latch ~= nil and r.loc ~= nil then
		-- who is there, on both sides (theirs only when someone on the team sees them)
		local mates, foes, fought = 0, 0, false
		for _, a in ipairs(S.allies) do
			if a.alive and U.dist(a.loc, r.loc) < knob("rosh_pit", 1300) then
				mates = mates + 1
				if a.unit:WasRecentlyDamagedByAnyHero(2) then fought = true end
			end
		end
		for _, u in ipairs(S.visible or {}) do
			if U.dist(u:GetLocation(), r.loc) < knob("rosh_foe_range", 1600) then foes = foes + 1 end
		end
		if foes > mates then stop("outnumbered " .. mates .. "v" .. foes)
		elseif fought and foes >= 2 then stop("fight at the pit " .. mates .. "v" .. foes)
		elseif mates < 2 then stop("only " .. mates .. " left")
		elseif t - (r.hitAt or r.latch) > knob("rosh_idle", 6) then stop("nobody hitting")
		elseif t - r.latch > knob("rosh_max", 100) then stop("too long") end
	end
	return r
end

-- Should the caller call him now? Returns true (and sets the call) or false, why. obj: the team objective.
function M.MaybeCall(S, plan)
	local r, t = M.Rec(S.team), S.t
	local s = S.callSkill
	local caller = S.caller
	if knob("roshan", 1) ~= 1 or caller == nil then return false, "off" end
	if r.call ~= nil or r.latch ~= nil then return false, "on" end
	-- when a team of this rank starts thinking about him at all (earliest real attempts: minute 31 at Herald to 26 at
	-- Immortal; 22 only in pro games)
	local from = max(knob("roshan_from", 18), slope("roshan_start", 31, 26, s))
	if t < 60 * from or S.roshDead or S.aegis then return false, "not now" end
	local function wait(why)
		r.why = why
		if knob("trace", 0) == 1 and (r.whyAt == nil or t - r.whyAt >= knob("rosh_why_every", 60)) then
			r.whyAt = t
			note(S, "KLR wait: " .. why, nil, nil)
		end
		return false, why
	end
	if r.restAt ~= nil and t < r.restAt then return wait("resting after the last try") end
	local o = St.Mem(S.team).obj
	if o ~= nil and o.kind == "defend" then return wait("defending") end
	if plan ~= nil and (plan.goal == "gank" or plan.goal == "smoke" or plan.goal == "defend" or plan.goal == "base" or plan.goal == "closeout") then
		return wait("a " .. plan.goal .. " is on")
	end
	-- some teams never take him: about half the Herald games have no Roshan at all, one in ten at Immortal
	-- (not on a team with a human on it: Will's 935 game, his four bots never took him with a 54-38 lead)
	if r.never == nil then
		local human = S.human ~= nil
		local roll = ((S.team * 7907 + floor(t / 600) * 13) % 1000) / 1000
		r.never = not (human and knob("rosh_never_human", 0) ~= 1) and roll < slope("rosh_never", 0.4, 0.15, s) and not require(GetScriptDirectory() .. "/kl/rating").IsPerfect()
		if r.never then note(S, "KLR never: this team will not take him (rolled at skill " .. floor(100 * s + 0.5) / 100 .. ")", nil, nil) end
	end
	if r.never then return wait("never (team roll)") end
	local mis = Coord.Misread(caller)
	if mis == "under" then return wait("misread under") end                -- "not now", when it was there
	if S.mine < (mis == "over" and 3 or 4) then return wait("only " .. S.mine .. " alive") end
	local lead = S.mine - S.theirs
	if mis == "over" then lead = lead + 1 end                              -- a bad call: starts it without the numbers
	-- after a pick at any time from then on; level on heroes a little later (half of real Roshans are taken level)
	if not (lead >= knob("roshan_lead", 1) or (lead >= 0 and t > 60 * max(knob("roshan_level_from", 22), from + knob("roshan_level_wait", 0)))) then
		return wait("behind on heroes, " .. S.mine .. "v" .. S.theirs)
	end
	-- an enemy the caller sees near the pit: not now (unless it misreads)
	local pit = M.Pit(S)
	if mis ~= "over" then
		for _, v in ipairs(S.seen) do
			if (v.live or v.visible) and v.loc ~= nil and U.dist(v.loc, pit) < knob("rosh_seen_range", 2200) then return wait("they are at the pit") end
		end
	end
	-- the call lasts long enough for the team to get there: the third-nearest healthy ally's walk, plus a little
	local ts = {}
	for _, a in ipairs(S.allies) do if M.Answers(a) then ts[#ts + 1] = U.dist(a.loc, pit) / max(100, a.ms) end end
	table.sort(ts)
	local third = ts[min(3, max(1, #ts))] or 0
	r.call = t + max(knob("rosh_call", 40), min(knob("rosh_call_max", 75), third + knob("rosh_call_slack", 15)))
	note(S, "KLR call alive " .. S.mine .. "v" .. S.theirs .. (mis == "over" and " (misread)" or ""), PING.rosh_call, (mis == "over" and 100 or 0) + S.mine * 10 + S.theirs)
	return true, mis == "over" and "misread" or "call"
end
-- The person called him: on now, whatever the clock or the rolls say.
function M.HumanCall(S, secs)
	local r = M.Rec(S.team)
	r.never, r.restAt, r.human = false, nil, true
	r.call = S.t + (secs or knob("order_rosh_time", 90))
	return r
end

-- Steps out of Roshan: the one he is hitting when low (a support sooner), anyone very low.
function M.StepOut(a)
	if not a.alive then return false end
	local sup = a.pos >= 4
	if a.hpPct < (sup and knob("rosh_min_hp_sup", 0.3) or knob("rosh_min_hp", 0.2)) then return true end
	if a.hpPct >= (sup and knob("rosh_tank_hp_sup", 0.6) or knob("rosh_tank_hp", 0.4)) then return false end
	-- someone on the team sees whom he is hitting
	local r = M.Rec(a.unit:GetTeam())
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and m:IsAlive() then
			local u = roshanOf(m)
			if u ~= nil and u:GetAttackTarget() == a.unit then return true end
		end
	end
	return false
end

return M
