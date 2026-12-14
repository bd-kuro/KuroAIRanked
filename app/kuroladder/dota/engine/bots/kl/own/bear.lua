-- KuroLadder engine, full takeover: Lone Druid's Spirit Bear's items. The bear carries the build's fighting items
-- (it hits, the Druid mostly does not), bought with the Druid's gold above the team's buyback reserve.
--   * The bear's list: the hero layer's (heroes/<hero>.lua or Heroes.Build: `bear = { ... }`) when there is one,
--     else BEAR_BUILD below (7.41/7.42 high-rank bear items). Broken into shop parts like the Druid's own build.
--   * When the bear stands in a shop's range it buys the part itself (it lands in its own slots).
--   * Otherwise the Druid buys it (stash -> courier -> Druid, as his own items come) and marks it as the bear's;
--     when the bear is next to him and nothing is going on, he drops it at the bear's feet and the bear picks it
--     up (the bot API has no give-item call).
-- The bear's parts go before the Druid's own build, as a Lone Druid player buys.
local U = require(GetScriptDirectory() .. "/kl/util")
local Inv = require(GetScriptDirectory() .. "/kl/own/inv")
local M = {}

M.BEAR_BUILD = { "item_quelling_blade", "item_boots", "item_phase_boots", "item_orb_of_corrosion", "item_maelstrom", "item_basher",
	"item_desolator", "item_mjollnir", "item_abyssal_blade", "item_assault", "item_black_king_bar" }

function M.IsDruid(ctx) return ctx.name == "npc_dota_hero_lone_druid" end

-- The Druid's bear (alive, ours), or nil.
function M.Find(ctx)
	local okL, list = pcall(GetUnitList, UNIT_LIST_ALLIES)
	if not okL or type(list) ~= "table" then return nil end
	for _, u in ipairs(list) do
		if u ~= nil and U.seen(u) then
			local okN, name = pcall(u.GetUnitName, u)
			if okN and type(name) == "string" and name:find("lone_druid_bear", 1, true) then
				local okO, owner = pcall(function() return u:GetPlayerOwnerID() end)
				if not okO or owner == nil or owner == ctx.pid then return u end
			end
		end
	end
	return nil
end

