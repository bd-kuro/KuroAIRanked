-- KuroLadder engine, team brain: the person's orders (13 Dec 2026, Will: "the bots do not listen to pings or read
-- text chat"; "I'd rather mess up my play with bots doing it and it be my fault than nothing ever happen").
-- An order is a team call with a weight (team/init.lua level 6), not an override: it beats farming, the lane and the
-- team's own plans, but a bot still fights what it is in and still runs or heals when it must (orders that walked
-- bots into their deaths were the complaint about the old overlay). Every rating hears it, with no roll.
--   chat (kl_order_call_s, 30 s; a new order replaces the last):
--          "rosh" / "roshan" / "rs"                    -> Roshan, the whole team
--          "push top|mid|bot", "go mid", "top" ...     -> the whole team pushes that lane ("push" alone: the lane
--                                                         the person is in)
--          "back" / "b" / "def" / "defend" / "base"    -> stop pushing, come home
--          "group" / "come" / "with me" / "follow"     -> the whole team comes to the person
--   ping (the bots near the ping, at least kl_order_ping_min of them):
--          on the Roshan pit                           -> Roshan
--          on a building of ours                       -> defend it
--          on a building of theirs                     -> take it
--          a caution (alt) ping                        -> the bots near it back off
--          anywhere in our base                        -> everyone defends the base
--          anywhere else                               -> nothing (a ping on the map is often only "look")
-- One bot answers in team chat ("ok, rosh"), so the person sees it was heard; the same answer is not said again
-- within kl_order_reply_cd. The answer is said by the next bot that thinks (the engine refuses chat from any bot but
-- the one whose script is running, and orders arrive from the chat callback: T2, 13 Dec).
-- kuro/report.lua's chat callback hands the person's lines here (knob kl_orders_own, default 1). With kl_orders_own 0
-- the order is read from kuro/skill.lua's parser instead (one parser for a team with old-base bots on it).
local U = require(GetScriptDirectory() .. "/kl/util")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local M = {}
local knob = U.knob
local max = math.max

local state = { order = nil, seen = nil, poll = nil, said = nil }
function M.Reset() state = { order = nil, seen = nil, poll = nil, said = nil } end
function M.State() return state end
M.WORDS = {
	rosh = "roshan", roshan = "roshan", rs = "roshan", ["rosh now"] = "roshan", ["do rosh"] = "roshan", ["go rosh"] = "roshan",
	back = "back", b = "back", def = "back", defend = "back", base = "back", ["get back"] = "back", ["fall back"] = "back",
	retreat = "back", ["go back"] = "back", ["back up"] = "back", stop = "back",
	group = "group", come = "group", ["with me"] = "group", follow = "group", ["follow me"] = "group", ["group up"] = "group",
	["come here"] = "group", help = "group", push = "push",
}
local LANE_WORDS = nil
local function laneWords()
	if LANE_WORDS == nil then LANE_WORDS = { top = LANE_TOP, mid = LANE_MID, bot = LANE_BOT, bottom = LANE_BOT, middle = LANE_MID } end
	return LANE_WORDS
end

local function humanOf()
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and not m:IsBot() then return m end
	end
	return nil
end
M.Human = humanOf
local function laneNear(team, loc)
	local best, bd = nil, nil
	for _, l in ipairs(St.LANES) do
		local okA, r = pcall(GetAmountAlongLane, l, loc)
		local d = (okA and type(r) == "table" and type(r.distance) == "number") and r.distance or nil
		if d == nil then d = U.dist(GetLaneFrontLocation(team, l, 0), loc) end
		if bd == nil or d < bd then best, bd = l, d end
	end
	return best
end
M.LaneNear = laneNear

local function kuro()
	local S = U.skill()
	if S and S.OrderOf and S.HumanChat and knob("kl_orders_own", 1) == 0 then return S end
	return nil
end
M.Kuro = kuro

