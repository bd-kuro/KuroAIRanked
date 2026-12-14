-- KuroLadder engine: the role layer after the lane (review 15, F19a: the game that never ended). The team brain makes
-- the calls (objective, Roshan, high ground, fights); this file makes each role's own choices fit them.
--
-- Rules (tests in tests/lua/late_tests.lua; knob kl_lt_<name>, all off with kl_late 0):
--   LT-NEAROBJ (nearobj)   from 25:00 with the team ahead, a core farms only near the team's next objective (or the
--                          group when there is none), so it is there when the call comes; no split push meanwhile
--   LT-BEHIND (behind)     the team behind (the scoreboard, team state): cores farm their own side (nothing deeper
--                          than kl_lt_behind_depth), no split push, no space push past the middle
--   LT-GROUP (group)       from 25:00 (from the behind read when behind) a support stays with the group: it follows the
--                          core nearest the biggest cluster of our heroes instead of escorting the loneliest one
--   LT-ALONE (alone)       from then a support's task (ward, sentry, stack, shrine, lotus) goes only where one of us is
--                          within kl_lt_alone_r, or on our own side
--   LT-WARDFRONT (wardfront) its observers go in front of the group: within kl_lt_ward_r of the group or the objective
--   LT-WARDCAST (wardcast) a ward that cannot be put down at the spot within kl_lt_ward_cast_s is given up (vision.lua)
--   LT-FARMCLOCK (farmclock) from 20:00 a core writes every 5 minutes its last hits a minute and where its time went
-- Rating: these follow the team's read (team/state.lua, made by the caller's view) and the existing support curves;
-- a low-rated support still wanders when its own rolls say so (S.CURVE missingCare, sacrifice).
local U = require(GetScriptDirectory() .. "/kl/util")
local CC = require(GetScriptDirectory() .. "/kl/roles/cores")
local LT = {}
local max, min, floor = math.max, math.min, math.floor

function LT.on(name) return U.knob("kl_late", 1) == 1 and U.knob("kl_lt_" .. name, 1) == 1 end
function LT.mem(ctx)
	local m = ctx.mem.late
	if m == nil then m = { every = {} } ctx.mem.late = m end
	return m
end
function LT.note(ctx, key, text, every)
	if not U.every(LT.mem(ctx), "n_" .. key, every or 20) then return end
	U.note(ctx.bot, ("KLT p" .. tostring(ctx.pos or 0) .. " " .. text):sub(1, 99))
end

-- the team's state (team/state.lua through the team brain), or nil
function LT.State(ctx)
	local T = ctx.teamMod
	if T == nil then
		local ok, m = pcall(require, GetScriptDirectory() .. "/kl/team/init")
		T = ok and type(m) == "table" and m or nil
	end
	if T == nil or T.State == nil then return nil end
	local ok, S = pcall(T.State)
	if ok and type(S) == "table" then return S end
	return nil
