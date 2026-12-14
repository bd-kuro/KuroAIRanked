-- KuroLadder engine: item actives. Each rule answers "use it now?" for one item in one situation and returns an
-- order for Cast.Issue (so reaction time, cast point and the no-cancel rule apply). Items with a rule here are the
-- engine's; every other item (consumables, wards, armlet ...) stays with the old base's item usage.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local M = {}
local max, min = math.max, math.min

local function foesWithin(ctx, r)
	local n, near, nd = 0, nil, nil
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc then
			local d = U.dist(ctx.me.loc, v.loc)
			if d <= r then n = n + 1 end
			if nd == nil or d < nd then near, nd = v, d end
		end
	end
	return n, near, nd
end
M.FoesWithin = foesWithin

local function pref(ctx, item, key, default)
	local it = ctx.hero and ctx.hero.items and ctx.hero.items[item]
	if type(it) == "table" and it[key] ~= nil then return it[key] end
	return default
end

local function disabledFor(v)
	return v.stunned == true
end

-- name -> function(ctx, sit, F) -> order fields or nil. `sit` is ctx.sit.
local R = {}

R.item_black_king_bar = function(ctx, sit, F)
	if sit ~= "fight" or ctx.me.immune then return nil end
	local n = foesWithin(ctx, 900)
	if n < pref(ctx, "bkb", "minHeroes", 2) then return nil end
	-- when their spells are about to matter: the bot is the target of a seen fight and they have disables left
	if F.them.lock < 0.5 and F.them.burst < ctx.me.hp * 0.3 then return nil end
	if not (F.shouldFight or ctx.me.lastHitByHero < 1.5) then return nil end
	return { on = "self", why = "bkb " .. n .. " near", prio = 0.85 }
end

local function blinkOut(ctx, sit, F)
	if sit ~= "retreat" then return nil end
	if pref(ctx, "blink", "mode", "both") == "init" then return nil end
	local n, near, nd = foesWithin(ctx, 900)
	if n == 0 then return nil end
	local to = ctx.safe
	if to == nil then return nil end
	return { on = "point", loc = U.toward(ctx.me.loc, to, 1150), why = "blink out", prio = 0.9 }
end
R.item_blink, R.item_overwhelming_blink, R.item_swift_blink, R.item_arcane_blink = blinkOut, blinkOut, blinkOut, blinkOut

local function force(ctx, sit, F)
	local n, near, nd = foesWithin(ctx, 600)
	if sit == "retreat" and n > 0 then
		-- only when already facing away from them (force goes where the hero looks)
		if ctx.safe ~= nil and U.angleTo(ctx.bot, ctx.safe) < 35 then return { on = "target", target = ctx.bot, why = "force out", prio = 0.88 } end
		return nil
	end
	local a = Fight.Save(ctx)
	if a ~= nil and a.unit ~= ctx.bot and ctx.base ~= nil and U.angleTo(a.unit, ctx.base) < 60 then
		return { on = "target", target = a.unit, why = "force save", prio = 0.9 }
	end
	return nil
end
R.item_force_staff, R.item_hurricane_pike = force, force

R.item_glimmer_cape = function(ctx, sit, F)
	local a = Fight.Save(ctx)
	if a ~= nil then return { on = "target", target = a.unit, why = "glimmer save", prio = 0.9 } end
	if sit == "retreat" and ctx.me.lastHitByHero < 1.5 then return { on = "target", target = ctx.bot, why = "glimmer self", prio = 0.85 } end
	return nil
end

local function eul(ctx, sit, F)
	-- stop a channel in reach, or lift the bot out of a lost spot
	for _, v in ipairs(ctx.foes) do
		if v.live and v.unit and U.seen(v.unit) and v.unit:IsChanneling() and Cast.InRange(ctx, "item_cyclone", v) then
			return { on = "target", target = v.unit, why = "eul channel", prio = 0.9 }
		end
	end
	if sit == "retreat" and ctx.me.hpPct < 0.3 and foesWithin(ctx, 350) > 0 and ctx.me.lastHitByHero < 1 then
		return { on = "target", target = ctx.bot, why = "eul self", prio = 0.8 }
	end
	return nil