-- The bots of our team near loc: everyone alive within `radius`, and at least the `least` nearest alive ones.
-- Returns { [pid] = true }.
function M.Near(loc, radius, least)
	local rows = {}
	for i = 1, 5 do
		local m = GetTeamMember(i)
		if m ~= nil and not m:IsNull() and m:IsBot() and m:IsAlive() then rows[#rows + 1] = { m:GetPlayerID(), U.dist(m:GetLocation(), loc) } end
	end
	table.sort(rows, function(a, b) return a[2] < b[2] end)
	local who, n = {}, 0
	for _, r in ipairs(rows) do
		if r[2] <= radius or n < least then who[r[1]] = true n = n + 1 end
	end
	return who
end

-- The building nearest loc within `radius`, ours or theirs: unit, lane, ours (bool). Buildings are on everyone's map.
local IDS = nil
local function ids()
	if IDS == nil then
		IDS = {}
		local tw, rx = St.Tables()
		for _, l in ipairs(St.LANES) do
			for k = 1, 3 do if tw[l][k] ~= nil then IDS[#IDS + 1] = { "tower", tw[l][k], l } end end
			for k = 1, 2 do if rx[l][k] ~= nil then IDS[#IDS + 1] = { "rax", rx[l][k], l } end end
		end
		pcall(function()
			if TOWER_BASE_1 ~= nil then IDS[#IDS + 1] = { "tower", TOWER_BASE_1, LANE_MID } end
			if TOWER_BASE_2 ~= nil then IDS[#IDS + 1] = { "tower", TOWER_BASE_2, LANE_MID } end
		end)
	end
	return IDS
end
function M.BuildingAt(loc, radius)
	local team = GetTeam()
	local best, bl, bours, bd = nil, nil, nil, nil
	local function consider(u, lane, ours)
		if not St.Standing(u) then return end
		local d = U.dist(u:GetLocation(), loc)
		if d <= radius and (bd == nil or d < bd) then best, bl, bours, bd = u, lane, ours, d end
	end
	for _, side in ipairs({ team, GetOpposingTeam() }) do
		for _, r in ipairs(ids()) do
			local okU, u = pcall(r[1] == "tower" and GetTower or GetBarracks, side, r[2])
			if okU then consider(u, r[3], side == team) end
		end
		local okA, anc = pcall(GetAncient, side)
		if okA then consider(anc, LANE_MID, side == team) end
	end
	return best, bl, bours
end

-- Make an order. kind "roshan" | "push" (lane) | "defend" (lane, o.loc) | "back" | "group".
-- o (optional): loc, target (a building), who ({ [pid] = true }, nil = every bot), src ("chat" | "ping"), secs.
function M.Give(kind, lane, o)
	if knob("orders", 1) ~= 1 then return false end
	o = o or {}
	local t = DotaTime()
	local secs = o.secs or knob("kl_order_call_s", 30)
	local say
	local name = lane and St.LANE_NAME[lane] or nil
	if kind == "roshan" then
		local killed = GetRoshanKillTime()
		if killed ~= nil and killed > 0 and t - killed < 11 * 60 + 5 then
			state.order = { kind = "none", at = t, till = t + 5, say = "rosh is dead" }
			return false
		end
		say = "ok, rosh"
	elseif kind == "push" and lane ~= nil then
		say = "ok, " .. (name or "going")
	elseif kind == "defend" and (lane ~= nil or o.loc ~= nil) then
		say = "ok, def " .. (name or "base")
	elseif kind == "back" then
		say = "ok, back"
	elseif kind == "group" then
		say = "ok, coming"
	else
		return false
	end
	state.order = { kind = kind, lane = lane, loc = o.loc, target = o.target, who = o.who, src = o.src or "chat", at = t, till = t + secs, say = say }
	return true
end

-- Does this order speak to this bot?
function M.For(o, pid)
	if o == nil then return false end
	if o.who == nil then return true end
	return o.who[pid] == true
end

-- What the person typed (kuro/report.lua's chat callback).
function M.HumanChat(text)
	if type(text) ~= "string" then return false end
	local w = string.lower(text):gsub("^%s+", ""):gsub("%s+$", ""):gsub("[%.!%?]+$", "")
	local o = M.WORDS[w]
	if o == "group" then
		local h = humanOf()
		if h == nil then return false end
		return M.Give("group", nil, { src = "chat" })
	end
	if o == "push" then
		local h = humanOf()
		if h == nil then return false end
		return M.Give("push", laneNear(GetTeam(), h:GetLocation()), { src = "chat" })
	end
	if o ~= nil then return M.Give(o, nil, { src = "chat" }) end
	for word, lane in pairs(laneWords()) do
		if w == word or w == "push " .. word or w == "go " .. word or w == "all " .. word or w == "group " .. word or w == word .. " push"
			or w == "def " .. word or w == "defend " .. word then
			if w:sub(1, 3) == "def" then return M.Give("defend", lane, { src = "chat" }) end
			return M.Give("push", lane, { src = "chat" })
		end
	end
	return false
end

-- The person's pings, three times a second.
function M.Pings()
	local t = DotaTime()
	if state.poll ~= nil and t - state.poll < 0.3 and t >= state.poll then return end
	state.poll = t
	if knob("orders", 1) ~= 1 or knob("order_pings", 1) ~= 1 then return end
	local h = humanOf()
	if h == nil then return end
	local okP, pg = pcall(h.GetMostRecentPing, h)
	if not okP or type(pg) ~= "table" or pg.location == nil or type(pg.time) ~= "number" then return end
	if state.seen == nil then state.seen = pg.time return end              -- whatever was pinged before we looked
	if pg.time <= state.seen then return end
	state.seen = pg.time
	local loc = pg.location
	local near, least = knob("kl_order_ping_near", 4000), knob("kl_order_ping_min", 2)
	local anc = GetAncient(GetTeam())
	if U.dist(loc, St.Pit(t)) < knob("order_pit", 1500) then
		return M.Give("roshan", nil, { loc = St.Pit(t), who = M.Near(loc, near, max(least, knob("kl_order_rosh_min", 3))), src = "ping" })
	end
	if pg.normal_ping == false then
		-- (a caution ping is "careful here", not "go home": the bots near it back off for a few seconds)
		return M.Give("back", nil, { loc = loc, who = M.Near(loc, near, 1), src = "ping", secs = knob("kl_order_caution_s", 8) })
	end
	local b, lane, ours = M.BuildingAt(loc, knob("kl_order_ping_bldg", 900))
	if b ~= nil then
		local bl = b:GetLocation()
		if ours then
			-- (a building in our base: everyone, as for any ping in the base)
			if anc ~= nil and U.dist(bl, anc:GetLocation()) < knob("order_base", 3500) then return M.Give("defend", nil, { loc = bl, target = b, src = "ping" }) end
			return M.Give("defend", lane, { loc = bl, target = b, who = M.Near(bl, near, least), src = "ping" })
		end
		return M.Give("push", lane, { loc = bl, target = b, who = M.Near(bl, near, least), src = "ping" })
	end
	if anc ~= nil and U.dist(loc, anc:GetLocation()) < knob("order_base", 3500) then
		return M.Give("defend", nil, { loc = anc:GetLocation(), src = "ping" })
	end
	return false
end
-- A bot the order speaks to that cannot obey it (low, or in a fight) says so in team chat: once per bot and order,
-- at most kl_order_cant_max bots an order, never before the order's own answer is out (knob kl_order_cant 0: never).
function M.Cant(bot, o, text)
	if o == nil or o.say ~= nil or knob("kl_order_cant", 1) ~= 1 or bot == nil or not bot:IsBot() or not bot:IsAlive() then return false end
	local c = o.cant
	if c == nil then c = { n = 0 } o.cant = c end
	local pid = bot:GetPlayerID()
	if c[pid] or c.n >= knob("kl_order_cant_max", 2) then return false end
	c[pid], c.n = true, c.n + 1
	pcall(bot.ActionImmediate_Chat, bot, text, false)
	U.note(bot, "KLU cant " .. tostring(o.kind) .. ": " .. text)
	return true
end

-- The order in force for this team (a bot of the team reads it on its decision tick, and speaks a pending answer),
-- or nil. M.For(o, pid) says whether it speaks to that bot.
function M.Current(bot)
	local K = kuro()
	if K ~= nil then
		local ok, o = pcall(K.OrderOf, bot)
		if ok and type(o) == "table" then return o end
		return nil
	end
	pcall(M.Pings)
	local o = state.order
	if o == nil then return nil end
	if o.say ~= nil and bot ~= nil and bot:IsBot() then
		local text = o.say
		o.say = nil
		local t = DotaTime()
		local s = state.said
		if knob("kl_order_reply", 1) == 1 and not (s ~= nil and s.text == text and t - s.at < knob("kl_order_reply_cd", 6) and t >= s.at) then
			state.said = { text = text, at = t }
			pcall(bot.ActionImmediate_Chat, bot, text, false)
		end
		U.note(bot, "KLU order " .. o.kind .. (o.lane and (" " .. (St.LANE_NAME[o.lane] or "?")) or "") .. " " .. tostring(o.src or ""))
	end
	local t = DotaTime()
	if o.kind == "none" then state.order = nil return nil end
	if t > o.till or t < o.at then state.order = nil return nil end
	return o
end

return M
