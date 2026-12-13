-- Lycan (heroes_c). Position: 1 (also 3, 2).
--
-- Summon Wolves (no target, 30 s cd): two wolves for 50 s (bash, scaling with the level). Strong use: kept up while
--   farming and pushing (the wolves take camps and towers with him), resummoned just before a fight or a gank, never
--   wasted walking across the map with nothing to hit. Weak use: summoned in the fountain or on the way, so they run
--   out before the fight; or forgotten.
-- Howl (no target, 2000 around, 16-22 s cd): enemy heroes deal 25-40% less attack damage and lose 4-7 armour for 8 s.
--   Strong use: as the fight or the gank starts (on the tower dive too, where it also cuts the right-clicks on him);
--   weak use: on a single creep wave, or after the fight is already decided.
-- Feral Impulse (passive): damage and regen for him and his units.
-- Shapeshift (ultimate, 85-105 s cd): 25 s of wolf form, crits, 550 move speed for him and his units (1.1 s change).
--   Strong use: to gank from far (the speed closes the map), the fight commit, the escape when nothing can lock him
--   during the change. Weak use: to farm a camp, or as the escape while a stun is in reach (it is cast into the stun).
-- Wolf Bite (scepter, ally unit 300): the ally gets the wolf form for the duration. Used on the hardest-hitting ally
--   next to him in a fight.
-- Pack Hunter (innate passive).
-- Combos: wolves -> Shapeshift -> Howl as the gank lands. The wolves are summoned units: the engine casts the spell;
--   they follow whatever unit control the game gives them (not this module).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_lycan"

local WOLVES, HOWL, FERAL, SHIFT, BITE = "lycan_summon_wolves", "lycan_howl", "lycan_feral_impulse", "lycan_shapeshift", "lycan_wolf_bite"
H.spells = { [WOLVES] = { manual = true }, [HOWL] = { manual = true }, [SHIFT] = { manual = true }, [BITE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- are the wolves (as far as the bot remembers) still up?
local function wolvesUp(ctx)
	local m = L.Mem(ctx)
	local dur = Cast.Val(ctx, WOLVES, "wolf_duration")
	if dur <= 0 then dur = 50 end
	return m.wolvesAt ~= nil and GameTime() - m.wolvesAt < dur - 4
end
local function shifted(ctx)
	local ok, v = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_lycan_shapeshift")
	if ok and v then return true end
	local m = L.Mem(ctx)
	return m.shiftAt ~= nil and GameTime() - m.shiftAt < 24
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Shapeshift: out of trouble (nothing that can lock him in the change), the gank from far, the fight commit
	if Cast.Ready(ctx, SHIFT) and not shifted(ctx) then
		if sit == "retreat" and #foes > 0 and me.hpPct < 0.6 then
			local near = foes[1]
			local lockNear = L.Dist(ctx, near) < 700 and L.DisableUp(near)
			if not lockNear or not L.Knows(ctx, "shiftlock", 0.45) then
				hm.shiftAt = t
				return L.O(SHIFT, "self", "shift out", 0.88)
			end
		end
		if go and #foes > 0 then
			local v = F.target
			local d = v ~= nil and L.Dist(ctx, v) or 0
			if d > 400 or #foes >= 2 or (v ~= nil and L.Hp(v) > me.dmg * 6) then
				hm.shiftAt = t
				return L.O(SHIFT, "self", "shift fight", 0.82)
			end
		end
		if sit == "gank" and #foes == 0 then
			local loc = L.Goal(ctx)
			if loc ~= nil and L.Dist(ctx, loc) > 2500 and L.Knows(ctx, "shiftgank", 0.5) then
				hm.shiftAt = t
				return L.O(SHIFT, "self", "shift gank", 0.7)
			end
		end
		if sit == "farm" and #foes == 0 and L.Sloppy(ctx, "shiftfarm", 0.4, 15) then
			hm.shiftAt = t
			return L.O(SHIFT, "self", "shift farm", 0.3)
		end
	end

	-- 2. wolves: before the fight, while farming / pushing; never fresh ones on the walk across the map
	if Cast.Ready(ctx, WOLVES) and not wolvesUp(ctx) then
		local fightNear = (go or sit == "defend") and #foes > 0
		local work = (sit == "farm" or sit == "push") and (#ctx.creeps.neutral + #ctx.creeps.enemy) >= 2
		local laneTrade = sit == "lane" and me.level >= 4 and #ctx.creeps.enemy >= 2
		if fightNear or work or laneTrade then
			hm.wolvesAt = t
			return L.O(WOLVES, "self", "wolves " .. sit, fightNear and 0.75 or 0.4)
		end
		if sit == "travel" and L.Sloppy(ctx, "wolveswalk", 0.5, 12) then
			hm.wolvesAt = t
			return L.O(WOLVES, "self", "wolves walk", 0.3)
		end
	end

	-- 3. Howl: as the fight starts, on a dive
	if Cast.Ready(ctx, HOWL) and #foes > 0 then
		local inR = L.Foes(ctx, 900)
		if (go or sit == "defend") and #inR >= 1 then return L.O(HOWL, "self", "howl " .. #inR, 0.7) end
		if sit == "retreat" and #inR >= 1 and me.lastHitByHero < 1.5 then return L.O(HOWL, "self", "howl out", 0.6) end
	end
	if Cast.Ready(ctx, HOWL) and sit == "push" and #foes == 0 and L.Sloppy(ctx, "howlwave", 0.5, 10) then
		return L.O(HOWL, "self", "howl wave", 0.3)
	end

	-- 4. Wolf Bite (scepter): the hardest-hitting ally next to him
	if Cast.Ready(ctx, BITE) and go then
		local best, bd
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, BITE) + 150)) do
			local ok, dmg = pcall(a.unit.GetAttackDamage, a.unit)
			if not ok or type(dmg) ~= "number" then dmg = 0 end
			if bd == nil or dmg > bd then best, bd = a, dmg end
		end
		if best ~= nil then return L.O(BITE, "target", "wolf bite", 0.6, { target = best.unit }) end
	end
	return nil
end

-- Lane: a strong melee laner; the regen from Feral Impulse lets him trade.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
