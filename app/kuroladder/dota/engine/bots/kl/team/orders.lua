-- KuroLadder engine, team brain: the person's orders (13 Dec 2026, Will: "the bots do not listen to pings or read
-- text chat"; "I'd rather mess up my play with bots doing it and it be my fault than nothing ever happen"). Every bot
-- on the team obeys, at every rating, with no roll and no delay: only a bot that is nearly dead does not.
--   chat:  "rosh" / "roshan" / "rs"                    -> Roshan, now
--          "push top|mid|bot", "go mid", "top" ...     -> all push that lane
--          "back" / "b" / "def" / "defend" / "base"    -> stop pushing, come home
--          "group" / "come" / "with me" / "follow"     -> push the lane the person is in
--   ping:  on the Roshan pit -> Roshan; a caution (alt) ping, or any ping in our base -> back; anywhere else -> push the
--          lane nearest the ping
-- A new order replaces the last. One bot answers in team chat so the person sees it was heard; the answer is said by
-- the next bot that thinks (the engine refuses chat from any bot but the one whose script is running, and orders
-- arrive from the chat callback: T2, 13 Dec, "ActionImmediate_Chat called on an entity ...").
-- Where kuro/skill.lua is installed it already hears the chat (kuro/report.lua's callback, reinstalled every 3 s) and
-- the pings, and it speaks the answer: its order is read from there (one parser, one answer, the old-base bots of a
-- mixed team follow the same order). Without it this file parses and answers by itself.
local U = require(GetScriptDirectory() .. "/kl/util")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local M = {}
local knob = U.knob

local state = { order = nil, seen = nil, poll = nil }
function M.Reset() state = { order = nil, seen = nil, poll = nil } end
M.WORDS = {
	rosh = "roshan", roshan = "roshan", rs = "roshan", ["rosh now"] = "roshan", ["do rosh"] = "roshan", ["go rosh"] = "roshan",
	back = "back", b = "back", def = "back", defend = "back", base = "back", ["get back"] = "back", ["fall back"] = "back",
	retreat = "back", ["go back"] = "back", ["back up"] = "back", stop = "back",
	group = "follow", come = "follow", ["with me"] = "follow", follow = "follow", ["follow me"] = "follow", ["group up"] = "follow",
	["come here"] = "follow", help = "follow",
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
	if S and S.OrderOf and S.HumanChat and knob("kl_orders_own", 0) ~= 1 then return S end
	return nil
end
M.Kuro = kuro

-- an order made here (no kuro/skill): kind "roshan" | "push" (lane) | "back"
function M.Give(kind, lane)
	if knob("orders", 1) ~= 1 then return false end
	local t = DotaTime()
	local say
	if kind == "roshan" then
		local killed = GetRoshanKillTime()
		if killed ~= nil and killed > 0 and t - killed < 11 * 60 + 5 then
			state.order = { kind = "none", at = t, till = t + 5, say = "rosh is dead" }
			return false
		end
		state.order = { kind = "roshan", at = t, till = t + knob("order_rosh_time", 90) }
		say = "ok, rosh"
	elseif kind == "push" and lane ~= nil then
		state.order = { kind = "push", lane = lane, at = t, till = t + knob("order_push_time", 75) }
		say = "ok, " .. (St.LANE_NAME[lane] or "going")
	elseif kind == "back" then
		state.order = { kind = "back", at = t, till = t + knob("order_back_time", 25) }
		say = "ok, back"
	else
		return false
	end
	state.order.say = say
	return true
end
-- What the person typed (kuro/report.lua's chat callback forwards it here when kuro/skill.lua is not installed).
function M.HumanChat(text)
	if type(text) ~= "string" then return false end
	local w = string.lower(text):gsub("^%s+", ""):gsub("%s+$", ""):gsub("[%.!%?]+$", "")
	local o = M.WORDS[w]
	if o == "follow" then
		local h = humanOf()
		if h == nil then return false end
		return M.Give("push", laneNear(GetTeam(), h:GetLocation()))
	end
	if o ~= nil then return M.Give(o) end
	for word, lane in pairs(laneWords()) do
		if w == word or w == "push " .. word or w == "go " .. word or w == "all " .. word or w == "group " .. word or w == word .. " push" then
			return M.Give("push", lane)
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
	local anc = GetAncient(GetTeam())
	if U.dist(loc, St.Pit(t)) < knob("order_pit", 1500) then M.Give("roshan")
	elseif pg.normal_ping == false or (anc ~= nil and U.dist(loc, anc:GetLocation()) < knob("order_base", 3500)) then M.Give("back")
	else M.Give("push", laneNear(GetTeam(), loc)) end
end

-- The order in force, read by `bot` (a bot of this team on its decision tick; it speaks a pending answer).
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
		pcall(bot.ActionImmediate_Chat, bot, text, false)
		U.note(bot, "KLU order " .. o.kind .. (o.lane and (" " .. (St.LANE_NAME[o.lane] or "?")) or ""))
	end
	local t = DotaTime()
	if o.kind == "none" then state.order = nil return nil end
	if t > o.till or t < o.at then state.order = nil return nil end
	return o
end

return M
