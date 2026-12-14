-- Tests for the role layer after the lane (kl/roles/late.lua and where pos1..pos5 and vision.lua call it). One or
-- more per rule id in late.lua's header, each with its kl_lt_* knob off as well. test_late.py runs them on LuaJIT 2.1
-- and Lua 5.1 in the core roles' test world (roles_env.lua).
local E = require("roles_env")
local V = E.V
local K = E.K
local check = E.check
rawset(_G, "GetItemStockCount", function() return 2 end)
local CC = require("bots/kl/roles/cores")
local S = require("bots/kl/roles/support")
local Vi = require("bots/kl/roles/vision")
local LT = require("bots/kl/roles/late")
local P1 = require("bots/kl/roles/pos1")
local P3 = require("bots/kl/roles/pos3")
local P5 = require("bots/kl/roles/pos5")
local T = {}

local function reset(o) E.reset(o) S.Reset() end
local function knobOff(name) E.C.KuroKnobs["kl_lt_" .. name] = 0 end
-- a ctx with the team brain's state: o.ahead, o.behind, o.obj (place)
local function ctxWith(o)
	reset({ time = o.time or 1600 })
	local ctx = E.ctx({ pos = o.pos or 1, loc = o.loc or V(0, -3000, 0), level = 16, skill = o.skill, melee = o.melee })
	ctx.me.dmg, ctx.me.aps = 150, 0.8
	local St = { ahead = o.ahead or false, behind = o.behind or false, obj = o.obj and { kind = "tower", loc = o.obj } or nil }
	ctx.teamMod = { State = function() return St end }
	return ctx
end
local function setTime(ctx, t) E.T.time = t ctx.t = t end

