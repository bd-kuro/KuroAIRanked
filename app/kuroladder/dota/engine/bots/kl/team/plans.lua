-- KuroLadder engine, team brain: the team's plan. One plan at a time per team, made by the caller (coord.lua) once a
-- team tick: Roshan, a defence (of an outer building, or of the base, which is never given up), a siege to finish
-- (the old group rule), a tower taken together after a pick or for tempo at 20-30, a pick-off or a smoke (gank.lua).
-- Each bot decides once per plan whether it follows (Coord.Joins) and acts on it after it has heard it
-- (Coord.Heard). A weaker caller drops a plan that has gone later. Ported from kuro/skill.lua PlanThink (script 3.1).
local U = require(GetScriptDirectory() .. "/kl/util")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local Obj = require(GetScriptDirectory() .. "/kl/team/objective")
local Rosh = require(GetScriptDirectory() .. "/kl/team/roshan")
local M = {}
local max, min, floor = math.max, math.min, math.floor
local knob, slope = U.knob, Coord.slope
local NAME = St.LANE_NAME
local GOAL_CODE = { roshan = 1, push = 2, tempo = 3, siege = 4, gank = 5, smoke = 6, defend = 7, base = 8 }
-- the interface's plan kinds (INTERFACES.md 7.3)
M.KIND = { roshan = "roshan", push = "push", tempo = "push", siege = "group", gank = "gank", smoke = "smoke", defend = "defend", base = "defend",
	highground = "highground", closeout = "closeout" }

local function rec(S)
	local tm = St.Mem(S.team)
	tm.plans = tm.plans or { n = 0, look = {} }
	return tm.plans
end
function M.Get(S)
	local r = rec(S)
	local p = r.plan
	if p ~= nil and p.expires ~= nil and S.t > p.expires then r.plan = nil return nil end
	return p
end
local function announce(S, p)
	Obj.Note(S, "KLP " .. p.goal .. (p.lane and (" " .. (NAME[p.lane] or "?")) or "") .. ": " .. (p.why or ""), Obj.PING.plan, (GOAL_CODE[p.goal] or 0) * 10 + (p.lane or 0))
end
function M.Make(S, goal, lane, secs, why, silent)
	local r = rec(S)
	r.n = r.n + 1
	local p = { id = r.n, goal = goal, kind = M.KIND[goal] or goal, lane = lane, made = S.t, since = S.t, expires = secs and (S.t + secs) or nil,
		members = {}, why = why, caller = S.caller and S.caller:GetPlayerID() or nil }
	if p.expires then p["until"] = p.expires end
	if lane ~= nil then p.loc = S.frontLoc[lane] end
	r.plan = p
	if not silent then announce(S, p) end
	return p
end
function M.Drop(S, why, quiet)
	local r = rec(S)
	local p = r.plan
	if p == nil then return end
	r.plan = nil
	if not quiet and knob("trace", 0) == 1 then Obj.Note(S, "KLP drop " .. p.goal .. ": " .. tostring(why), nil, nil) end
end

