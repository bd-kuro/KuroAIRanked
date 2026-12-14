-- KuroLadder engine, full takeover: buying and the courier. The item list is the bot's build (kuro/builds.lua),
-- broken into the parts the shop sells (kl/data/items.lua recipes). The next part is bought as soon as the gold is
-- there above the team's buyback reserve; what lands in the stash comes by courier; secret-shop parts are bought by
-- the courier at the secret shop (a part that cannot be bought there within kl_secret_wait seconds goes to the end
-- of the queue, so it never blocks the build). A Town Portal Scroll is kept from 2:00, a salve is bought when the
-- bot is hurt in lane with none left, and a support buys what its role asks for (R.Shopping: observers, sentries,
-- smoke when the team brain says one is due, dust against invisible heroes) before its own build. "Has it" counts
-- the hero, the backpack, the stash, the courier and what was bought a moment ago (own/inv.lua), so nothing is
-- bought twice while it is on its way.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Skills = require(GetScriptDirectory() .. "/kl/own/skills")
local Inv = require(GetScriptDirectory() .. "/kl/own/inv")
local Bear = require(GetScriptDirectory() .. "/kl/own/bear")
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

local cost = Inv.Cost
M.Cost = cost
local function secret(name)
	local ok, v = pcall(IsItemPurchasedFromSecretShop, name)
	return ok and v == true
end
local function stock(name)
	local ok, n = pcall(GetItemStockCount, name)
	if ok and type(n) == "number" then return n end
	return 1
end
local courierOf = Inv.CourierOf
M.CourierOf = courierOf

local function reserve(ctx)
	local T = ctx.teamMod
	if T ~= nil and T.BuybackReserve then
		local ok, v = pcall(T.BuybackReserve, ctx)
		if ok and type(v) == "number" then return v end
	end
	return 0
end
local function has(ctx, name) return Inv.Has(ctx, name) end
M.Has = has

local function buy(ctx, unit, name, why)
	local res = unit:ActionImmediate_PurchaseItem(name)
	if res == PURCHASE_ITEM_SUCCESS then
		ctx.stats.bought = (ctx.stats.bought or 0) + 1
		Inv.Bought(ctx, name)
		if U.knob("kl_trace_shop", 0) == 1 then U.note(ctx.bot, "KLB buy " .. name .. (why and (" " .. why) or "")) end
		return true
	end
	ctx.mem.shopFail = res
	return false
end

-- ------------------------------------------------------------------------------------------------ the support's list
-- Vision and utility first: what the role brain asks for (R.Shopping), one purchase per call. Smoke only when the
-- team brain says the team will use one soon (Team.SmokeBuy); a Town Portal Scroll and regen are the shop's own.
local SUPPORT_ITEMS = { item_ward_observer = true, item_ward_sentry = true, item_smoke_of_deceit = true, item_dust = true, item_gem = true }
local function bagCount(ctx, name)
	local inv = Inv.Scan(ctx)
	local n = 0
	for slot = 0, 8 do
		if inv.slot[slot] == name then
			local it = inv.h[slot]
			local ok, c = pcall(it.GetCurrentCharges, it)
			n = n + ((ok and type(c) == "number" and c > 0) and c or 1)
		end
	end
	if (name == "item_ward_observer" or name == "item_ward_sentry") then
		for slot = 0, 8 do if inv.slot[slot] == "item_ward_dispenser" then n = n + 1 end end
	end
	return n
