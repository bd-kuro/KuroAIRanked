-- Drow Ranger (heroes2). Position: 1.
--
-- Frost Arrows (attack modifier, autocast in the game; the API casts each one): +damage and a 15-45% slow for 1.5 s.
--   Strong use: on every hero hit (lane trades, kiting, fights; the slow is how she kites melee heroes), not on creeps
--   (mana); weak bots forget it and let melee heroes walk onto her.
-- Gust (point 900, a 250-wide wave 900 long): silence 3-6 s and a knockback away from her (more the closer they are).
--   Strong use: a melee hero on her (pushed off, Marksmanship back on), a caster about to cast, a channel, the chasers;
--   weak use: thrown at a far hero who was no danger.
-- Multishot (point, channel up to ~1.75 s, 3 waves of 4 arrows in a 50 degree cone, 80-140% of her attack each):
--   Strong use: on heroes in front of her out of melee reach (the fight's burst), on waves and camps to farm; weak use:
--   channelled with a melee hero on her (it is cancelled by a stun anyway), into empty ground.
-- Glacier (shard, no target): a hill under her for attack range. Marksmanship (ultimate, passive: off while an enemy
--   hero is within 300). Precision / Trueshot (innate passive aura).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_drow_ranger"

local FROST, GUST, MULTI, GLACIER = "drow_ranger_frost_arrows", "drow_ranger_wave_of_silence", "drow_ranger_multishot", "drow_ranger_glacier"
H.spells = { [FROST] = { manual = true }, [GUST] = { manual = true }, [MULTI] = { manual = true }, [GLACIER] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_hurricane_pike = { mode = "escape" }, item_manta = { mode = "dodge" } }

local function multiReach(ctx)
	-- GUESS: arrows reach about her attack range plus a margin (arrow_range_base 475 x multiplier in the files)
	return math.max(Cast.Val(ctx, MULTI, "arrow_range_base"), ctx.me.range + 150)
end

-- the Gust's line from her toward a spot: how many enemy heroes it catches
local function gustCatches(ctx, toward)
	local len = Cast.Val(ctx, GUST, "wave_length")
	if len <= 0 then len = 900 end
	local w = Cast.Val(ctx, GUST, "wave_width")
	if w <= 0 then w = 250 end
	local endp = U.toward(ctx.me.loc, toward, len)
	local n = 0
	for _, v in ipairs(L.Foes(ctx, len + 50)) do
		local d = L.SegDist(ctx.me.loc, endp, v.loc)
		if d <= w / 2 + 24 then n = n + 1 end
	end
	return n
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Gust: a channel, a melee hero on her, the chasers
	if Cast.Ready(ctx, GUST) and #foes > 0 then
		local range = Cast.Range(ctx, GUST)
		for _, w in ipairs(L.Foes(ctx, range)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(GUST, "point", "gust channel", 0.9, { loc = w.loc, walk = false }) end
		end
		local close = L.Foes(ctx, 350)
		if #close > 0 and not L.Immune(close[1]) and (sit == "fight" or sit == "retreat" or sit == "lane") and L.Knows(ctx, "gustpeel", 0.25) then
			return L.O(GUST, "point", "gust peel", 0.88, { loc = close[1].loc, walk = false })
		end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range and (gustCatches(ctx, v.loc) >= 2 or (v.maxMana or 0) > 900) then
			return L.O(GUST, "point", "gust " .. gustCatches(ctx, v.loc), 0.7, { loc = v.loc })
		end
		if go and v ~= nil and L.Sloppy(ctx, "gustfar", 0.5, 6) and L.Dist(ctx, v) < range then
			return L.O(GUST, "point", "gust far", 0.6, { loc = v.loc })
		end
	end

	-- 2. Glacier (shard) when the fight is on and nobody is on her
	if Cast.Ready(ctx, GLACIER) and go and #L.Foes(ctx, 400) == 0 and v ~= nil and L.Dist(ctx, v) < me.range + 300 then
		return L.O(GLACIER, "self", "glacier", 0.55)
	end

	-- 3. Multishot: heroes in front out of melee reach; never with a melee hero on her (strong); farm
	if Cast.Ready(ctx, MULTI) then
		local onMe = #L.Foes(ctx, 300) > 0
		if go and v ~= nil and L.Dist(ctx, v) <= multiReach(ctx) and (not onMe or L.Sloppy(ctx, "multimelee", 0.7, 6)) then
			return L.O(MULTI, "point", "multishot", 0.72, { loc = v.loc })
		end
		if (sit == "farm" or sit == "push") and #foes == 0 and me.manaPct > 0.45 then
			local o = H.Farm(ctx, { units = (#(ctx.creeps.neutral or {}) > 0) and ctx.creeps.neutral or ctx.creeps.enemy })
			if o ~= nil then return o end
		end
	end

	-- 4. Frost Arrows on the hero she hits
	if Cast.Ready(ctx, FROST) and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= me.range + me.hull + 40 then
		local lane = sit == "lane" and me.manaPct > 0.25 and ctx.danger < 0.85
		if (go or lane or sit == "retreat") and not L.Sloppy(ctx, "frostforget", 0.6, 6) then
			return L.O(FROST, "target", "frost arrow", 0.55, { target = v.unit, attack = true, walk = false })
		end
	end
	return nil
end

-- a wave / camp: Multishot into the middle when three or more are in reach
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, MULTI) or ctx.me.manaPct < 0.45 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = group and group.units or {}
	local reach = multiReach(ctx)
	local loc, n = Cast.BestAoE(ctx, units, 250, reach - 100)
	if loc ~= nil and n >= 3 and L.Knows(ctx, "multifarm", 0.3) then return L.O(MULTI, "point", "multishot farm " .. n, 0.35, { loc = loc, walk = false }) end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