end
R.item_cyclone, R.item_wind_waker = eul, eul

local function onTarget(why, opts)
	opts = opts or {}
	return function(ctx, sit, F)
		if sit ~= "fight" or F.target == nil then return nil end
		local v = F.target
		if not F.shouldFight and F.targetWhy ~= "kill" then return nil end
		if opts.notDisabled and disabledFor(v) then return nil end
		if v.immune and not opts.pierce then return nil end
		return { on = "target", target = v.unit, why = why, prio = opts.prio or 0.7, walk = opts.walk }
	end
end
R.item_sheepstick = onTarget("hex", { notDisabled = true, prio = 0.85 })
R.item_orchid = onTarget("orchid")
R.item_bloodthorn = onTarget("bloodthorn")
R.item_abyssal_blade = onTarget("abyssal", { notDisabled = true, pierce = true, prio = 0.85 })
R.item_rod_of_atos = onTarget("atos", { notDisabled = true })
R.item_nullifier = onTarget("nullifier")
R.item_diffusal_blade = onTarget("diffusal")
R.item_disperser = onTarget("disperser")
R.item_urn_of_shadows = onTarget("urn", { prio = 0.5 })
R.item_spirit_vessel = onTarget("vessel", { prio = 0.55 })
R.item_ethereal_blade = onTarget("ethereal")
R.item_solar_crest = onTarget("crest", { prio = 0.5 })
R.item_medallion_of_courage = onTarget("medallion", { prio = 0.5 })
for _, n in ipairs({ "item_dagon", "item_dagon_2", "item_dagon_3", "item_dagon_4", "item_dagon_5" }) do
	R[n] = function(ctx, sit, F)
		local v = F.target
		if v == nil or v.immune or v.hp == nil then return nil end
		if Cast.Damage(ctx, n, v) >= v.hp or (sit == "fight" and F.shouldFight) then return { on = "target", target = v.unit, why = "dagon", prio = 0.8 } end
		return nil
	end
end
R.item_gungir = function(ctx, sit, F)
	if sit ~= "fight" or F.target == nil or not F.shouldFight then return nil end
	return { on = "point", target = F.target, aim = "lead", why = "gleipnir", prio = 0.75 }
end
R.item_heavens_halberd = function(ctx, sit, F)
	if sit ~= "fight" then return nil end
	local best, bd
	for _, v in ipairs(ctx.foes) do
		if v.live and v.unit and not v.immune and (bd == nil or (v.dmg or 0) > bd) then best, bd = v, v.dmg or 0 end
	end
	if best == nil then return nil end
	return { on = "target", target = best.unit, why = "halberd", prio = 0.7 }
end

local function selfInFight(why, cond, prio)
	return function(ctx, sit, F)
		if sit ~= "fight" or not F.shouldFight then return nil end
		if cond ~= nil and not cond(ctx, F) then return nil end
		return { on = "self", why = why, prio = prio or 0.6 }
	end
end
R.item_manta = selfInFight("manta", function(ctx, F) return ctx.me.silenced or ctx.me.rooted or foesWithin(ctx, 500) > 0 end)
R.item_satanic = selfInFight("satanic", function(ctx, F) return ctx.me.hpPct < 0.45 and foesWithin(ctx, 400) > 0 end, 0.85)
R.item_blade_mail = selfInFight("blade mail", function(ctx, F) return ctx.me.lastHitByHero < 0.8 and F.threatToMe > ctx.me.hp * 0.12 end)
R.item_shivas_guard = selfInFight("shiva", function(ctx, F) return foesWithin(ctx, 700) > 0 end)
R.item_mask_of_madness = selfInFight("mom", function(ctx, F) return F.target ~= nil and U.dist(ctx.me.loc, F.target.loc) < ctx.me.range + 200 and F.odds > 0.6 end)
R.item_mjollnir = function(ctx, sit, F)
	if sit ~= "fight" or not F.shouldFight then return nil end
	return { on = "target", target = ctx.bot, why = "mjollnir", prio = 0.5 }
