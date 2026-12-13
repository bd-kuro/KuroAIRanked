-- KuroLadder engine: item actives that items.lua does not cover, added to its rule table (items.lua calls Add once
-- at load). Same shape: name -> function(ctx, sit, F) -> order fields or nil; the order goes through Cast.Issue, so
-- the bot's reaction time and the no-cancel rule apply. Written for the full takeover, where nobody else presses
-- these: Arcane Boots, Hand of Midas, Bottle, Armlet, Soul Ring, Ghost Scepter, Moon Shard and Roshan's Aghanim's
-- items (consumed), Cheese, Refresher Shard, Smoke (Roshan) and Dust in general play, Mekansm / Guardian Greaves by
-- the health their team is missing, Phase Boots on every walk, Power Treads switching (from kl_treads_switch).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local X = {}
local max, min = math.max, math.min

local function opt(path)
	local ok, d = pcall(require, GetScriptDirectory() .. path)
	return (ok and type(d) == "table") and d or {}
end
local Heroes = opt("/kl/data/heroes")

local function foesWithin(ctx, r)
	local n = 0
	for _, v in ipairs(ctx.foes or {}) do
		if v.live and v.loc and U.dist(ctx.me.loc, v.loc) <= r then n = n + 1 end
	end
	return n
end
local function charges(ctx, name)
	local it = Cast.Handle(ctx, name)
	if it == nil then return 0 end
	local ok, n = pcall(it.GetCurrentCharges, it)
	return (ok and type(n) == "number") and n or 0
end
local function val(ctx, name, key, default)
	local ok, v = pcall(Cast.Val, ctx, name, key)
	if ok and type(v) == "number" and v > 0 then return v end
	return default
end
local function atFountain(ctx)
	local ok, d = pcall(ctx.bot.DistanceFromFountain, ctx.bot)
	return ok and type(d) == "number" and d < 900
end
local function busyFight(sit) return sit == "fight" or sit == "retreat" end
local function mana(a)
	-- an ally record's missing mana (records carry mana and the share)
	if a.mana == nil or a.manaPct == nil or a.manaPct <= 0 then return 0 end
	return a.mana / a.manaPct - a.mana
end

