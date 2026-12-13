-- KuroLadder engine, full takeover: picking things up off the ground. The Aegis (the team decides who takes it: the
-- pos 1 when he is there, else the richest hero near it), Roshan's other drops (Cheese, Refresher Shard, Aghanim's
-- Blessing and Shard), a Gem or a Divine Rapier that fell, and the bot's own dropped items. Only items on ground
-- the team can see. A human team-mate chosen for an item is left to take it himself.
-- Proposed as a "custom" intent from brain.lua (after the lane cap): it competes with fights like anything else.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Inv = require(GetScriptDirectory() .. "/kl/own/inv")
local M = {}

M.SCORE = { item_aegis = 0.9, item_rapier = 0.88, item_gem = 0.8, item_cheese = 0.82, item_refresher_shard = 0.8,
	item_ultimate_scepter_roshan = 0.8, item_aghanims_shard_roshan = 0.8 }
local REACH = 1800                     -- how far from the item a candidate may stand

local claims = {}                      -- [team][item key] = { pid, at }: one taker per item, kept while it stands
local function teamClaims(team)
	local c = claims[team]
	if c == nil then c = {} claims[team] = c end
	return c
end
function M.Reset() claims = {} end

local function key(item) return tostring(item) end
local function nameOf(item)
	local ok, n = pcall(item.GetName, item)
	return ok and n or nil
end

