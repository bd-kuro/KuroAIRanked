-- Abaddon (heroes2). Position: 5 / 4 (and 1 / 3).
--
-- Mist Coil (unit 625, either team, 5-8 s cd): 95-320 magic damage to an enemy or the same as a heal to an ally;
--   costs Abaddon 40% of it as his own hp (Borrowed Time turns that into a heal). Strong use: the heal on a hurt
--   team-mate (the save), the last-hit-on-a-hero kill, lane harass when his hp can pay; weak use: coiling while low
--   himself, coiling a full-hp ally.
-- Aphotic Shield (ally unit 550, 7-13 s cd): absorbs 120-210 for 12 s and applies a basic dispel to the target
--   (stuns, roots, slows, silences come off). Strong use: the stunned / rooted / silenced team-mate first, then the
--   one being focused, himself in lane; weak use: on whoever is closest, before anybody is hit.
-- Curse of Avernus / Frostmourne (passive): slow on hits, attack speed for allies hitting the cursed.
-- Borrowed Time (ultimate, no target, 65-85 s cd, auto at 400 hp when ready): all damage heals him for 4-6 s and it
--   dispels him. Strong use: pressed early when a burst is coming on him or he is held by a dispellable debuff while
--   still able to act (root, slow, silence counts only through the auto trigger), to soak a fight; weak use: waits for
--   the auto trigger only.
-- Withering Mist (innate passive).
-- Combos: Borrowed Time then Mist Coil on allies (the self-damage heals him); Shield + Coil on one target.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_abaddon"

local COIL, SHIELD, CURSE, BORROWED = "abaddon_death_coil", "abaddon_aphotic_shield", "abaddon_frostmourne", "abaddon_borrowed_time"
H.spells = { [COIL] = { manual = true }, [SHIELD] = { manual = true }, [BORROWED] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_solar_crest = { mode = "save" } }

local function held(u)
	if u == nil or not U.seen(u) then return false end
	local s1, a = pcall(u.IsStunned, u)
	local s2, b = pcall(u.IsSilenced, u)
	local s3, c = pcall(u.IsRooted, u)
	local s4, d = pcall(u.IsHexed, u)
	return (s1 and a) or (s2 and b) or (s3 and c) or (s4 and d)
end
H.Held = held

local function borrowedOn(ctx)
	local ok, v = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_abaddon_borrowed_time")
	return ok and v == true
end

-- the coil's cost to him (40% of the heal / damage, from the data), unless Borrowed Time turns it into a heal
local function coilCost(ctx)
	if borrowedOn(ctx) then return 0 end
	local pct = Cast.Val(ctx, COIL, "self_damage_pct")
	if pct <= 0 then pct = 40 end
	return Cast.Val(ctx, COIL, "damage_heal") * pct / 100
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local inFight = sit == "fight" or sit == "retreat" or sit == "defend" or sit == "gank"

	-- 1. Borrowed Time: early when the burst on him would kill him, or he is held by something it dispels
	if Cast.Ready(ctx, BORROWED) and #foes > 0 and inFight then
		local threat = F.threatToMe or 0
		local early = L.Knows(ctx, "borrowedearly", 0.35)
		if early and me.lastHitByHero < 1.5 and (me.hp < L.Est(ctx, "btburst", threat * 2.5) or me.rooted) then
			return L.O(BORROWED, "self", "borrowed time", 0.93, { instant = true })
		end
	end

	-- 2. Aphotic Shield: the held team-mate first (dispel), then the focused one, then himself
	if Cast.Ready(ctx, SHIELD) then
		local range = Cast.Range(ctx, SHIELD) + 150
		if #foes > 0 then
			for _, a in ipairs(L.Allies(ctx, range)) do
				if held(a.unit) and #L.Foes(ctx, 900, a.loc) > 0 then return L.O(SHIELD, "target", "shield dispel", 0.92, { target = a.unit }) end
			end
			if held(ctx.bot) and not me.stunned and not me.silenced and not me.hexed then
				return L.O(SHIELD, "target", "shield self dispel", 0.9, { target = ctx.bot, instant = true })
			end
			if inFight then
				local a = Fight.Save(ctx)
				if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) < range then return L.O(SHIELD, "target", "shield save", 0.88, { target = a.unit }) end
				-- the ally being hit now (or, for a weak Abaddon, the nearest)
				local best, bh
				for _, a in ipairs(L.Allies(ctx, range)) do
					local ok, ago = pcall(a.unit.TimeSinceDamagedByAnyHero, a.unit)
					if ok and type(ago) == "number" and ago < 1.0 and (bh == nil or (a.hpPct or 1) < bh) then best, bh = a, a.hpPct or 1 end
				end
				if best == nil and L.Sloppy(ctx, "shieldnear", 0.6, 6) then best = L.Allies(ctx, range)[1] end
				if best ~= nil then return L.O(SHIELD, "target", "shield focus", 0.75, { target = best.unit }) end
				if me.lastHitByHero < 1.0 then return L.O(SHIELD, "target", "shield self", 0.7, { target = ctx.bot }) end
			end
		end
		-- lane: himself when trading, or the carry he protects when it is being hit
		if sit == "lane" and me.lastHitByHero < 1.5 and me.manaPct > 0.4 and #foes > 0 then
			return L.O(SHIELD, "target", "shield lane", 0.55, { target = ctx.bot })
		end
	end

	-- 3. Mist Coil
	if Cast.Ready(ctx, COIL) then
		local heal = Cast.Val(ctx, COIL, "damage_heal")
		local range = Cast.Range(ctx, COIL) + 100
		local cost = coilCost(ctx)
		local canPay = me.hp - cost > me.maxHp * 0.3 or borrowedOn(ctx) or L.Sloppy(ctx, "coilpay", 0.7, 6)
		-- the kill on a hero
		for _, v in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(v) and L.Kills(ctx, "coil" .. v.pid, Cast.Resist(v, heal, "magical"), v, 0.4) and (canPay or me.hp > cost + 50) then
				return L.O(COIL, "target", "coil kill", 0.9, { target = v.unit })
			end
		end
		-- the heal on a hurt team-mate (most hp missing that the heal fills)
		if canPay then
			local best, bm
			for _, a in ipairs(L.Allies(ctx, range)) do
				local missing = (a.maxHp or 1000) * (1 - (a.hpPct or 1))
				if missing >= heal * 0.8 and (inFight or (a.hpPct or 1) < 0.5) and (bm == nil or missing > bm) then best, bm = a, missing end
			end
			if best ~= nil then return L.O(COIL, "target", "coil heal", 0.8, { target = best.unit }) end
			-- under Borrowed Time every coil heals him too: coil anything
			if borrowedOn(ctx) and #foes > 0 then
				local v = F.target
				if v ~= nil and v.unit ~= nil and L.Dist(ctx, v) < range then return L.O(COIL, "target", "coil borrowed", 0.7, { target = v.unit }) end
			end
			-- fight damage on the focus, lane harass with hp and mana to spare
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
				if sit == "fight" and F.shouldFight then return L.O(COIL, "target", "coil focus", 0.6, { target = v.unit }) end
				if sit == "lane" and me.hpPct > 0.6 and me.manaPct > L.Est(ctx, "coilmana", 0.55) then
					return L.O(COIL, "target", "coil harass", 0.45, { target = v.unit, walk = false })
				end
			end
		end
	end
	return nil
end
return H