function X.Add(R, M)
	-- ------------------------------------------------------------------------------------------ mana and regen
	R.item_arcane_boots = function(ctx, sit, F)
		local amt = val(ctx, "item_arcane_boots", "replenish_amount", 150)
		local mine = ctx.me.maxMana - ctx.me.mana
		local theirs = 0
		for _, a in ipairs(ctx.allies or {}) do
			if a.alive and a.loc and U.dist(a.loc, ctx.me.loc) < val(ctx, "item_arcane_boots", "replenish_radius", 1200) - 100 then
				theirs = theirs + min(amt, mana(a))
			end
		end
		if mine >= amt * U.knob("kl_arcane_self", 0.9) or (mine >= amt * 0.4 and mine + theirs >= amt * 1.6)
			or (sit == "fight" and mine >= amt * 0.5) then
			return { on = "self", why = "arcane", prio = 0.4 }
		end
		return nil
	end
	R.item_soul_ring = function(ctx, sit, F)
		if ctx.me.hpPct < U.knob("kl_soul_ring_hp", 0.45) or sit == "retreat" or ctx.me.manaPct > 0.55 then return nil end
		if (sit == "fight" and F.shouldFight) or ((sit == "farm" or sit == "push") and #ctx.creeps.enemy + #ctx.creeps.neutral >= 3) then
			return { on = "self", why = "soul ring", prio = 0.45, instant = true }
		end
		return nil
	end
	-- Bottle: at the fountain it refills itself, so it is drunk there; elsewhere when enough is missing, not while a
	-- hero is hitting the bot (hero damage breaks it).
	R.item_bottle = function(ctx, sit, F)
		if charges(ctx, "item_bottle") <= 0 or ctx.bot:HasModifier("modifier_bottle_regeneration") then return nil end
		local hp = val(ctx, "item_bottle", "health_restore", 110)
		local mp = val(ctx, "item_bottle", "mana_restore", 60)
		local missH, missM = ctx.me.maxHp - ctx.me.hp, ctx.me.maxMana - ctx.me.mana
		if atFountain(ctx) then
			if missH > 20 or missM > 20 then return { on = "self", why = "bottle fountain", prio = 0.3, instant = true } end
			return nil
		end
		if ctx.me.lastHitByHero < U.knob("kl_bottle_safe", 3) or sit == "fight" then return nil end
		if (missH >= hp and missM >= mp) or missH >= 2 * hp or (missM >= 2 * mp and ctx.me.manaPct < 0.5) or ctx.me.hpPct < 0.45 then
			return { on = "self", why = "bottle", prio = 0.45 }
		end
		return nil
	end

	-- ------------------------------------------------------------------------------------------ Midas
	-- On the biggest creep in reach (siege, a large neutral). A good player waits a few seconds for one; a weaker
	-- one presses it on whatever is there (rating: kl_midas_wait seconds at the top).
	R.item_hand_of_midas = function(ctx, sit, F)
		local range = val(ctx, "item_hand_of_midas", "cast_range", 600)
		local best, bestHp
		for _, list in ipairs({ ctx.creeps.enemy or {}, ctx.creeps.neutral or {} }) do
			for _, c in ipairs(list) do
				if U.seen(c) and U.dist(c:GetLocation(), ctx.me.loc) <= range + 100 then
					local okA, anc = pcall(c.IsAncientCreep, c)
					local okI, imm = pcall(c.IsMagicImmune, c)
					if not (okA and anc) and not (okI and imm) then
						local hp = c:GetMaxHealth()
						if bestHp == nil or hp > bestHp then best, bestHp = c, hp end
					end
				end
			end
		end
		local m = ctx.mem
		local t = GameTime()
		-- (since when it has been ready: the rule is asked every frame while it is)
		if m.midasSince == nil or t - (m.midasSeen or t) > 2 or t < m.midasSince then m.midasSince = t end
		m.midasSeen = t
		if best == nil or busyFight(sit) then return nil end
		local wait = U.knob("kl_midas_wait", 12) * (ctx.P.perfect and 1 or (ctx.P.s or 0.5))
		if bestHp < U.knob("kl_midas_big", 800) and t - m.midasSince < wait then return nil end
		m.midasSince = nil
		return { on = "target", target = best, why = "midas", prio = 0.35, walk = false }
	end

	-- ------------------------------------------------------------------------------------------ fight self-buffs
	-- Armlet: on for a fight (it drains health: never at low health), off a few seconds after it.
	R.item_armlet = function(ctx, sit, F)
		local ab = Cast.Handle(ctx, "item_armlet")
		if ab == nil then return nil end
		local okT, on = pcall(ab.GetToggleState, ab)
		on = okT and on == true
		local m = ctx.mem
		local t = GameTime()
		if m.armletAt ~= nil and t - m.armletAt < 1 and t >= m.armletAt then return nil end
		local tg = F and F.target
		local fighting = (sit == "fight" and tg ~= nil and tg.loc ~= nil and U.dist(tg.loc, ctx.me.loc) < ctx.me.range + 450)
			or (sit ~= "retreat" and ctx.me.lastHitByHero < 1 and foesWithin(ctx, 600) > 0)
			or (sit == "farm" and #(ctx.creeps.neutral or {}) >= 3 and ctx.P.s > 0.6)
		if fighting then m.armletWant = t end
		if not on and fighting and ctx.me.hp > U.knob("kl_armlet_hp", 300) then
			m.armletAt = t
			return { on = "toggle", why = "armlet on", prio = 0.6, instant = true }
		end
		if on and not fighting and (m.armletWant == nil or t - m.armletWant > U.knob("kl_armlet_off", 3)) then
			m.armletAt = t
			return { on = "toggle", why = "armlet off", prio = 0.3, instant = true }
		end
		return nil
	end
	-- Ghost Scepter: right-clickers on the bot and it is losing health fast.
	R.item_ghost = function(ctx, sit, F)
		if not busyFight(sit) or ctx.me.lastHitByHero > 1 or ctx.me.hpPct > 0.5 then return nil end
		if sit == "fight" and F.shouldFight and ctx.me.hpPct > 0.3 then return nil end
		local hitters = 0
		for _, v in ipairs(ctx.foes or {}) do
			if v.live and v.loc and U.dist(v.loc, ctx.me.loc) <= (v.range or 150) + 250 and (v.dmg or 0) > 60 then hitters = hitters + 1 end
		end
		if hitters == 0 or (F.threatToMe or 0) < ctx.me.hp * 0.1 then return nil end
		return { on = "self", why = "ghost", prio = 0.85 }
	end
	R.item_cheese = function(ctx, sit, F)
		if ctx.me.hpPct > 0.25 then return nil end
		if ctx.me.lastHitByHero < 2 or (F.threatToMe or 0) * 2 > ctx.me.hp then return { on = "self", why = "cheese", prio = 0.95 } end
		return nil
	end
	-- Refresher Shard: the ultimate was just used in a fight that goes on.
	R.item_refresher_shard = function(ctx, sit, F)
		if sit ~= "fight" or not F.shouldFight then return nil end
		local last = ctx.mem.lastCast
		if last == nil or GameTime() - last.at > U.knob("kl_shard_after", 6) then return nil end
		local ab = ctx.bot:GetAbilityByName(last.name)
		if ab == nil then return nil end
		local okU, ult = pcall(ab.IsUltimate, ab)
		local okC, cd = pcall(ab.GetCooldownTimeRemaining, ab)
		if okU and ult and okC and type(cd) == "number" and cd > 20 then return { on = "self", why = "refresher shard", prio = 0.8 } end
		return nil
	end

	-- ------------------------------------------------------------------------------------------ consumed on the spot
	local function consume(why)
		return function(ctx, sit, F)
			if busyFight(sit) or foesWithin(ctx, 1200) > 0 then return nil end
			return { on = "self", why = why, prio = 0.2 }
		end
	end
	R.item_ultimate_scepter_roshan = consume("blessing")
	R.item_aghanims_shard_roshan = consume("shard")
	R.item_moon_shard = function(ctx, sit, F)
		if busyFight(sit) or foesWithin(ctx, 1200) > 0 then return nil end
		return { on = "target", target = ctx.bot, why = "moon shard", prio = 0.2 }
	end

	-- ------------------------------------------------------------------------------------------ vision and smoke
	-- Dust: an enemy that vanished next to the bot where the team has vision went invisible (only what was seen).
	R.item_dust = function(ctx, sit, F)
		local t = GameTime()
		for _, v in pairs(ctx.view or {}) do
			if type(v) == "table" and v.alive and not v.live and v.loc and v.lostAt and t - v.lostAt < 1.5 and t >= v.lostAt
				and U.dist(v.loc, ctx.me.loc) < U.knob("kl_dust_r", 900) then
				local okV, vis = pcall(IsLocationVisible, v.loc)
				if okV and vis then return { on = "self", why = "dust", prio = 0.9 } end
			end
		end
		return nil
	end
	-- Smoke on the way to a Roshan the team has called, with enemies unaccounted for and two of ours together. The
	-- pos 4's gank smoke is team/gank.lua's.
	R.item_smoke_of_deceit = function(ctx, sit, F)
		local W = ctx.W
		local plan = W and W.plan
		if plan == nil or plan.kind ~= "roshan" or foesWithin(ctx, 1600) > 0 then return nil end
		if ctx.bot:HasModifier("modifier_smoke_of_deceit") then return nil end
		local T = ctx.teamMod
		local S = T and T.State and T.State() or nil
		local pit = (S and S.pit) or plan.loc
		if pit == nil then return nil end
		local d = U.dist(ctx.me.loc, pit)
		if d < 1500 or d > 5000 then return nil end
		if (W.missing or 0) < 2 then return nil end
		local near, lowest = 0, true
		for _, a in ipairs(ctx.allies or {}) do
			if a.alive and a.loc and U.dist(a.loc, ctx.me.loc) < 900 then
				near = near + 1
				if a.unit ~= nil then
					local okM, sm = pcall(a.unit.HasModifier, a.unit, "modifier_smoke_of_deceit")
					if okM and sm then return nil end
				end
				if (a.pid or 99) < ctx.pid and (a.pos or 9) >= 4 then lowest = false end
			end
		end
		if near < 1 or not lowest then return nil end
		if not ctx.P.perfect and not Rating.Roll(ctx.bot, "roshSmoke", 0.3 + 0.7 * (ctx.P.s or 0.5), 60) then return nil end
		return { on = "self", why = "smoke rosh", prio = 0.5 }
	end

	-- ------------------------------------------------------------------------------------------ team heals
	local function teamHeal(name, amountKey, amountDefault, why)
		return function(ctx, sit, F)
			local amt = val(ctx, name, amountKey, amountDefault)
			local radius = val(ctx, name, "replenish_radius", 1200) - 100
			local need = min(amt, ctx.me.maxHp - ctx.me.hp)
			local low = ctx.me.hpPct < 0.4 and ctx.me.lastHitByHero < 3
			for _, a in ipairs(ctx.allies or {}) do
				if a.alive and a.loc and a.hp and a.maxHp and U.dist(a.loc, ctx.me.loc) < radius then
					need = need + min(amt, a.maxHp - a.hp)
					if a.hpPct ~= nil and a.hpPct < 0.4 and (F.seen or 0) > 0 then low = true end
				end
			end
			if need >= amt * U.knob("kl_mek_need", 1.8) or (low and (F.seen or 0) > 0) then
				return { on = "self", why = why, prio = 0.75 }
			end
			-- Greaves also dispels and saves its owner
			if name == "item_guardian_greaves" and ctx.me.hpPct < 0.3 and ctx.me.lastHitByHero < 2 then
				return { on = "self", why = why .. " self", prio = 0.85 }
			end
			return nil
		end
	end
	R.item_mekansm = teamHeal("item_mekansm", "heal_amount", 275, "mek")
	R.item_guardian_greaves = teamHeal("item_guardian_greaves", "replenish_health", 325, "greaves")

	-- ------------------------------------------------------------------------------------------ boots
	-- Phase Boots on every walk worth it (players press it whenever it is up and they are going somewhere).
	R.item_phase_boots = function(ctx, sit, F)
		if sit == "retreat" then return { on = "self", why = "phase out", prio = 0.3, instant = true } end
		if sit == "fight" then
			local tg = F.target
			if tg ~= nil and tg.loc ~= nil and U.dist(ctx.me.loc, tg.loc) > ctx.me.range + 150 then return { on = "self", why = "phase in", prio = 0.3, instant = true } end
			return nil
		end
		local it = ctx.intent
		local loc = it and it.loc
		if loc ~= nil and U.dist(ctx.me.loc, loc) > U.knob("kl_phase_walk", 900) then return { on = "self", why = "phase walk", prio = 0.2 } end
		return nil
	end
	-- Power Treads: the hero's main attribute; from kl_treads_switch (rating) strength when running or hit low.
	-- Clicking cycles strength -> intelligence -> agility -> strength.
	local STR, AGI, INT = 0, 1, 2
	pcall(function()
		if type(ATTRIBUTE_STRENGTH) == "number" then STR, AGI, INT = ATTRIBUTE_STRENGTH, ATTRIBUTE_AGILITY, ATTRIBUTE_INTELLECT end
	end)
	X.TREADS = { STR = STR, AGI = AGI, INT = INT }
	R.item_power_treads = function(ctx, sit, F)
		local ab = Cast.Handle(ctx, "item_power_treads")
		if ab == nil then return nil end
		local okS, stat = pcall(ab.GetPowerTreadsStat, ab)
		if not okS or type(stat) ~= "number" then return nil end
		local h = Heroes[ctx.name]
		local attr = h and h.attr or "str"
		local want = (attr == "agi" and AGI) or (attr == "int" and INT) or STR
		local switcher = ctx.P.perfect or (ctx.P.s or 0.5) >= U.knob("kl_treads_switch", 0.45)
		if switcher and (sit == "retreat" or (ctx.me.hpPct < 0.4 and ctx.me.lastHitByHero < 2)) then want = STR end
		if stat == want then return nil end
		if not switcher and busyFight(sit) then return nil end
		local m = ctx.mem
		local t = GameTime()
		if m.treadsAt ~= nil and t - m.treadsAt < 0.12 and t >= m.treadsAt then return nil end
		m.treadsAt = t
		return { on = "self", why = "treads", prio = 0.25, instant = true }
	end
end

return X