-- The bear's queue of shop parts (kept on the Druid's memory).
function M.Queue(ctx, parts)
	local m = ctx.mem
	if m.bearQ ~= nil then return m.bearQ end
	local list = nil
	local okH, H = pcall(require, GetScriptDirectory() .. "/kl/heroes/init")
	if okH and type(H) == "table" and type(H.Build) == "function" then
		local okB, hb = pcall(H.Build, ctx)
		if okB and type(hb) == "table" and type(hb.bear) == "table" then list = hb.bear end
	end
	if list == nil and ctx.hero ~= nil and type(ctx.hero.bearBuild) == "table" then list = ctx.hero.bearBuild end
	list = list or M.BEAR_BUILD
	local q = {}
	for _, item in ipairs(list) do
		local ps = {}
		parts(item, ps, 0)
		for _, p in ipairs(ps) do q[#q + 1] = { part = p, of = item } end
	end
	m.bearQ, m.bearI = q, 1
	return q
end

local function inShop(u)
	local okF, df = pcall(function() return u:DistanceFromFountain() end)
	if okF and type(df) == "number" and df < U.knob("kl_sell_fountain", 900) then return true end
	local okS, ds = pcall(function() return u:DistanceFromSecretShop() end)
	return okS and ds == 0
end

-- One purchase for the bear (returns true when it bought). cost(name), secret(name), keep (buyback reserve) and
-- buy(ctx, unit, name, why) are the shop's.
function M.Buy(ctx, gold, keep, parts, cost, secret, buy)
	if not M.IsDruid(ctx) then return false end
	local bear = M.Find(ctx)
	if bear == nil then return false end
	local m = ctx.mem
	local q = M.Queue(ctx, parts)
	local e = q[m.bearI]
	if e == nil then return false end
	local price = cost(e.part)
	if gold < price + ((price > 600) and keep or 0) then return true end          -- (saving for it: the Druid's build waits)
	if secret(e.part) and not inShop(bear) and ctx.bot:DistanceFromSecretShop() ~= 0 then
		-- a secret-shop part: the Druid's courier path is his own build's; the bear's waits for a shop visit, after
		-- kl_secret_wait the part moves to the end
		e.since = e.since or GameTime()
		if GameTime() - e.since > U.knob("kl_secret_wait", 90) then
			table.remove(q, m.bearI)
			e.since, e.tries = nil, (e.tries or 0) + 1
			if e.tries < 3 then q[#q + 1] = e end
		end
		return false
	end
	if inShop(bear) then
		if buy(ctx, bear, e.part, "bear") then m.bearI = m.bearI + 1 ctx.stats.bearBought = (ctx.stats.bearBought or 0) + 1 return true end
		return false
	end
	if buy(ctx, ctx.bot, e.part, "for the bear") then
		m.bearI = m.bearI + 1
		m.forBear = m.forBear or {}
		m.forBear[e.part] = (m.forBear[e.part] or 0) + 1
		-- the parts combine in the Druid's slots: the finished item is the bear's too
		m.forBearOf = m.forBearOf or {}
		if e.of ~= e.part then m.forBearOf[e.of] = true end
		M.parts = parts
		ctx.stats.bearBought = (ctx.stats.bearBought or 0) + 1
		return true
	end
	return false
end

-- Hand the bear what the Druid carries for it: drop one item at the bear's feet, then have the bear pick it up.
function M.Transfer(ctx)
	local m = ctx.mem
	if not M.IsDruid(ctx) or (m.forBear == nil and m.forBearOf == nil) then return false end
	m.forBear = m.forBear or {}
	local bear = M.Find(ctx)
	if bear == nil then return false end
	local t = GameTime()
	-- the bear picks up what lies at its feet for it
	local okL, list = pcall(GetDroppedItemList)
	if okL and type(list) == "table" then
		for _, d in pairs(list) do
			if type(d) == "table" and d.item ~= nil and d.location ~= nil and (d.owner == ctx.bot or d.playerid == ctx.pid) then
				local okN, name = pcall(d.item.GetName, d.item)
				if okN and m.dropped ~= nil and m.dropped[name] and U.dist(d.location, bear:GetLocation()) < 400 then
					if m.bearPickAt == nil or t - m.bearPickAt > 0.4 or t < m.bearPickAt then
						m.bearPickAt = t
						bear:Action_PickUpItem(d.item)
					end
					return true
				end
			end
		end
	end
	if U.dist(bear:GetLocation(), ctx.me.loc) > U.knob("kl_bear_give_r", 250) then return false end
	if ctx.sit == "fight" or ctx.sit == "retreat" or ctx.me.lastHitByHero < 3 or ctx.swingCommitted then return false end
	local inv = Inv.Scan(ctx)
	for slot = 0, 8 do
		local n = inv.slot[slot]
		local whole = n ~= nil and m.forBearOf ~= nil and m.forBearOf[n]
		if n ~= nil and ((m.forBear[n] or 0) > 0 or whole) then
			ctx.bot:Action_DropItem(inv.h[slot], bear:GetLocation())
			if whole then
				-- its parts are in it: no longer the Druid's to hand over one by one
				m.forBearOf[n] = nil
				local ps = {}
				if M.parts then M.parts(n, ps, 0) end
				for _, p in ipairs(ps) do
					if (m.forBear[p] or 0) > 0 then m.forBear[p] = m.forBear[p] - 1 if m.forBear[p] <= 0 then m.forBear[p] = nil end end
				end
			else
				m.forBear[n] = m.forBear[n] - 1
				if m.forBear[n] <= 0 then m.forBear[n] = nil end
			end
			m.dropped = m.dropped or {}
			m.dropped[n] = t
			m.inv = nil
			ctx.acted = "give bear"
			U.note(ctx.bot, "KLB bear gets " .. n)
			return true
		end
	end
	return false
end

-- Items the Druid holds for the bear (inv.lua does not sell or count them as his).
function M.Held(ctx, name)
	local m = ctx.mem
	return (m.forBear ~= nil and (m.forBear[name] or 0) > 0) or (m.forBearOf ~= nil and m.forBearOf[name] == true)
end

return M
