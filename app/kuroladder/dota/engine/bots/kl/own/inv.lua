-- KuroLadder engine, full takeover: the inventory. What the bot has (hero, stash, courier and what it has just
-- bought), which items deserve the six main slots, backpack swaps, selling early items when the slots fill, and the
-- neutral slot. A player keeps his finished items in the main six, sells branches and the like at the shop when
-- he needs the room, and never walks around with a finished item in the backpack; a weaker player does the same,
-- only later (rating: how long a fixable slot problem stays unfixed).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}
local Build = nil
do
	local ok, Sk = pcall(require, GetScriptDirectory() .. "/kl/own/skills")
	if ok and type(Sk) == "table" then Build = Sk.Build end
end

local function opt(path)
	local ok, d = pcall(require, GetScriptDirectory() .. path)
	return (ok and type(d) == "table") and d or {}
end
local Items = opt("/kl/data/items")

M.MAIN = { 0, 1, 2, 3, 4, 5 }
M.BAG = { 6, 7, 8 }
M.STASH = { 9, 10, 11, 12, 13, 14 }
M.TP, M.NEUTRAL = 15, 16

-- ------------------------------------------------------------------------------------------------ item facts
local function cost(name)
	local ok, c = pcall(GetItemCost, name)
	if ok and type(c) == "number" and c > 0 then return c end
	local row = Items[name]
	return (row and row.cost) or 0
end
M.Cost = cost

-- Never sold, whatever the slots: the team's or Roshan's items, vision, the things a player keeps on purpose.
M.KEEP = { item_aegis = true, item_cheese = true, item_refresher_shard = true, item_gem = true, item_rapier = true,
	item_tpscroll = true, item_ward_observer = true, item_ward_sentry = true, item_ward_dispenser = true, item_smoke_of_deceit = true,
	item_dust = true, item_moon_shard = true, item_ultimate_scepter_roshan = true, item_aghanims_shard_roshan = true,
	item_travel_boots = true, item_travel_boots_2 = true, item_bottle = true }
-- Early items a player sells for room, with the minute from which he would (before it: only when the slots are full
-- and something better waits), cheapest first. Consumables are used, not sold, until late.
M.JUNK = { item_branches = 0, item_faerie_fire = 0, item_tango = 18, item_tango_single = 18, item_enchanted_mango = 20,
	item_clarity = 20, item_flask = 22, item_circlet = 8, item_gauntlets = 8, item_slippers = 8, item_mantle = 8,
	item_orb_of_venom = 12, item_blight_stone = 18, item_ring_of_protection = 12, item_quelling_blade = 14,
	item_magic_stick = 10, item_wind_lace = 15, item_sobi_mask = 15, item_ring_of_regen = 15, item_infused_raindrop = 20,
	item_bracer = 24, item_wraith_band = 24, item_null_talisman = 24, item_magic_wand = 32, item_soul_ring = 32,
	item_orb_of_frost = 18, item_fluffy_hat = 14, item_headdress = 22, item_buckler = 22 }

