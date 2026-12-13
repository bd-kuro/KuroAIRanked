-- KuroLadder engine, team brain: map control. Two things a team does with what it knows of the map:
--   * the missing: with three or more of them unseen (as this bot knows it: its own view, its own looks at the
--     minimap), a bot alone deep in their half comes back toward its team instead of being the pick-off it would hunt
--     itself. A weak player looks at the map less often and tracks fewer heroes (rating.lua glance / trackN), so it
--     notices later or not at all; a greedy one stays a little longer;
--   * vision where the team plays next: an observer goes ahead of the team's objective. Among the free spots Open
--     Hyper AI's ward utility knows (or a few fallbacks), the one that minimises the support's walk + obj_ward_w (0 at
--     the bottom .. 1.5 at the top) x the spot's distance to the objective's approach (the objective pulled
--     obj_ward_back toward our side). Ported from kuro/support.lua WardSpot (script 3.1).
local U = require(GetScriptDirectory() .. "/kl/util")
local World = require(GetScriptDirectory() .. "/kl/world")
local Threat = require(GetScriptDirectory() .. "/kl/threat")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local M = {}
local max, min = math.max, math.min
local knob, slope = U.knob, Coord.slope

-- ------------------------------------------------------------------------------------------------ the missing
function M.Missing(ctx, S)
	if knob("map_missing", 1) ~= 1 or S.t < 60 * knob("map_from", 10) then return nil end
	local n = World.Missing(ctx)
	local per = ctx.P or {}
	local need = knob("map_missing_n", 3) + (((per.greed or 0.5) > 0.7) and 1 or 0)
	if n < need then return nil end
	for _, a in ipairs(ctx.allies) do
		if U.dist(a.loc, ctx.me.loc) < knob("map_alone", 1500) then return nil end
	end
	local depth = Threat.Depth(ctx, ctx.me.loc)
	if depth < knob("map_deep", 0.55) then return nil end
	-- toward the nearest of the team, else home
	local to, bd = nil, nil
	for _, a in ipairs(S.allies) do
		if a.alive and a.pid ~= ctx.pid then
			local d = U.dist(a.loc, ctx.me.loc)
			if bd == nil or d < bd then to, bd = a.loc, d end
		end
	end
	if to == nil or Threat.Depth(ctx, to) > depth then to = ctx.base end
	if to == nil then return nil end
	return { kind = "hold", score = knob("map_missing_want", 0.62), src = "team", ttl = 3, loc = U.toward(ctx.me.loc, to, min(2500, U.dist(ctx.me.loc, to))),
		why = "map: " .. n .. " missing, alone deep" }
end

-- ------------------------------------------------------------------------------------------------ vision
local FALLBACK = nil
local function fallbackSpots()
	if FALLBACK == nil then
		-- river and jungle-entrance spots used on 7.3x-7.4x maps (Open Hyper AI's lists hold the full set)
		FALLBACK = {}
		for _, p in ipairs({ { -1615, -122 }, { -249, -1046 }, { 1141, -458 }, { -2159, 1987 }, { 3097, -4069 }, { -4014, 2569 },
			{ 2255, -1892 }, { -2606, 1702 }, { 1067, -2554 }, { -416, 224 } }) do
			FALLBACK[#FALLBACK + 1] = { location = Vector(p[1], p[2], 0) }
		end
	end
	return FALLBACK
end
function M.Spots(bot)
	local ok, WU = pcall(require, GetScriptDirectory() .. "/FunLib/aba_ward_utility")
	if ok and type(WU) == "table" and WU.GetAvailabeObserverWardSpots then
		local ok2, spots = pcall(WU.GetAvailabeObserverWardSpots, bot)
		if ok2 and type(spots) == "table" and next(spots) ~= nil then return spots end
	end
	return fallbackSpots()
end
function M.WardSpot(S, a, s, spots)
	if knob("obj_wards", 1) ~= 1 or type(spots) ~= "table" then return nil end
	local o = St.Mem(S.team).obj
	if o == nil or o.loc == nil or S.ourAncientLoc == nil then return nil end
	local w = slope("obj_ward_w", 0, 1.5, s)
	local home = S.ourAncientLoc
	local dx, dy = home.x - o.loc.x, home.y - o.loc.y
	local len = max(1, math.sqrt(dx * dx + dy * dy))
	local back = min(knob("obj_ward_back", 1500), len)
	local ax, ay = o.loc.x + dx / len * back, o.loc.y + dy / len * back
	local tm = St.Mem(S.team)
	tm.wards = tm.wards or {}
	local best, bestV = nil, 1e12
	for _, spot in pairs(spots) do
		local loc = type(spot) == "table" and spot.location or nil
		if loc ~= nil then
			local d = U.dist(a.loc, loc)
			local fresh = false
			for _, wd in ipairs(tm.wards) do
				if S.t - wd.at < knob("ward_life", 360) and U.dist(wd.loc, loc) < knob("ward_apart", 1600) then fresh = true end
			end
			if d <= knob("obj_ward_reach", 3200) and not fresh then
				local v = d + w * math.sqrt((loc.x - ax) ^ 2 + (loc.y - ay) ^ 2)
				if v < bestV then best, bestV = spot, v end
			end
		end
	end
	return best
end
local function holds(bot, name)
	local slot = bot:FindItemSlot(name)
	return slot ~= nil and slot >= 0 and slot <= 5
end
-- A support with an observer in hand plants it ahead of the objective (a "nice to have": a role's own ward plan or
-- anything pressing wins).
function M.Ward(ctx, S)
	if ctx.pos < 4 or not holds(ctx.bot, "item_ward_observer") then return nil end
	if #ctx.foes > 0 then return nil end
	local a = S.byPid[ctx.pid]
	if a == nil then return nil end
	local s = Coord.Skill(ctx.bot)
	local spot = M.WardSpot(S, a, s, M.Spots(ctx.bot))
	if spot == nil then return nil end
	local loc = spot.location
	local tm = St.Mem(S.team)
	return { kind = "custom", score = knob("ward_want", 0.45), src = "team", ttl = 3, loc = loc, why = "ward ahead of the objective",
		act = function(c, it)
			if U.dist(c.me.loc, loc) > 500 then return c.act.safeMove(loc) end
			local r = c.act.item("item_ward_observer", { on = "point", loc = loc, why = "ward" })
			if r == "cast" then tm.wards[#tm.wards + 1] = { loc = loc, at = DotaTime() } end
			return r ~= nil
		end }
end

return M
