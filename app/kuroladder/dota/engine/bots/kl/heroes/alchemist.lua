-- Alchemist (heroes_c). Position: 1 (also 2, 3).
--
-- Acid Spray (point 900, 350-500 radius, 21 s cd): 15 s of physical damage per second and 3-6 armour off. Strong use:
--   on the camps he farms (two at once after a stack), on the fight clump, under the tower he hits; weak use: on one
--   small camp creep.
-- Unstable Concoction (no target, 17 s cd): starts a 5 s brew; Throw (hero 775, 900/s) stuns 0.25 s up to 1.75-3.25 s
--   and deals up to 150-360 by how long it brewed; at 5.5 s it blows up on Alchemist himself. Strong use: start the
--   brew walking in (or in the fog), throw at about 4.5 s for the full stun; weak use: thrown at once (a 0.3 s stun),
--   or held too long and stunning himself.
-- Corrosive Weaponry (passive): slow and damage stacks on hits.
-- Berserk Potion (shard, ally 800): heal, speed and attack speed on a team-mate. The save of a low team-mate.
-- Chemical Rage (ultimate, 60 s cd, 30 s): faster attacks (BAT 1.0-1.2), big regen, move speed. Strong use: the
--   fight commit, the escape when low (the regen), the big farm round at the end of his items; weak use: on the
--   first camp at level 6 so it is down for the fight.
-- Goblin's Greed (innate passive).
-- Combos: brew -> walk in -> (4.5 s) throw -> Acid Spray on the stunned target -> Rage.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_alchemist"

local ACID, BREW, CORR, POTION, RAGE, THROW = "alchemist_acid_spray", "alchemist_unstable_concoction", "alchemist_corrosive_weaponry",
	"alchemist_berserk_potion", "alchemist_chemical_rage", "alchemist_unstable_concoction_throw"
H.spells = { [ACID] = { manual = true }, [BREW] = { manual = true }, [POTION] = { manual = true }, [RAGE] = { manual = true },
	[THROW] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function brewTime(ctx)
	local b = Cast.Val(ctx, THROW, "brew_time")
	return b > 0 and b or 5
end
local function raging(ctx)
	local ok, v = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_alchemist_chemical_rage")
	return ok and v == true
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- the brew started (the core records the cast)
	local cast, at = L.CastSince(ctx, BREW, (hm.brewAt or -1) + 0.5)
	if cast then hm.brewAt = at end
	local brewing = hm.brewAt ~= nil and t - hm.brewAt < brewTime(ctx) + 0.6

	-- 1. Throw: at about 4.5 s on the target; before it blows up on him in any case
	if brewing and Cast.Ready(ctx, THROW) then
		local held = t - hm.brewAt
		local want = L.Est(ctx, "brewheld", 4.4)
		if L.Sloppy(ctx, "brewearly", 0.6, 6) then want = 0.6 end
		local range = Cast.Range(ctx, THROW)
		local tgt = (v ~= nil and L.Dist(ctx, v) <= range + 30) and v or L.Foes(ctx, range + 30)[1]
		local last = held >= brewTime(ctx) - 0.25 - ctx.P.react * 0.5
		if tgt ~= nil and not L.Immune(tgt) and (held >= want or last) then
			hm.brewAt = nil
			return L.O(THROW, "target", string.format("throw %.1f", held), 0.95, { target = tgt.unit, instant = true })
		end
		if last and tgt == nil then
			-- nobody to throw at: strong ones walk to the nearest hero in sight, the brew is lost otherwise
			local near = L.Foes(ctx, range + 400)[1]
			if near ~= nil then return L.O(THROW, "target", "throw walk", 0.95, { target = near.unit, instant = true }) end
		end
	end

	-- 2. start the brew walking in
	if Cast.Ready(ctx, BREW) and not brewing and (go or (sit == "lane" and F.targetWhy == "kill")) and v ~= nil then
		local d = L.Dist(ctx, v)
		local range = Cast.Range(ctx, THROW)
		-- it must be thrown inside 5 s: the target has to be reachable by then
		if d < range + (me.ms or 300) * 3 then return L.O(BREW, "self", "brew", 0.8) end
	end

	-- 3. Berserk Potion (shard): the team-mate about to die
	if Cast.Ready(ctx, POTION) and (sit == "fight" or sit == "retreat" or sit == "defend") then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) <= Cast.Range(ctx, POTION) + 100 then
			return L.O(POTION, "target", "potion save", 0.85, { target = a.unit })
		end
	end

	-- 4. Chemical Rage: commit, escape at low hp, the late farm round
	if Cast.Ready(ctx, RAGE) and not raging(ctx) then
		if go and #foes > 0 and v ~= nil and L.Dist(ctx, v) < 900 then return L.O(RAGE, "self", "rage fight", 0.85) end
		if sit == "retreat" and #foes > 0 and me.hpPct < 0.45 then return L.O(RAGE, "self", "rage out", 0.88) end
		if sit == "farm" and #foes == 0 and #ctx.creeps.neutral >= 3 then
			if (me.level >= 16 and L.Knows(ctx, "ragefarm", 0.4)) or (me.level < 12 and L.Sloppy(ctx, "ragefarmearly", 0.6, 20)) then
				return L.O(RAGE, "self", "rage farm", 0.35)
			end
		end
	end

	-- 5. Acid Spray: the fight clump / target, camps, the tower
	if Cast.Ready(ctx, ACID) then
		local range = Cast.Range(ctx, ACID)
		local r = Cast.Radius(ctx, ACID)
		if r <= 0 then r = 400 end
		if go and #foes > 0 then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r - 60, range)
			if loc ~= nil and n >= 1 then return L.O(ACID, "point", "acid " .. n, 0.65, { loc = loc }) end
		end
		if (sit == "farm" or sit == "push") and #foes == 0 and me.manaPct > 0.3 then
			local cr = L.CreepsAt(ctx, me.loc, range)
			local loc, n = Cast.BestAoE(ctx, cr, r - 50, range)
			local need = 3
			if L.Sloppy(ctx, "acidone", 0.5, 10) then need = 1 end
			if loc ~= nil and n >= need then return L.O(ACID, "point", "acid farm " .. n, 0.4, { loc = loc }) end
		end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, ACID) or ctx.me.manaPct < 0.3 or #group.units < 3 then return nil end
	local loc, n = Cast.BestAoE(ctx, group.units, math.max(200, Cast.Radius(ctx, ACID) - 50), Cast.Range(ctx, ACID))
	if loc == nil or n < 3 then return nil end
	return L.O(ACID, "point", "acid farm " .. n, 0.4, { loc = loc })
end
return H