-- The caller looks once a team tick: drops a plan that has gone (later for a weaker caller) and makes the next one.
function M.Think(S, gank)
	if knob("plans", 1) ~= 1 or S.caller == nil then return nil end
	local r = rec(S)
	local t, s = S.t, S.callSkill
	local p = M.Get(S)
	local rr = Rosh.Rec(S.team)
	local glane = Obj.GroupLane(S)
	local react = knob("plan_hold", 3) + (1 - s) * knob("plan_react", 8)
	-- a pick-off or a smoke is the team's plan while it runs (gank.lua ends it); the Aegis does not wait for one
	-- (S2, 6200: a gank at 28:02 kept the team that had just taken the Aegis from ever making its siege)
	-- the base comes first, before a pick-off too (W1)
	if gank ~= nil and knob("defend", 1) == 1 then
		local dl0, _, _, base0 = Obj.Threatened(S)
		if dl0 ~= nil and base0 then
			require(GetScriptDirectory() .. "/kl/team/gank").Finish(S, "the base")
			gank = nil
		end
	end
	if gank ~= nil then
		if p == nil or (p.goal ~= "gank" and p.goal ~= "smoke") then
			if p == nil or p.goal == "push" or p.goal == "tempo" then
				p = M.Make(S, gank.smoke and "smoke" or "gank", nil, (gank.till - t) + 5, gank.smoke and "smoke" or "one alone", true)
				p.members, p.loc = gank.plan.members, gank.loc
				announce(S, p)
			end
		else
			p.loc = gank.loc
		end
		if not (S.aegis and knob("plan_aegis_first", 1) == 1) then return M.Get(S) end
	elseif p ~= nil and (p.goal == "gank" or p.goal == "smoke") then
		M.Drop(S, "gank over") p = nil
	end
	if p ~= nil and p.goal == "roshan" then
		if rr.call == nil and rr.latch == nil then M.Drop(S, "roshan over") p = nil else
			-- the base is never given up for Roshan (unless he is being killed)
			local dl, dloc, dn, base = Obj.Threatened(S)
			if not (dl ~= nil and base and rr.latch == nil) then return p end
		end
	end
	-- defending: they are at one of our buildings; before a push of our own (not before Roshan or a siege), and the
	-- base before anything but Roshan being killed (W1)
	if knob("defend", 1) == 1 and t >= 60 * knob("def_from", 12) then
		local dl, dloc, dn, base = Obj.Threatened(S)
		if p ~= nil and (p.goal == "defend" or p.goal == "base") then
			if dl ~= nil then p.loc, p.lane, p.badSince = dloc, dl, nil return p end
			p.badSince = p.badSince or t
			if t - p.badSince > react then M.Drop(S, "they left") p = nil else return p end
		end
		if dl ~= nil and rr.latch == nil and (base or rr.call == nil)
		and (p == nil or p.goal == "push" or p.goal == "tempo" or (base and p.goal ~= "defend")) then
			local pl = M.Make(S, base and "base" or "defend", dl, knob("def_time", 60), dn .. " of theirs at our " .. (base and "base" or "building"))
			pl.loc, pl.behind = dloc, S.behind
			if base then rr.call = nil end
			return pl
		end
	end
	if rr.call ~= nil or rr.latch ~= nil then
		if p == nil or p.goal ~= "roshan" then
			p = M.Make(S, "roshan", nil, max(10, (rr.call or t) - t) + knob("rosh_max", 100) + 10, "alive " .. S.mine .. "v" .. S.theirs, true)
			p.loc = Rosh.Pit(S)
			if rr.human then p.all = true end
			if S.caller then p.members[S.caller:GetPlayerID()] = { on = true, at = t } end
			announce(S, p)
		end
		return p
	end
	-- A siege is an event, not a state: it lasts plan_siege_time (with the Aegis, while the Aegis is held), and the
	-- next one waits plan_siege_gap (150 s at the bottom to 105 at the top).
	if glane ~= nil then
		local aegis = S.aegis or (knob("end_open", 1) == 1 and S.t4sDown)      -- (no spacing at the Ancient either)
		if p ~= nil and p.goal == "siege" then
			p.lane, p.loc, p.badSince = glane, S.frontLoc[glane], nil
			return p
		end
		local nextAt = r.look.siege
		if aegis or nextAt == nil or t >= nextAt then
			local secs = (not aegis) and knob("plan_siege_time", 75) or nil
			p = M.Make(S, "siege", glane, secs, (aegis and "aegis, " or "") .. "group " .. (NAME[glane] or "?"))
			r.look.siege = t + (secs or 0) + slope("plan_siege_gap", 150, 105, s)
			return p
		end
	elseif p ~= nil and p.goal == "siege" then
		-- held a few seconds (longer for a weaker caller) before it is called off (P2: sieges lasted 3 s)
		p.badSince = p.badSince or t
		if t - p.badSince > react + knob("plan_siege_hold", 8) then M.Drop(S, "group over") p = nil else return p end
	end
	-- Roshan: the caller may call him now (roshan.lua)
	local called = Rosh.MaybeCall(S, p)
	if called then
		p = M.Make(S, "roshan", nil, (rr.call - t) + knob("rosh_max", 100) + 10, "alive " .. S.mine .. "v" .. S.theirs)
		p.loc = Rosh.Pit(S)
		if S.caller then p.members[S.caller:GetPlayerID()] = { on = true, at = t } end
		return p
	end
	local lane, kind = Obj.PushWanted(S)
	if p ~= nil then
		if lane == p.lane and kind ~= nil then p.badSince = nil return p end
		-- follow-through: a tempo plan runs its time and a push plan at least plan_push_min s, while the team is not
		-- outnumbered and its tower still stands (S2: tempo plans were dropped after 20 s when the minute's roll changed,
		-- and no T2 fell from 25 to 53)
		if (p.goal == "tempo" or p.goal == "push") and p.lane ~= nil and S.outer[p.lane] ~= nil and knob("plan_follow", 1) == 1
		and S.mine >= S.theirs and (p.goal == "tempo" or t - p.made < knob("plan_push_min", 45)) then return p end
		-- a plan is given the time to get there (the third-nearest's walk) before it can be dropped
		if p.lane ~= nil and p.walkUntil == nil then p.walkUntil = p.made + St.Travel(S, S.frontLoc[p.lane]) end
		if p.walkUntil ~= nil and t < p.walkUntil and knob("plan_walk_hold", 1) == 1 then return p end
		p.badSince = p.badSince or t
		if t - p.badSince > react then M.Drop(S, "no longer on") end
		return M.Get(S)
	end
	if lane == nil then r.look.wait = nil return nil end
	if r.look.wait ~= nil and t < r.look.wait then return nil end
	-- not every chance becomes a plan: the caller sees it, or not
	if kind == "push" then
		local roll = ((floor(t) * 3571 + S.team * 197 + 7) % 1000) / 1000
		if roll >= slope("obj_team", 0.5, 0.95, s) then r.look.wait = t + 60 return nil end
	end
	p = M.Make(S, kind, lane, kind == "tempo" and knob("plan_tempo_time", 75) or knob("plan_push_time", 120), kind == "push" and "after a pick" or "tempo")
	return p
end

return M