T["LT-NEAROBJ ahead from 25:00: a core farms near the team's next objective, and does not split push"] = function()
	local ctx = ctxWith({ ahead = true, obj = V(3000, 3000, 0) })
	E.camp(2, "large", V(1500, 1200, 0), 1)       -- near the objective
	E.camp(2, "large", V(-4000, -5000, 0), 2)     -- far from it
	local route = P1.FarmRoute(ctx)
	check(#route >= 1, "a route")
	for _, st in ipairs(route) do check(E.dist(st.loc, V(3000, 3000, 0)) <= 4500, "only near the objective") end
	check(LT.NoSplit(ctx), "no split push while grouping")
	-- before 25:00: anywhere
	local c2 = ctxWith({ ahead = true, obj = V(3000, 3000, 0), time = 1300 })
	E.camp(2, "large", V(1500, 1200, 0), 1)
	E.camp(2, "large", V(-4000, -5000, 0), 2)
	local far = false
	for _, st in ipairs(P1.FarmRoute(c2)) do if E.dist(st.loc, V(3000, 3000, 0)) > 4500 then far = true end end
	check(far, "before 25:00 the whole map")
	local c3 = ctxWith({ ahead = true, obj = V(3000, 3000, 0) })
	E.camp(2, "large", V(1500, 1200, 0), 1)
	E.camp(2, "large", V(-4000, -5000, 0), 2)
	knobOff("nearobj")
	local far3 = false
	for _, st in ipairs(P1.FarmRoute(c3)) do if E.dist(st.loc, V(3000, 3000, 0)) > 4500 then far3 = true end end
	check(far3 and not LT.NoSplit(c3), "knob off")
end
T["LT-BEHIND behind: our side only, no split, no space push past the middle"] = function()
	local ctx = ctxWith({ behind = true, time = 1300 })
	E.T.fronts[K.LANE_BOT] = { loc = V(3000, -6200, 0), amount = 0.58 }
	E.T.fronts[K.LANE_MID] = { loc = V(-1500, -1500, 0), amount = 0.4 }
	E.T.fronts[K.LANE_TOP] = { loc = V(-6200, 3000, 0), amount = 0.58 }
	E.camp(2, "large", V(-3000, -3500, 0), 1)
	local route = P1.FarmRoute(ctx)
	for _, st in ipairs(route) do check(CC.Depth(ctx, st.loc) <= 0.5 and st.lane ~= K.LANE_BOT, "nothing deep") end
	check(LT.NoSplit(ctx), "no split")
	local c2 = ctxWith({ behind = true, time = 1300, pos = 3 })
	knobOff("behind")
	check(not LT.NoSplit(c2), "knob off")
end
local function groupScene(o)
	local ctx = ctxWith({ pos = 5, loc = V(-4000, -4000, 0), time = o.time or 1600, ahead = o.ahead, behind = o.behind })
	E.ally(ctx, { pos = 1, loc = V(0, 0, 0) })
	E.ally(ctx, { pos = 2, loc = V(300, 200, 0) })
	E.ally(ctx, { pos = 4, loc = V(-200, 300, 0) })
	E.ally(ctx, { pos = 3, loc = V(5000, -5500, 0) })     -- the lonely one, far out
	return ctx
end
T["LT-GROUP from 25:00 a support follows the group, not the loneliest core"] = function()
	local ctx = groupScene({})
	local f = LT.GroupFollow(ctx)
	check(f ~= nil and f.kind == "follow" and f.target == ctx.W.allies[211].unit, "follows the carry by the group")
	local out = {}
	P5.NewTask(ctx, out)
	local found = false
	for _, it in ipairs(out) do if it.rule == "group" then found = true end end
	check(found, "pos 5 proposes it")
	check(LT.GroupFollow(groupScene({ time = 1300 })) == nil, "before 25:00: escort as before")
	check(LT.GroupFollow(groupScene({ time = 1300, behind = true })) ~= nil, "behind: already from the behind read")
	local c2 = groupScene({})
	knobOff("group")
	check(LT.GroupFollow(c2) == nil, "knob off")
end
T["LT-ALONE no support task deep on their side with none of us near"] = function()
	local ctx = groupScene({})
	check(not LT.TaskOk(ctx, V(4000, 4500, 0), "stack"), "deep and alone: no")
	check(LT.TaskOk(ctx, V(600, 500, 0), "stack"), "by the group: yes")
	check(LT.TaskOk(ctx, V(-4500, -4200, 0), "stack"), "our side: yes")
	check(LT.TaskOk(groupScene({ time = 1300 }), V(4000, 4500, 0), "stack"), "before 25:00: as before")
	local c2 = groupScene({})
	knobOff("alone")
	check(LT.TaskOk(c2, V(4000, 4500, 0), "stack"), "knob off")
end
T["LT-WARDFRONT observers go by the group or the objective, not deep and alone"] = function()
	local ctx = groupScene({})
	check(not LT.TaskOk(ctx, V(4500, 2500, 0), "obs"), "deep, away from the group")
	check(LT.TaskOk(ctx, V(1800, 1500, 0), "obs"), "in front of the group")
	local c2 = groupScene({ ahead = true })
	c2.teamMod = { State = function() return { ahead = true, obj = { kind = "tower", loc = V(4500, 2900, 0) } } end }
	check(LT.TaskOk(c2, V(4500, 2500, 0), "obs"), "at the objective")
	local c3 = groupScene({})
	knobOff("wardfront")
	knobOff("alone")
	check(LT.TaskOk(c3, V(4500, 2500, 0), "obs"), "knob off")
end
T["LT-WARDCAST a ward that will not go down at the spot is given up and marked"] = function()
	local ctx = groupScene({})
	local spot = V(-3900, -3900, 0)
	ctx.act = { item = function() return false end, safeMove = function() return true end, cast = function() return false end }
	local it = { data = { loc = spot, item = "item_ward_observer", kind = "obs" } }
	local r
	for i = 0, 50 do
		setTime(ctx, 1600 + i * 0.1)
		r = Vi.WardAct(ctx, it)
		if r == false then break end
	end
	check(r == false and E.T.time < 1605.5, "given up after about 4 s: " .. E.T.time)
	check(S.team(ctx).badWard and S.team(ctx).badWard["-3900:-3900"] ~= nil, "marked for the team")
end
T["LT-FARMCLOCK from 20:00 every 5 minutes: last hits a minute and where the time went"] = function()
	local ctx = ctxWith({ time = 1200 })
	ctx.bot.IsAlive = function() return true end
	ctx.mem.intent = { kind = "farm" }
	for i = 0, 301 do
		setTime(ctx, 1200 + i)
		ctx.bot._lh = math.floor(i / 10)
		if i > 200 then ctx.mem.intent = { kind = "fight" } end
		LT.FarmClock(ctx)
	end
	check(E.noted("KLT p1 farm 20-25 lh 6.0/m"), "the line")
	check(E.noted("farm 67%") and E.noted("fight 33%"), "time shares")
end
T["LT-DISCIPLINE every rule id in the header has a test; no Action_*, no math.random"] = function()
	local f
	for p in package.path:gmatch("[^;]+") do
		f = io.open((p:gsub("%?", "bots/kl/roles/late")), "r")
		if f then break end
	end
	local src = f:read("*a")
	f:close()
	check(not src:find("Action_", 1, true) and not src:find("math.random", 1, true), "no orders, no random")
	local head = src:sub(1, (src:find("local U =", 1, true)))
	local names = {}
	for k in pairs(T) do names[#names + 1] = k end
	local all = table.concat(names, " ")
	for id in head:gmatch("LT%-[A-Z]+") do check(all:find(id, 1, true) ~= nil, "no test for " .. id) end
end

return T