end
R.item_lotus_orb = function(ctx, sit, F)
	if sit ~= "fight" and sit ~= "retreat" then return nil end
	local a = Fight.Save(ctx)
	if a ~= nil then return { on = "target", target = a.unit, why = "lotus ally", prio = 0.8 } end
	if ctx.me.lastHitByHero < 1 and F.them.lock > 0.5 then return { on = "target", target = ctx.bot, why = "lotus self", prio = 0.7 } end
	return nil
end
local function teamAura(why, hpNeed)
	return function(ctx, sit, F)
		if sit ~= "fight" and sit ~= "retreat" then return nil end
		local hurt = ctx.me.hpPct < hpNeed and 1 or 0
		for _, a in ipairs(ctx.allies) do
			if a.alive and a.hpPct < hpNeed and U.dist(a.loc, ctx.me.loc) < 1100 then hurt = hurt + 1 end
		end
		if hurt >= 1 and (F.seen or 0) > 0 then return { on = "self", why = why, prio = 0.75 } end
		return nil
	end
end
R.item_mekansm = teamAura("mek", 0.55)
R.item_guardian_greaves = teamAura("greaves", 0.55)
R.item_pipe = teamAura("pipe", 0.8)
R.item_crimson_guard = teamAura("crimson", 0.8)
R.item_phase_boots = function(ctx, sit, F)
	if sit == "retreat" or (sit == "fight" and F.target ~= nil and U.dist(ctx.me.loc, F.target.loc) > ctx.me.range + 150) then
		return { on = "self", why = "phase", prio = 0.3, instant = true }
	end
	return nil
end
local function invis(ctx, sit, F)
	if sit == "retreat" and foesWithin(ctx, 1000) > 0 and ctx.me.lastHitByHero < 2 then return { on = "self", why = "invis out", prio = 0.85 } end
	return nil
end
R.item_invis_sword, R.item_silver_edge = invis, invis

