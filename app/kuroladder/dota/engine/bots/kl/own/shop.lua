-- KuroLadder engine, full takeover: buying and the courier. The item list is the bot's build (kuro/builds.lua),
-- broken into the parts the shop sells (kl/data/items.lua recipes). The next part is bought as soon as the gold is
-- there above the team's buyback reserve; what lands in the stash comes by courier; secret-shop parts are bought by
-- the courier at the secret shop. A Town Portal Scroll is kept from 2:00, and a salve is bought when the bot is
-- hurt in lane with none left.
local U = require(GetScriptDirectory() .. "/kl/util")
local Skills = require(GetScriptDirectory() .. "/kl/own/skills")
local M = {}

local function opt(path)
	local ok, d = pcall(require, GetScriptDirectory() .. path)
	return (ok and type(d) == "table") and d or {}
end
local Items = opt("/kl/data/items")
local ALIAS = { item_double_branches = { "item_branches", "item_branches" }, item_double_tango = { "item_tango", "item_tango" },
	item_double_clarity = { "item_clarity", "item_clarity" }, item_double_flask = { "item_flask", "item_flask" },
	item_double_enchanted_mango = { "item_enchanted_mango", "item_enchanted_mango" }, item_double_circlet = { "item_circlet", "item_circlet" },
	item_double_gauntlets = { "item_gauntlets", "item_gauntlets" }, item_double_slippers = { "item_slippers", "item_slippers" },
	item_double_mantle = { "item_mantle", "item_mantle" } }