-- Neutral artifacts by tier (7.38 to 7.42 lists as far as they are known; a name not here is taken as tier 1). Only
-- used to choose between neutral items held at the same time.
M.NEUTRAL_TIER = {}
for tier, names in ipairs({
	{ "item_trusty_shovel", "item_occult_bracelet", "item_unstable_wand", "item_mana_draught", "item_polliwog_charm",
	  "item_spark_of_courage", "item_rippers_lash", "item_orb_of_destruction", "item_arcane_ring", "item_chipped_vest",
	  "item_faded_broach", "item_keen_optic", "item_lance_of_pursuit", "item_royal_jelly", "item_seeds_of_serenity",
	  "item_ash_legion_shield", "item_duelist_gloves", "item_kobold_cup", "item_possessed_mask", "item_safety_bubble",
	  "item_sisters_shroud", "item_broom_handle", "item_mysterious_hat", "item_dagger_of_ristul", "item_ironwood_tree",
	  "item_mango_tree", "item_pogo_stick" },
	{ "item_essence_ring", "item_iron_talon", "item_gossamer_cape", "item_searing_signet", "item_bullwhip", "item_vambrace",
	  "item_grove_bow", "item_dragon_scale", "item_light_collector", "item_defiant_shell", "item_stonefeather_satchel",
	  "item_poor_mans_shield", "item_ring_of_aquila", "item_misericorde", "item_quicksilver_amulet", "item_imp_claw",
	  "item_nether_shawl", "item_philosophers_stone", "item_clumsy_net", "item_paintball", "item_bottomless_chalice",
	  "item_greater_faerie_fire", "item_repair_kit", "item_vile_phial" },
	{ "item_serrated_shiv", "item_nemesis_curse", "item_gale_guard", "item_gunpowder_gauntlets", "item_whisper_of_the_dread",
	  "item_ninja_gear", "item_craggy_coat", "item_psychic_headband", "item_doubloon", "item_jidi_pollen_bag",
	  "item_enchanted_quiver", "item_elven_tunic", "item_cloak_of_flames", "item_vindicators_axe", "item_unwavering_condition",
	  "item_quickening_charm", "item_black_powder_bag", "item_elixer", "item_dandelion_amulet", "item_titan_sliver",
	  "item_ogre_seal_totem", "item_harmonizer", "item_spy_gadget", "item_dormant_curio" },
	{ "item_crippling_crossbow", "item_magnifying_monocle", "item_ceremonial_robe", "item_mind_breaker", "item_pyrrhic_cloak",
	  "item_trickster_cloak", "item_havoc_hammer", "item_martyrs_plate", "item_ascetic_cap", "item_ancient_guardian",
	  "item_rattlecage", "item_spell_prism", "item_flicker", "item_stormcrafter", "item_illusionsts_cape",
	  "item_penta_edged_sword", "item_heavy_blade", "item_the_leveller", "item_witless_shako", "item_ocean_heart",
	  "item_outworld_staff", "item_timeless_relic", "item_metamorphic_mandible", "item_avianas_feather", "item_conjurers_catalyst" },
	{ "item_stygian_desolator", "item_fallen_sky", "item_demonicon", "item_minotaur_horn", "item_spider_legs",
	  "item_unrelenting_eye", "item_pirate_hat", "item_force_boots", "item_ex_machina", "item_seer_stone", "item_mirror_shield",
	  "item_giants_ring", "item_divine_regalia", "item_helm_of_the_undying", "item_woodland_striders", "item_book_of_shadows",
	  "item_force_field", "item_desolator_2", "item_apex", "item_arcanists_armor", "item_panic_button", "item_magic_lamp" },
}) do for _, n in ipairs(names) do M.NEUTRAL_TIER[n] = tier end end
M.TIER_AT = { 5, 15, 25, 35, 60 }                 -- minutes a tier opens

local function isNeutral(name)
	if M.NEUTRAL_TIER[name] ~= nil then return true end
	local row = Items[name]
	return row ~= nil and row.neutral == true and not name:find("token", 1, true)
end
M.IsNeutral = isNeutral
local function isToken(name) return name:find("^item_tier%d_token") ~= nil end

-- How much an item deserves a main slot. Finished items score by cost; vision and team items for the player who
-- uses them score high; early items low.
local function score(ctx, name)
	if name == "item_aegis" or name == "item_rapier" or name == "item_gem" then return 99999 end
	if name == "item_ward_observer" or name == "item_ward_sentry" or name == "item_ward_dispenser" then
		return (ctx.pos or 5) >= 4 and 3000 or 400
	end
	if name == "item_smoke_of_deceit" or name == "item_dust" then return 2500 end
	if name == "item_cheese" or name == "item_refresher_shard" then return 5000 end
	if name == "item_moon_shard" or name == "item_ultimate_scepter_roshan" or name == "item_aghanims_shard_roshan" then return 6000 end
	if isNeutral(name) or isToken(name) then return 1 end           -- a second neutral item is dead weight
	local c = cost(name)
	local junk = M.JUNK[name]
	if junk ~= nil then
		-- the regen a laner still uses is worth its slot early
		if (name == "item_tango" or name == "item_flask" or name == "item_clarity" or name == "item_faerie_fire") and (ctx.t or 0) < 900 then return 800 end
		if name == "item_magic_stick" or name == "item_magic_wand" then return c + 300 end
		return c
	end
	if name:find("^item_recipe_") then return 2 end
	return c + 1000