end
-- "ahead" "behind" "even" (the team brain's scoreboard read), "early" before kl_lt_from for the ahead rules
function LT.Phase(ctx)
	local t = ctx.t or DotaTime()
	local S = LT.State(ctx)
	if S ~= nil and S.behind then return "behind" end
	if t < U.knob("kl_lt_from", 1500) then return "early" end
	if S ~= nil and S.ahead then return "ahead" end
	return "even"
end

-- The biggest cluster of our living heroes (team blackboard): its centre and size; self counted.
function LT.Group(ctx)
	local list = {}
	for _, a in pairs((ctx.W and ctx.W.allies) or {}) do
		if a.alive and a.loc ~= nil then list[#list + 1] = a end
	end
	local r = U.knob("kl_lt_group_r", 1800)
	local best, bn
	for _, a in ipairs(list) do
		local n = 0
		for _, b in ipairs(list) do if U.dist(a.loc, b.loc) <= r then n = n + 1 end end
		if bn == nil or n > bn then best, bn = a, n end
	end
	if best == nil then return nil, 0 end
	local x, y, n = 0, 0, 0
	for _, b in ipairs(list) do
		if U.dist(best.loc, b.loc) <= r then x, y, n = x + b.loc.x, y + b.loc.y, n + 1 end
	end
	return Vector(x / n, y / n, 0), n
end
-- where the team is going next: the called plan's place, else the team brain's objective place
function LT.ObjLoc(ctx)
	local plan = ctx.W and ctx.W.plan
	if plan ~= nil and plan.loc ~= nil then return plan.loc end
	local S = LT.State(ctx)
	if S ~= nil and S.obj ~= nil and S.obj.loc ~= nil then return S.obj.loc end
	return nil
end

-- ------------------------------------------------------------------------------------------------ cores
-- LT-NEAROBJ / LT-BEHIND: options for the farm route (cores.lua CC.Route).
function LT.RouteOpts(ctx, opt)
	opt = opt or {}
	local ph = LT.Phase(ctx)
	if ph == "behind" and LT.on("behind") then
		opt.deep = false
		opt.maxDepth = U.knob("kl_lt_behind_depth", 0.5)
		opt.maxWaveDepth = min(opt.maxWaveDepth or 0.62, U.knob("kl_lt_behind_wave", 0.5))
		opt.why = "behind: our side"
	elseif ph == "ahead" and LT.on("nearobj") then
		local near = LT.ObjLoc(ctx) or LT.Group(ctx)
		if near ~= nil then
			opt.near, opt.nearR = near, U.knob("kl_lt_obj_r", 4500)
			opt.why = "ahead: near the objective"
		end
		-- ahead, a wave a bit deeper is still ours to take
		opt.maxWaveDepth = max(opt.maxWaveDepth or 0.62, U.knob("kl_lt_ahead_wave", 0.7))
	end
	return opt
end
-- no split push (and no space push past the middle) while the team groups (ahead) or defends (behind)
function LT.NoSplit(ctx)
	local ph = LT.Phase(ctx)
	if ph == "behind" and LT.on("behind") then return true, "behind" end
	if ph == "ahead" and LT.on("nearobj") then return true, "grouping" end
	return false
end

-- LT-FARMCLOCK: from 20:00, every 5 minutes: last hits a minute and the share of time by intent kind.
function LT.FarmClock(ctx)
	if not LT.on("farmclock") or (ctx.pos or 5) > 3 then return end
	local t = ctx.t or DotaTime()
	local from = U.knob("kl_lt_clock_from", 1200)
	if t < from then return end
	local m = LT.mem(ctx)
	local last = m.clockAt
	m.clockAt = t
	m.kinds = m.kinds or {}
	if last ~= nil and t > last then
		local it = ctx.mem.intent
		local k = it and (it.kind == "custom" and (it.modeKind or "custom") or it.kind) or "none"
		if not ctx.bot:IsAlive() then k = "dead" end
		m.kinds[k] = (m.kinds[k] or 0) + min(2, t - last)
	end
	local lh = CC.call(ctx.bot, "GetLastHits") or 0
	m.lh0 = m.lh0 or lh
	m.mark = m.mark or from
	if t >= m.mark + 300 then
		local total = 0
		for _, v in pairs(m.kinds) do total = total + v end
		local parts = {}
		for k, v in pairs(m.kinds) do if v >= 0.05 * total then parts[#parts + 1] = string.format("%s %d%%", k, floor(100 * v / max(1, total) + 0.5)) end end
		table.sort(parts)
		local rate = (lh - m.lh0) / 5
		LT.note(ctx, "clock" .. m.mark, string.format("farm %d-%d lh %.1f/m: %s", m.mark / 60, m.mark / 60 + 5, rate, table.concat(parts, " ")), 1)
		if ctx.stats then ctx.stats.ltLhRate = ctx.stats.ltLhRate or {} ctx.stats.ltLhRate[#ctx.stats.ltLhRate + 1] = rate end
		m.mark, m.lh0, m.kinds = m.mark + 300, lh, {}
	end
end

-- ------------------------------------------------------------------------------------------------ supports
local function groupTime(ctx)
	local ph = LT.Phase(ctx)
	return ph == "behind" or ph == "ahead" or ph == "even"
end
-- LT-GROUP: follow the core nearest the biggest cluster of ours (stand behind it), or nil when already there.
function LT.GroupFollow(ctx)
	if not LT.on("group") or not groupTime(ctx) then return nil end
	local g, n = LT.Group(ctx)
	if g == nil or n < 2 then return nil end
	local best, bd
	for pid, a in pairs((ctx.W and ctx.W.allies) or {}) do
		if pid ~= ctx.pid and a.alive and a.unit ~= nil and a.loc ~= nil and (a.pos or 9) <= 3 then
			local d = U.dist(a.loc, g)
			if bd == nil or d < bd then best, bd = a, d end
		end
	end
	if best == nil or U.dist(ctx.me.loc, best.loc) < U.knob("kl_lt_follow_near", 900) then return nil end
	return { kind = "follow", target = best.unit, score = U.knob("kl_lt_follow_score", 0.5), src = "role", ttl = 2, rule = "group",
		why = string.format("p%d with the group (%d): follow %s", ctx.pos, n, tostring(best.pid)), data = { dist = U.knob("kl_lt_follow_dist", 600) } }
end
-- LT-ALONE / LT-WARDFRONT: may the support go to `loc` for this task now?
function LT.TaskOk(ctx, loc, kind)
	if loc == nil or not groupTime(ctx) then return true end
	if LT.on("wardfront") and kind == "obs" then
		local near = LT.Group(ctx)
		local obj = LT.ObjLoc(ctx)
		local r = U.knob("kl_lt_ward_r", 2600)
		if (near ~= nil and U.dist(loc, near) <= r) or (obj ~= nil and U.dist(loc, obj) <= r) then return true end
		if CC.Depth(ctx, loc) <= U.knob("kl_lt_own_side", 0.42) then return true end
		LT.note(ctx, "wardfar", string.format("no ward at (%d,%d): away from the group", floor(loc.x), floor(loc.y)), 20)
		return false
	end
	if not LT.on("alone") then return true end
	if CC.Depth(ctx, loc) <= U.knob("kl_lt_own_side", 0.42) then return true end
	local r = U.knob("kl_lt_alone_r", 2200)
	for pid, a in pairs((ctx.W and ctx.W.allies) or {}) do
		if pid ~= ctx.pid and a.alive and a.loc ~= nil and U.dist(a.loc, loc) <= r then return true end
	end
	LT.note(ctx, "alone" .. tostring(kind), "no " .. tostring(kind) .. " alone on their side", 20)
	return false
end

return LT