-- Items on the ground our team can see now: { {item, name, loc, owner, pid}, ... }
function M.Visible(ctx)
	local okL, list = pcall(GetDroppedItemList)
	if not okL or type(list) ~= "table" then return {} end
	local out = {}
	for _, d in pairs(list) do
		if type(d) == "table" and d.item ~= nil and d.location ~= nil then
			local name = nameOf(d.item)
			if name ~= nil and U.dist(d.location, ctx.me.loc) < 3000 then
				local okV, vis = pcall(IsLocationVisible, d.location)
				if okV and vis then out[#out + 1] = { item = d.item, name = name, loc = d.location, owner = d.owner, pid = d.playerid } end
			end
		end
	end
	return out
end

-- Our heroes who could take an item at loc: { unit, pid, pos, bot, free, nw }
local function candidates(ctx, loc)
	local out = {}
	for i = 1, 5 do
		local u = GetTeamMember(i)
		if u ~= nil and U.seen(u) and u:IsAlive() and U.dist(u:GetLocation(), loc) < REACH then
			local free = 0
			for slot = 0, 8 do if u:GetItemInSlot(slot) == nil then free = free + 1 end end
			local okB, isBot = pcall(u.IsBot, u)
			local okN, nw = pcall(u.GetNetWorth, u)
			local pos = i
			local S = U.skill()
			if S and S.Position then
				local okP, p = pcall(S.Position, u)
				if okP and type(p) == "number" then pos = p end
			end
			if u.assignedRole ~= nil and tonumber(u.assignedRole) then pos = tonumber(u.assignedRole) end
			out[#out + 1] = { unit = u, pid = u:GetPlayerID(), pos = pos, bot = not okB or isBot ~= false, free = free,
				nw = (okN and type(nw) == "number") and nw or 0 }
		end
	end
	return out
end
M.Candidates = candidates

local function has(u, name)
	local ok, s = pcall(u.FindItemSlot, u, name)
	return ok and type(s) == "number" and s >= 0
end
local function mod(u, name)
	local ok, v = pcall(u.HasModifier, u, name)
	return ok and v == true
end

-- Who of these should take this item (nil = nobody here should)?
local PREF = {
	item_aegis = function(c) return (c.pos == 1 and 1e7 or 0) + c.nw end,
	item_cheese = function(c) return (c.pos <= 3 and 1e6 or 0) + c.nw end,
	item_rapier = function(c) return (c.pos <= 2 and 1e6 or 0) + c.nw end,
	item_gem = function(c) return (c.pos >= 4 and 1e6 or 0) + c.pos * 1000 - c.nw / 100 end,
	item_refresher_shard = function(c)
		local best = 0
		for slot = 0, 5 do
			local ab = c.unit:GetAbilityInSlot(slot)
			if ab ~= nil then
				local okU, ult = pcall(ab.IsUltimate, ab)
				local okC, cd = pcall(ab.GetCooldown, ab)
				if okU and ult and okC and type(cd) == "number" then best = math.max(best, cd) end
			end
		end
		return best * 100 + c.nw / 100
	end,
	item_ultimate_scepter_roshan = function(c)
		if has(c.unit, "item_ultimate_scepter") or has(c.unit, "item_ultimate_scepter_2") or mod(c.unit, "modifier_item_ultimate_scepter_consumed") then return -1 end
		return (c.pos <= 3 and 1e6 or 0) + c.nw
	end,
	item_aghanims_shard_roshan = function(c)
		if mod(c.unit, "modifier_item_aghanims_shard") then return -1 end
		return c.pos * 1e5 + c.nw / 100
	end,
}
function M.Taker(ctx, it)
	local f = PREF[it.name]
	local cs = candidates(ctx, it.loc)
	local best, bs
	for _, c in ipairs(cs) do
		if c.free > 0 then
			local s = f and f(c) or 0
			if s >= 0 and (bs == nil or s > bs) then best, bs = c, s end
		end
	end
	return best
end

-- The team's decision for one item, kept while the taker is alive and near (no flip-flop between two heroes).
function M.Claim(ctx, it)
	local c = teamClaims(ctx.team)
	local k = key(it.item)
	local cl = c[k]
	local t = GameTime()
	if cl ~= nil then
		local u = cl.unit
		if u ~= nil and U.seen(u) and u:IsAlive() and U.dist(u:GetLocation(), it.loc) < REACH + 600 and t - cl.at < 60 and t >= cl.at then return cl end
	end
	local taker = M.Taker(ctx, it)
	if taker == nil then c[k] = nil return nil end
	cl = { pid = taker.pid, unit = taker.unit, bot = taker.bot, at = t }
	c[k] = cl
	if it.name == "item_aegis" then U.note(ctx.bot, "KLP aegis to " .. tostring(taker.unit:GetUnitName())) end
	return cl
end

local function pickAct(ctx, intent)
	local d = intent.data
	local here = nil
	for _, it in ipairs(M.Visible(ctx)) do if it.item == d.item then here = it break end end
	if here == nil then return false end
	if ctx.swingCommitted or Cast.Busy(ctx) then return true end
	local m = ctx.mem
	-- the Aegis is used from the main six: make room there if only the backpack is free
	if d.name == "item_aegis" and U.dist(ctx.me.loc, here.loc) < 400 then
		local mainFree, bagFree = Inv.FreeSlots(ctx)
		if mainFree == 0 and bagFree > 0 and (m.aegisSwapAt == nil or GameTime() - m.aegisSwapAt > 2) then
			local inv = Inv.Scan(ctx)
			local low, ls
			for _, s in ipairs(Inv.MAIN) do
				local n = inv.slot[s]
				if n ~= nil then
					local sc = Inv.Score(ctx, n)
					if ls == nil or sc < ls then low, ls = s, sc end
				end
			end
			for _, s in ipairs(Inv.BAG) do
				if inv.slot[s] == nil and low ~= nil then
					m.aegisSwapAt = GameTime()
					ctx.bot:ActionImmediate_SwapItems(low, s)
					m.inv = nil
					break
				end
			end
		end
	end
	if m.pickAt ~= nil and GameTime() - m.pickAt < 0.3 and GameTime() >= m.pickAt then return true end
	m.pickAt = GameTime()
	ctx.bot:Action_PickUpItem(d.item)
	ctx.acted = "pickup"
	if m.pickNoted ~= key(d.item) then
		m.pickNoted = key(d.item)
		ctx.stats.pickups = (ctx.stats.pickups or 0) + 1
		U.note(ctx.bot, "KLP pick " .. d.name)
	end
	return true
end
M.Act = pickAct

-- Intents for this decision tick.
function M.Propose(ctx, out)
	local m = ctx.mem
	if m.dropSeen == nil or U.every(m, "dropped", 0.4) then m.dropSeen = M.Visible(ctx) end
	local list = m.dropSeen
	if #list == 0 then return end
	for _, it in ipairs(list) do
		local mine = it.owner == ctx.bot or it.pid == ctx.pid
		local score = M.SCORE[it.name]
		local take = false
		if score ~= nil then
			local cl = M.Claim(ctx, it)
			take = cl ~= nil and cl.pid == ctx.pid
		elseif mine and not it.name:find("token", 1, true) and U.dist(it.loc, ctx.me.loc) < 1200 then
			take, score = true, 0.55
		end
		if take then
			local F = ctx.fight
			-- in a fight that is being lost the item waits, unless it is right there
			if F ~= nil and F.shouldLeave and (F.seen or 0) > 0 and U.dist(it.loc, ctx.me.loc) > 300 then score = 0.3 end
			out[#out + 1] = { kind = "custom", score = score, src = "core", ttl = 1.5, loc = it.loc, modeKind = "roam",
				why = "pick up " .. it.name:gsub("^item_", ""), data = { item = it.item, name = it.name }, act = pickAct }
		end
	end
end

return M
