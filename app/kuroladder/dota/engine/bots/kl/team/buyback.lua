-- KuroLadder engine, team brain: buyback discipline. A player buys back when being alive now decides something and
-- waiting would not do: his base is being taken (any rank does that), a fight the team is in now that decides the game
-- (a core, late enough that his respawn is long), Roshan being contested, or their base to end. Not for farm, not
-- early, not a support for a fight. A better player also keeps the gold for it once the game is late (Reserve).
-- Rating: a weak player sometimes buys back for nothing (to get back to the map) and sometimes forgets when it was
-- needed. Both are decided once per death (stable, seeded per bot). Only the bot's own gold, cost and timer are read.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local M = {}
local max, min = math.max, math.min
local knob, slope = U.knob, Coord.slope

local function own(bot, name, default)
	local f = bot[name]
	if f == nil then return default end
	local ok, v = pcall(f, bot)
	if ok and v ~= nil then return v end
	return default
end

-- Seconds until this bot respawns: its own timer, else a count from when it died.
function M.RespawnIn(bot, S)
	local v = own(bot, "GetRespawnTime", nil)
	if type(v) == "number" and v > 0 then return v end
	local m = U.mem(bot)
	m.team = m.team or {}
	local tm = m.team
	if tm.deadSince == nil then tm.deadSince = S.t end
	local lvl = bot:GetLevel() or 1
	local table_ = require(GetScriptDirectory() .. "/kl/world").RESPAWN
	return max(0, tm.deadSince + (table_[min(30, max(1, lvl))] or 60) - S.t)
end

-- Why buying back is worth it right now (or nil). a: the bot's record in S.
function M.Need(bot, S, a, respawn)
	local t = S.t
	local Obj = require(GetScriptDirectory() .. "/kl/team/objective")
	local dl, _, n, base = Obj.Threatened(S)
	-- (review 15: 24 buybacks in F19a, 5 with 32 s or less left, 10 dead again within 90 s.) Never with under
	-- bb_min_left seconds to wait anyway, the base included.
	if respawn < knob("bb_min_left", 25) then return nil end
	if dl ~= nil and base and respawn >= knob("bb_base_min", 25) then return "base", 1 end
	local core = (a and a.pos or 1) <= 3
	if not core then return nil end
	if t < 60 * knob("bb_from", 25) then return nil end
	local Fights = require(GetScriptDirectory() .. "/kl/team/fights")
	local c = Fights.Rec(S.team).call
	if c ~= nil and c.back == nil and respawn >= knob("bb_fight_min", 25) and S.mine >= 2 and (c.them or 0) >= 3
	and (c.odds or 0.5) >= knob("bb_fight_odds", 0.4) then return "fight", 0.8 end
	local Rosh = require(GetScriptDirectory() .. "/kl/team/roshan")
	local r = Rosh.Rec(S.team)
	if r.latch ~= nil and respawn >= knob("bb_rosh_min", 30) then
		for _, u in ipairs(S.visible) do
			if U.dist(u:GetLocation(), r.loc or S.pit) < 1800 then return "roshan", 0.7 end
		end
	end
	local close = St.Mem(S.team).close
	if close ~= nil and close.lane ~= nil and S.raxOpen[close.lane] and respawn >= knob("bb_end_min", 40) and S.mine >= S.theirs then return "end", 0.7 end
	return nil
end

-- T.Buyback: asked when the bot is dead and can buy back.
function M.Want(bot, S)
	if knob("buyback", 1) ~= 1 or bot:IsAlive() then return false end
	if not own(bot, "HasBuyback", true) then return false end
	local cost = own(bot, "GetBuybackCost", nil)
	if type(cost) ~= "number" or cost <= 0 or bot:GetGold() < cost then return false end
	local respawn = M.RespawnIn(bot, S)
	local a = S.byPid[bot:GetPlayerID()]
	local s = Coord.Skill(bot)
	local why, weight = M.Need(bot, S, a, respawn)
	local key = "bb" .. tostring(math.floor((U.mem(bot).team and U.mem(bot).team.deadSince) or S.t))
	if why ~= nil then
		-- a weak player sometimes does not think of it (bb_forget_lo .. _hi); the base he never forgets twice
		local forget = slope("bb_forget", 0.3, 0.02, s) * (why == "base" and 0.5 or 1)
		if Rating.Roll(bot, key .. "f", forget, respawn + 5) then return false end
		U.note(bot, "KLB buyback: " .. why .. ", " .. math.floor(respawn) .. "s left")
		return true
	end
	-- for nothing: to get back on the map sooner (bb_impulse_lo .. _hi, after minute 15)
	-- (review 15: 16 of F19a's 24 buybacks were this. A weak player's habit, kept rare: from 30 min, 40 s or more left)
	if S.t > 60 * knob("bb_impulse_from", 30) and respawn >= knob("bb_impulse_left", 40) and Rating.Roll(bot, key .. "i", slope("bb_impulse", 0.05, 0.0, s), respawn + 5) then
		U.note(bot, "KLB buyback: impulse, " .. math.floor(respawn) .. "s left")
		return true
	end
	return false
end

-- Gold a core keeps for a buyback late in the game (0 for the rest): the items layer should not spend it.
function M.Reserve(bot, S)
	local a = S and S.byPid[bot:GetPlayerID()]
	if a == nil or a.pos > 3 or S.t < 60 * knob("bb_keep_from", 30) then return 0 end
	local s = Coord.Skill(bot)
	if s < knob("bb_keep_skill", 0.45) then return 0 end
	local cost = own(bot, "GetBuybackCost", 0)
	if type(cost) ~= "number" then return 0 end
	return cost
end

return M