end
M.Score = score

-- ------------------------------------------------------------------------------------------------ what the bot has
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

local function charges(it)
	local ok, n = pcall(it.GetCurrentCharges, it)
	if ok and type(n) == "number" and n > 0 then return n end
	return 1
end
local STACKS = { item_ward_observer = true, item_ward_sentry = true, item_tango = true, item_flask = true, item_clarity = true,
	item_dust = true, item_smoke_of_deceit = true, item_tpscroll = true, item_enchanted_mango = true, item_faerie_fire = true }

-- The bot's slots: { [slot] = name } for 0..16, the courier's names, and counts { name -> n } over hero, stash and
-- courier (stack charges counted for consumables). Cached for 0.25 s.
function M.Scan(ctx)
	local m = ctx.mem
	local inv = m.inv
	local t = GameTime()
	if inv ~= nil and t - inv.at < 0.25 and t >= inv.at then return inv end
	inv = { at = t, slot = {}, h = {}, courier = {}, n = {} }
	local bot = ctx.bot
	for slot = 0, 16 do
		local it = bot:GetItemInSlot(slot)
		if it ~= nil then
			local name = it:GetName()
			inv.slot[slot], inv.h[slot] = name, it
			inv.n[name] = (inv.n[name] or 0) + (STACKS[name] and charges(it) or 1)
		end
	end
	local c = courierOf(bot)
	if c ~= nil then
		for slot = 0, 8 do
			local ok, it = pcall(c.GetItemInSlot, c, slot)
			if ok and it ~= nil then
				local name = it:GetName()
				inv.courier[#inv.courier + 1] = name
				inv.n[name] = (inv.n[name] or 0) + (STACKS[name] and charges(it) or 1)
			end
		end
	end
	-- bought this moment and not yet shown anywhere
	local tr = m.transit
	if tr ~= nil then
		for name, at in pairs(tr) do
			if t - at > 4 or t < at then tr[name] = nil
			elseif (inv.n[name] or 0) == 0 then inv.n[name] = 1 end
		end
	end
	m.inv = inv
	return inv
end
-- How many of this item the bot has anywhere (hero, backpack, stash, courier, just bought).
function M.Count(ctx, name) return M.Scan(ctx).n[name] or 0 end
function M.Has(ctx, name) return M.Count(ctx, name) > 0 end
-- A purchase was just made (the shop calls this).
function M.Bought(ctx, name)
	local m = ctx.mem
	m.transit = m.transit or {}
	m.transit[name] = GameTime()
	m.inv = nil
end
function M.FreeSlots(ctx)
	local inv = M.Scan(ctx)
	local main, bag = 0, 0
	for _, s in ipairs(M.MAIN) do if inv.slot[s] == nil then main = main + 1 end end
	for _, s in ipairs(M.BAG) do if inv.slot[s] == nil then bag = bag + 1 end end
	return main, bag
end

-- Lone Druid: items he carries for his bear (own/bear.lua) are not his to sell
local function bearHeld(m, n)
	return (m.forBear ~= nil and (m.forBear[n] or 0) > 0) or (m.forBearOf ~= nil and m.forBearOf[n] == true)
end

-- ------------------------------------------------------------------------------------------------ the queue's parts
-- Items the build still needs as parts (not sold): a stick before a wand, boots before treads.
local function needed(ctx)
	local need = {}
	local q, i = ctx.mem.shopQ, ctx.mem.shopI or 1
	if type(q) ~= "table" then return need end
	local seen = 0
	for j = i, #q do
		local e = q[j]
		if e ~= nil then
			local row = Items[e.of]
			if row ~= nil and type(row.recipe) == "table" then
				for _, comp in ipairs(row.recipe) do need[comp] = true end
			end
			seen = seen + 1
			if seen > 12 then break end
		end
	end
	return need
end

local function atShop(bot)
	local okF, df = pcall(bot.DistanceFromFountain, bot)
	if okF and type(df) == "number" and df < U.knob("kl_sell_fountain", 900) then return true end
	local okS, ds = pcall(bot.DistanceFromSecretShop, bot)
	return okS and ds == 0
end
M.AtShop = atShop

-- Is it safe to shuffle slots now (a swap puts both items on a 6 s cooldown)?
local function calm(ctx)
	if ctx.sit == "fight" or ctx.sit == "retreat" then return false end
	for _, v in ipairs(ctx.foes or {}) do
		if v.live and v.loc and U.dist(v.loc, ctx.me.loc) < U.knob("kl_swap_foe", 1300) then return false end
	end
	return ctx.me.lastHitByHero > 3
end

-- A slot problem the bot has seen since `since`: a better player fixes it at once, a weak one after a while.
local function ready(ctx, key)
	local m = ctx.mem
	m.invSeen = m.invSeen or {}
	local t = GameTime()
	local since = m.invSeen[key]
	if since == nil or t < since then since = t m.invSeen[key] = t end
	local s = ctx.P.s or 0.5
	local wait = ctx.P.perfect and 0 or U.knob("kl_inv_slow", 40) * (1 - s) ^ 2 + (ctx.P.react or 0.3) * 2
	return t - since >= wait
end
local function settled(ctx, key) if ctx.mem.invSeen then ctx.mem.invSeen[key] = nil end end

local function swap(ctx, a, b, why)
	ctx.bot:ActionImmediate_SwapItems(a, b)
	ctx.mem.inv = nil
	ctx.stats.swaps = (ctx.stats.swaps or 0) + 1
	if U.knob("kl_trace_inv", 0) == 1 then U.note(ctx.bot, "KLV swap " .. a .. "<>" .. b .. " " .. (why or "")) end
end
local function sell(ctx, slot, name)
	local it = ctx.bot:GetItemInSlot(slot)
	if it == nil then return false end
	ctx.bot:ActionImmediate_SellItem(it)
	ctx.mem.inv = nil
	ctx.stats.sold = (ctx.stats.sold or 0) + 1
	if U.knob("kl_trace_inv", 0) == 1 then U.note(ctx.bot, "KLV sell " .. name) end
	return true
end

-- ------------------------------------------------------------------------------------------------ the neutral slot
local function neutralThink(ctx, inv)
	local cur = inv.slot[M.NEUTRAL]
	local curTier = cur and (M.NEUTRAL_TIER[cur] or 1) or 0
	local best, bestTier
	for slot = 0, 8 do
		local n = inv.slot[slot]
		if n ~= nil and isNeutral(n) then
			local tier = M.NEUTRAL_TIER[n] or 1
			if bestTier == nil or tier > bestTier then best, bestTier = slot, tier end
		end
	end
	if best ~= nil and (cur == nil or bestTier > curTier) and calm(ctx) and ready(ctx, "neutral") then
		swap(ctx, best, M.NEUTRAL, "neutral")
		settled(ctx, "neutral")
		return true
	end
	-- the old system's token: opening it is the choice
	for _, slot in ipairs({ 0, 1, 2, 3, 4, 5, M.NEUTRAL }) do
		local n = inv.slot[slot]
		if n ~= nil and isToken(n) and calm(ctx) and (ctx.mem.tokenAt == nil or GameTime() - ctx.mem.tokenAt > 5) then
			ctx.mem.tokenAt = GameTime()
			pcall(ctx.bot.Action_UseAbility, ctx.bot, inv.h[slot])
			U.note(ctx.bot, "KLV neutral token " .. n)
			return true
		end
	end
	-- a tier that opened two minutes ago and still nothing in the slot: written down once, so a game shows whether
	-- the 7.4x crafting reaches bots at all (the bot API has no call for choosing an artifact)
	if cur == nil and best == nil then
		local mins = (ctx.t or 0) / 60
		for tier, at in ipairs(M.TIER_AT) do
			if mins >= at + 2 and mins < at + 3 then
				ctx.mem.neutralNote = ctx.mem.neutralNote or {}
				if not ctx.mem.neutralNote[tier] then
					ctx.mem.neutralNote[tier] = true
					U.note(ctx.bot, "KLV neutral slot empty at tier " .. tier)
				end
			end
		end
	end
	return false
end

-- ------------------------------------------------------------------------------------------------ slots
-- One fix per call at most: a swap into the main six, a sale at the shop, the neutral slot.
function M.Think(ctx)
	local m = ctx.mem
	if not U.every(m, "inv", U.knob("kl_inv_tick", 0.5)) then return nil end
	local bot = ctx.bot
	if not bot:IsAlive() then return nil end
	local inv = M.Scan(ctx)
	if neutralThink(ctx, inv) then return "neutral" end
	-- the main six against the backpack
	local lowMain, lowScore, emptyMain
	for _, s in ipairs(M.MAIN) do
		local n = inv.slot[s]
		if n == nil then emptyMain = emptyMain or s
		else
			local sc = score(ctx, n)
			if lowScore == nil or sc < lowScore then lowMain, lowScore = s, sc end
		end
	end
	local highBag, highScore, emptyBag
	for _, s in ipairs(M.BAG) do
		local n = inv.slot[s]
		if n == nil then emptyBag = emptyBag or s
		else
			local sc = score(ctx, n)
			if highScore == nil or sc > highScore then highBag, highScore = s, sc end
		end
	end
	if highBag ~= nil and highScore > 1 then
		local target = nil
		local hold = m.keepMainFree ~= nil and GameTime() < m.keepMainFree and GameTime() > m.keepMainFree - 10
		if emptyMain ~= nil then
			if not hold then target = emptyMain end
		elseif lowMain ~= nil and highScore > lowScore + U.knob("kl_swap_margin", 150) then target = lowMain end
		if target ~= nil then
			if calm(ctx) and ready(ctx, "bag") then
				swap(ctx, highBag, target, inv.slot[highBag])
				settled(ctx, "bag")
				return "swap"
			end
			return nil
		end
	end
	settled(ctx, "bag")
	-- selling, only at a shop: an early item goes when the slots are full and something waits (stash, courier, a
	-- better item in the backpack), or when its minute has come and the bot is home anyway
	if not atShop(bot) then return nil end
	-- the build's own pairs: { have, sell, ... } = once the first is bought, the second goes
	local pairPick = nil
	do
		local b = Build ~= nil and Build(ctx) or nil
		local pairs_ = b and b.sell
		if type(pairs_) == "table" then
			for i = 1, #pairs_ - 1, 2 do
				local have, gone = pairs_[i], pairs_[i + 1]
				if (inv.n[have] or 0) > 0 and not M.KEEP[gone] then
					for slot = 0, 8 do
						if inv.slot[slot] == gone then pairPick = slot break end
					end
				end
				if pairPick ~= nil then break end
			end
		end
	end
	if pairPick ~= nil and ready(ctx, "sell") then
		if sell(ctx, pairPick, inv.slot[pairPick]) then settled(ctx, "sell") return "sell" end
	end
	local mainFree, bagFree = M.FreeSlots(ctx)
	local waiting = #inv.courier > 0
	for _, s in ipairs(M.STASH) do if inv.slot[s] ~= nil then waiting = true end end
	local full = mainFree + bagFree == 0
	local need = needed(ctx)
	local mins = (ctx.t or 0) / 60
	local pick, pickScore, pickName
	for slot = 0, 8 do
		local n = inv.slot[slot]
		local from = n and M.JUNK[n]
		if from ~= nil and not M.KEEP[n] and not need[n] and not bearHeld(m, n) and (mins >= from or (full and waiting)) then
			local sc = score(ctx, n)
			if pickScore == nil or sc < pickScore then pick, pickScore, pickName = slot, sc, n end
		end
	end
	-- full with finished items only and a better one waiting: the cheapest finished item goes
	if pick == nil and full and waiting then
		for slot = 0, 8 do
			local n = inv.slot[slot]
			if n ~= nil and not M.KEEP[n] and not need[n] and not isNeutral(n) and not isToken(n) and not bearHeld(m, n) then
				local sc = score(ctx, n)
				if pickScore == nil or sc < pickScore then pick, pickScore, pickName = slot, sc, n end
			end
		end
	end
	if pick ~= nil and (full or (bagFree < 3 and mins >= math.max(U.knob("kl_sell_tidy", 10), M.JUNK[pickName] or 99))) and ready(ctx, "sell") then
		if sell(ctx, pick, pickName) then settled(ctx, "sell") return "sell" end
	end
	return nil
end

return M