-- consumables (the engine's own once it runs a bot alone; under the old base these names are simply taken over)
R.item_flask = function(ctx, sit, F)
	-- (review 2: it waited for three quiet seconds that never come in a harassed lane.) A hero's hit ends it, so:
	-- once nobody has hit the bot for 1.5 s and no enemy hero stands within his reach of it. Under 45% the bot also
	-- steps back for it (brain.lua laneCareful).
	-- (PM, L18: regen in lane early, so a trip home is rare: from 70%, not 60%)
	if ctx.me.hpPct > U.knob("kl_flask_hp", 0.7) or ctx.me.lastHitByHero < 1.5 or ctx.bot:HasModifier("modifier_flask_healing") then return nil end
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc and U.dist(v.loc, ctx.me.loc) < (v.range or 150) + 150 then return nil end
	end
	return { on = "target", target = ctx.bot, why = "salve", prio = 0.6, instant = true }
end
R.item_clarity = function(ctx, sit, F)
	if ctx.me.manaPct > 0.4 or ctx.me.lastHitByHero < 3 or ctx.bot:HasModifier("modifier_clarity_potion") or sit == "fight" then return nil end
	return { on = "target", target = ctx.bot, why = "clarity", prio = 0.4, instant = true }
end
local function stick(ctx, sit, F)
	if ctx.me.hpPct < U.knob("kl_wand_hp", 0.45) and ctx.me.lastHitByHero < 2 then return { on = "self", why = "wand", prio = 0.85 } end
	return nil
end
R.item_magic_stick, R.item_magic_wand, R.item_holy_locket = stick, stick, stick
R.item_faerie_fire = function(ctx, sit, F)
	if ctx.me.hpPct < 0.18 and ctx.me.lastHitByHero < 1.5 then return { on = "self", why = "faerie fire", prio = 0.9 } end
	return nil
end
R.item_enchanted_mango = function(ctx, sit, F)
	if sit == "fight" and ctx.me.mana < 100 and F.shouldFight then return { on = "self", why = "mango", prio = 0.5 } end
	return nil
end
R.item_tango = function(ctx, sit, F)
	-- (review 2: it needed no enemy within 600, which a lane never offers.) Harass does not end a tango: eaten
	-- whenever the bot is under 75% and a tree is at hand.
	if ctx.me.hpPct > 0.75 or sit == "fight" or ctx.bot:HasModifier("modifier_tango_heal") then return nil end
	local okT, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, 700)
	if not okT or type(trees) ~= "table" or trees[1] == nil then return nil end
	-- (L10: Sven 50 "casts" and Jugg 74 in ten minutes, heal 25%. The order went to the first tree in the list,
	-- up to 700 away; the walk to it was replaced by the lane's next step and the order given again, for ever,
	-- and the tango was never eaten.) The nearest tree: at once when it is in reach, a short walk (held until it
	-- is eaten) when it is within 450 and no enemy hero is near, else not now.
	local best, bd
	for i = 1, math.min(#trees, 12) do
		local okL, tl = pcall(GetTreeLocation, trees[i])
		if okL and tl ~= nil then
			local d = U.dist(tl, ctx.me.loc)
			if bd == nil or d < bd then best, bd = trees[i], d end
		end
	end
	if best == nil then best, bd = trees[1], 0 end
	if bd <= 220 then return { on = "tree", tree = best, why = "tango", prio = 0.45, instant = true } end
	if bd > U.knob("kl_tango_walk", 450) or sit == "retreat" then return nil end
	for _, v in ipairs(ctx.foes or {}) do
		if v.live and v.loc and U.dist(v.loc, ctx.me.loc) < 900 then return nil end
	end
	return { on = "tree", tree = best, why = "tango walk", prio = 0.45, instant = true, hold = (bd - 150) / math.max(200, ctx.me.ms or 300) + 0.2 }
end

-- the rest of the actives (Arcane Boots, Midas, Bottle, Armlet, ...: kl/mech/items_more.lua) join this table
do
	local okX, X = pcall(require, GetScriptDirectory() .. "/kl/mech/items_more")
	if okX and type(X) == "table" and X.Add then X.Add(R, M) else M.moreError = tostring(X) end
end
M.Rules = R
M.OWNED = {}
for name in pairs(R) do M.OWNED[name] = true end

-- One item order for this frame, or nil. Looks at what the bot carries once a second.
-- items whose save use belongs to the role when the role has save logic of its own (role.Saves = true, or a
-- role.Save function): its priority and rating then apply once
M.SAVE_ITEMS = { item_glimmer_cape = true, item_force_staff = true, item_hurricane_pike = true, item_lotus_orb = true }
function M.Think(ctx)
	local m = ctx.mem
	local roleSaves = ctx.role ~= nil and (ctx.role.Saves == true or type(ctx.role.Save) == "function")
	if m.itemList == nil or U.every(m, "items", 1.0) then
		local list = {}
		for _, slot in ipairs({ 0, 1, 2, 3, 4, 5, 15, 16 }) do
			local it = ctx.bot:GetItemInSlot(slot)
			if it ~= nil and R[it:GetName()] ~= nil then list[#list + 1] = it:GetName() end
		end
		m.itemList = list
	end
	if #m.itemList == 0 then return nil end
	local F = ctx.fight
	local best
	for i = 1, #m.itemList do
		local name = m.itemList[i]
		if Cast.Ready(ctx, name) ~= nil and not (roleSaves and M.SAVE_ITEMS[name] and ctx.sit ~= "retreat") then
			local o = R[name](ctx, ctx.sit, F)
			if o ~= nil then
				o.ability = name
				if best == nil or (o.prio or 0.5) > (best.prio or 0.5) then best = o end
			end
		end
	end
	return best
end

return M