-- the shop parts of an item, in buying order
local function parts(name, out, depth)
	local a = ALIAS[name]
	if a ~= nil then for _, n in ipairs(a) do out[#out + 1] = n end return end
	local row = Items[name]
	if row ~= nil and type(row.recipe) == "table" and #row.recipe > 0 and (depth or 0) < 6 then
		for _, n in ipairs(row.recipe) do parts(n, out, (depth or 0) + 1) end
		return
	end
	out[#out + 1] = name
end
M.Parts = parts

-- The whole shopping queue for this bot: { {part, of = build item}, ... }. A part an earlier build item already
-- brought (boots inside Power Treads after buying boots) is not bought twice.
function M.Queue(ctx)
	local m = ctx.mem
	if m.shopQ ~= nil then return m.shopQ end
	local q = {}
	local b = Skills.Build(ctx)
	local list = b ~= nil and b.buy or nil
	if list == nil then
		-- no ladder build for this hero and position: the hero layer's (heroes/generic.lua Build), else the bare minimum
		local okH, H = pcall(require, GetScriptDirectory() .. "/kl/heroes/init")
		if okH and type(H) == "table" and type(H.Build) == "function" then
			local okB, hb = pcall(H.Build, ctx)
			if okB and type(hb) == "table" and type(hb.build) == "table" then
				list = {}
				for _, n in ipairs(hb.start or {}) do list[#list + 1] = n end
				for _, n in ipairs(hb.build) do list[#list + 1] = n end
			end
		end
	end
	list = list or { "item_tango", "item_branches", "item_branches", "item_boots" }
	local owned = {}          -- finished items bought so far: usable once as a component of a later item
	for _, item in ipairs(list) do
		local ps = {}
		local row = Items[item]
		if row ~= nil and type(row.recipe) == "table" and #row.recipe > 0 and ALIAS[item] == nil then
			for _, comp in ipairs(row.recipe) do
				if owned[comp] ~= nil and owned[comp] > 0 then owned[comp] = owned[comp] - 1 else parts(comp, ps, 1) end
			end
		else
			parts(item, ps, 0)
		end
		for _, p in ipairs(ps) do q[#q + 1] = { part = p, of = item } end
		owned[item] = (owned[item] or 0) + 1
	end
	m.shopQ, m.shopI = q, 1
	return q
end

local function cost(name)
	local ok, c = pcall(GetItemCost, name)
	if ok and type(c) == "number" and c > 0 then return c end
	local row = Items[name]
	return (row and row.cost) or 0
end
local function secret(name)
	local ok, v = pcall(IsItemPurchasedFromSecretShop, name)
	return ok and v == true
end
local function courierOf(bot)
	local pid = bot:GetPlayerID()
	for i = 0, 4 do
		local ok, c = pcall(GetCourier, i)
		if ok and c ~= nil then
			local okP, p = pcall(c.GetPlayerID, c)
			if okP and p == pid then return c end
		end
	end
	return nil
end
M.CourierOf = courierOf

local function reserve(ctx)
	local T = ctx.teamMod
	if T ~= nil and T.BuybackReserve then
		local ok, v = pcall(T.BuybackReserve, ctx)
		if ok and type(v) == "number" then return v end
	end
	return 0
end
local function has(bot, name)
	local ok, slot = pcall(bot.FindItemSlot, bot, name)
	return ok and type(slot) == "number" and slot >= 0
end

local function buy(ctx, unit, name)
	local res = unit:ActionImmediate_PurchaseItem(name)
	if res == PURCHASE_ITEM_SUCCESS then
		ctx.stats.bought = (ctx.stats.bought or 0) + 1
		return true
	end
	ctx.mem.shopFail = res
	return false
end

-- Once every half second.
function M.Think(ctx)
	local bot, m = ctx.bot, ctx.mem
	if not U.every(m, "shop", 0.5) then return end
	local q = M.Queue(ctx)
	local gold = bot:GetGold()
	local keep = reserve(ctx)
	local t = ctx.t
	-- always: a Town Portal Scroll from 2:00; a salve when hurt in lane with none
	if t > U.knob("kl_tp_from", 120) and not has(bot, "item_tpscroll") and gold >= cost("item_tpscroll") + keep and (m.tpBuyAt == nil or t - m.tpBuyAt > U.knob("kl_tp_rebuy", 120)) then      -- (it may be in the stash or on the courier: no second one for two minutes)
		m.tpBuyAt = t
		if buy(ctx, bot, "item_tpscroll") then return end
	end
	-- (L5: a harassed laner ran out and walked home five times.) Under 55% with no salve: one comes, at most every 80 s
	if t > 60 and t < U.knob("kl_regen_until", 900) and ctx.me.hpPct < 0.55 and bot:IsAlive() and not has(bot, "item_flask")
		and gold >= cost("item_flask") and (m.flaskAt == nil or t - m.flaskAt > U.knob("kl_flask_rebuy", 80)) then
		m.flaskAt = t
		if buy(ctx, bot, "item_flask") then
			m.regenInStash = GameTime()          -- the courier brings it at once (below), not with the next item
			m.regenDue = GameTime() + U.knob("kl_regen_wait", 40)     -- the brain waits for it instead of walking home
			return
		end
	end
	-- the build
	local e = q[m.shopI]
	local c = courierOf(bot)
	if e ~= nil then
		local price = cost(e.part)
		if gold >= price + ((price > 600) and keep or 0) then
			if secret(e.part) then
				-- the hero when it stands in the secret shop, else the courier there
				if bot:DistanceFromSecretShop() == 0 then
					if buy(ctx, bot, e.part) then m.shopI = m.shopI + 1 return end
				elseif c ~= nil then
					local okD, d = pcall(c.DistanceFromSecretShop, c)
					if okD and d == 0 then
						if buy(ctx, c, e.part) then m.shopI = m.shopI + 1 m.courierAt = nil return end
					elseif m.courierAt == nil or GameTime() - m.courierAt > 6 then
						m.courierAt = GameTime()
						bot:ActionImmediate_Courier(c, COURIER_ACTION_SECRET_SHOP)
						return
					end
				end
			else
				if buy(ctx, bot, e.part) then m.shopI = m.shopI + 1 return end
			end
		end
	end
	-- the courier: bring what is in the stash, hand over what it carries
	if c ~= nil and bot:IsAlive() and (m.courierAt == nil or GameTime() - m.courierAt > 3) then
		local okS, state = pcall(GetCourierState, c)
		if okS and state ~= COURIER_STATE_DEAD then
			local okV, stash = pcall(bot.GetStashValue, bot)
			local okC, carried = pcall(bot.GetCourierValue, bot)
			local away = bot:DistanceFromFountain() > 1500
			if okC and type(carried) == "number" and carried > 0 and state ~= COURIER_STATE_DELIVERING_ITEMS then
				m.courierAt = GameTime()
				bot:ActionImmediate_Courier(c, COURIER_ACTION_TRANSFER_ITEMS)
			elseif okV and type(stash) == "number" and stash > 0 and away and (state == COURIER_STATE_AT_BASE or state == COURIER_STATE_IDLE) then
				-- wait for the item's other parts when the next one is nearly affordable (one trip, not two)
				local nextCost = e and cost(e.part) or 1e9
				-- (L7: Sven went home for 19% of the lane with a salve sitting in his stash, waiting for the next part)
				local regenWaiting = m.regenInStash ~= nil and GameTime() - m.regenInStash < 60
				if regenWaiting or e == nil or secret(e.part) or gold + 100 < nextCost or stash > 900 then
					m.regenInStash = nil
					m.courierAt = GameTime()
					bot:ActionImmediate_Courier(c, COURIER_ACTION_TAKE_STASH_ITEMS)
				end
			end
		end
	end
end

return M