end
function M.SupportWants(ctx)
	local R = ctx.role
	if R == nil or type(R.Shopping) ~= "function" then return {} end
	local ok, list = pcall(R.Shopping, ctx)
	if not ok or type(list) ~= "table" then return {} end
	local out = {}
	for _, w in ipairs(list) do
		if type(w) == "table" and SUPPORT_ITEMS[w.item] then out[#out + 1] = w end
	end
	return out
end
local function supportBuy(ctx, gold)
	local m = ctx.mem
	local list = M.SupportWants(ctx)
	local t = GameTime()
	m.supBuyAt = m.supBuyAt or {}
	for _, w in ipairs(list) do
		local name = w.item
		local okTeam = true
		if name == "item_smoke_of_deceit" then
			local T = ctx.teamMod
			if T ~= nil and T.SmokeBuy then
				local okS, v = pcall(T.SmokeBuy, ctx.bot)
				okTeam = okS and v == true
			end
		end
		local target = bagCount(ctx, name) + (w.n or 1)
		local last = m.supBuyAt[name]
		if okTeam and Inv.Count(ctx, name) < target and stock(name) > 0 and gold >= cost(name)
			and (last == nil or t - last > U.knob("kl_sup_rebuy", 45) or t < last) then
			m.supBuyAt[name] = t
			if buy(ctx, ctx.bot, name, w.why) then
				local key = (name == "item_ward_observer" and "obsBought") or (name == "item_ward_sentry" and "senBought") or "supBought"
				ctx.stats[key] = (ctx.stats[key] or 0) + 1
				return true
			end
		end
	end
	return false
end

-- The first observer: a position 5 buys it before the horn so the first ward is down by about 1:00 (a weak support
-- sometimes forgets it).
local function firstObserver(ctx, gold)
	local m = ctx.mem
	if m.firstObs or ctx.pos ~= 5 or ctx.t > U.knob("kl_first_obs_by", 60) then return false end
	if Inv.Count(ctx, "item_ward_observer") > 0 or Inv.Has(ctx, "item_ward_dispenser") then m.firstObs = true return false end
	if stock("item_ward_observer") <= 0 or gold < cost("item_ward_observer") then return false end
	m.firstObs = true
	local s = ctx.P.s or 0.5
	if not ctx.P.perfect and not Rating.Roll(ctx.bot, "firstObs", U.clamp(0.5 + 0.75 * s, 0, 1), 3600) then
		U.note(ctx.bot, "KLB no first observer (rating)")
		return false
	end
	return buy(ctx, ctx.bot, "item_ward_observer", "first observer")
end

-- ------------------------------------------------------------------------------------------------ the build
local CONSUMABLE_ONCE = { item_tpscroll = true }
local function nextPart(ctx, q)
	local m = ctx.mem
	-- a part the bot already has from elsewhere (a Town Portal Scroll bought on its own) is skipped
	while q[m.shopI] ~= nil and CONSUMABLE_ONCE[q[m.shopI].part] and has(ctx, q[m.shopI].part) do m.shopI = m.shopI + 1 end
	return q[m.shopI]
end
-- A secret-shop part that has waited too long (no courier there, or the courier cannot buy it): it goes to the end
-- of the queue, written down once; after three tries it is dropped.
local function deferSecret(ctx, q, e)
	local m = ctx.mem
	table.remove(q, m.shopI)
	e.tries = (e.tries or 0) + 1
	e.since = nil
	if e.tries < 3 then q[#q + 1] = e end
	m.secretNoted = m.secretNoted or {}
	if not m.secretNoted[e.part] then
		m.secretNoted[e.part] = true
		U.note(ctx.bot, "KLB secret part " .. e.part .. (e.tries < 3 and " deferred" or " dropped"))
	end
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
	if t > U.knob("kl_tp_from", 120) and not has(ctx, "item_tpscroll") and gold >= cost("item_tpscroll") + keep and (m.tpBuyAt == nil or t - m.tpBuyAt > U.knob("kl_tp_rebuy", 120)) then
		m.tpBuyAt = t
		if buy(ctx, bot, "item_tpscroll") then return end
	end
	-- (L5: a harassed laner ran out and walked home five times.) Under 55% with no salve: one comes, at most every 80 s
	local mainFree, bagFree = Inv.FreeSlots(ctx)
	if t > 60 and t < U.knob("kl_regen_until", 900) and ctx.me.hpPct < 0.55 and bot:IsAlive() and not has(ctx, "item_flask") and mainFree + bagFree > 0
		and gold >= cost("item_flask") and (m.flaskAt == nil or t - m.flaskAt > U.knob("kl_flask_rebuy", 80)) then
		m.flaskAt = t
		if buy(ctx, bot, "item_flask") then
			m.regenInStash = GameTime()          -- the courier brings it at once (below), not with the next item
			m.regenDue = GameTime() + U.knob("kl_regen_wait", 40)     -- the brain waits for it instead of walking home
			return
		end
	end
	-- (L11a: Sven ate his three tangos by 1:15 and the shop never bought more.) Tangos again while a core lanes:
	-- hurt a little, none left, no salve either.
	if t > 60 and t < U.knob("kl_tango_until", 540) and ctx.me.hpPct < 0.8 and bot:IsAlive() and (ctx.pos or 1) <= 3
		and not has(ctx, "item_tango") and not has(ctx, "item_flask") and mainFree + bagFree > 0
		and gold >= cost("item_tango") and (m.tangoAt == nil or t - m.tangoAt > U.knob("kl_tango_rebuy", 100)) then
		m.tangoAt = t
		if buy(ctx, bot, "item_tango") then
			m.regenInStash = GameTime()
			m.regenDue = GameTime() + U.knob("kl_regen_wait", 40)
			return
		end
	end
	if firstObserver(ctx, gold) then return end
	if (ctx.pos or 1) >= 4 and supportBuy(ctx, gold) then return end
	-- Lone Druid: the bear's items first (own/bear.lua), and handing over what he carries for it
	if Bear.IsDruid(ctx) then
		Bear.Transfer(ctx)
		if Bear.Buy(ctx, gold, keep, parts, cost, secret, buy) then return end
	end
	-- the build
	local e = nextPart(ctx, q)
	local c = courierOf(bot)
	if e ~= nil then
		local price = cost(e.part)
		if gold >= price + ((price > 600) and keep or 0) then
			if secret(e.part) then
				e.since = e.since or GameTime()
				if GameTime() - e.since > U.knob("kl_secret_wait", 90) or (m.secretFail or 0) >= 3 then
					m.secretFail = 0
					deferSecret(ctx, q, e)
					return
				end
				-- the hero when it stands in the secret shop, else the courier there
				if bot:DistanceFromSecretShop() == 0 then
					if buy(ctx, bot, e.part) then m.shopI = m.shopI + 1 return end
				elseif c ~= nil then
					local okD, d = pcall(c.DistanceFromSecretShop, c)
					if okD and d == 0 then
						if buy(ctx, c, e.part) then m.shopI = m.shopI + 1 m.courierAt = nil m.secretFail = 0 return end
						m.secretFail = (m.secretFail or 0) + 1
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
			if okC and type(carried) == "number" and carried > 0 and state ~= COURIER_STATE_DELIVERING_ITEMS and mainFree + bagFree > 0 then
				m.courierAt = GameTime()
				bot:ActionImmediate_Courier(c, COURIER_ACTION_TRANSFER_ITEMS)
			elseif okV and type(stash) == "number" and stash > 0 and away and (state == COURIER_STATE_AT_BASE or state == COURIER_STATE_IDLE) and mainFree + bagFree > 0 then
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
