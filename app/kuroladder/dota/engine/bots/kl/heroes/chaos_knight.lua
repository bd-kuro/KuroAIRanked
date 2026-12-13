-- Chaos Knight (heroes_c). Position: 1 (and 3).
--
-- Chaos Bolt (unit 600, tracking 900/s, 10-13 s cd): a random 1.25-3.25 s stun and 90-410 damage (the longer the
--   stun the less the damage). Strong use: the lock after the Rift (he is already on the target), a channel
--   interrupt, the stop on a runner, a kill when even the low roll kills. Weak use: thrown for harass in lane so it is
--   down when the gank comes, or at the hero the team cannot follow up on.
-- Reality Rift (unit 600-750, 6-15 s cd): pulls the target and CK (and his illusions near him) to a point between
--   them, 4-7 armour off for 6 s. Strong use: the gap-close on the fight target, then the Bolt; on a runner who is
--   out of melee range; never pulled into their team. Weak use: rifts onto the hero standing in the middle of four,
--   or onto the tank while the carry is free.
-- Chaos Strike (passive): crits and lifesteal on hits.
-- Phantasm (ultimate, no target, 75-85 s cd): three illusions for 30 s; a 0.5 s invulnerable cast (it dodges a
--   projectile already flying). Strong use: as the fight starts (illusions take the Rift with him), on a disjoint
--   when a big tracking spell is on the way. Weak use: to farm a camp, or after the fight is lost.
-- Armageddon (innate, point, 30 s cd, 7.42): CK and his illusions charge in formation toward a point, hitting what
--   they run through. GUESS from the files' values (no tooltip read): used here as the charge onto the fight target
--   from mid range.
-- Combos: Phantasm -> Rift (illusions come along) -> Bolt -> hits; Rift -> Bolt on a lone target.
-- Items: armlet in fights (held by the fight logic below), blink -> Bolt, BKB on two.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_chaos_knight"

local BOLT, RIFT, STRIKE, PHANT, ARMA = "chaos_knight_chaos_bolt", "chaos_knight_reality_rift", "chaos_knight_chaos_strike",
	"chaos_knight_phantasm", "chaos_knight_armageddon"
H.spells = { [BOLT] = { manual = true }, [RIFT] = { manual = true }, [PHANT] = { manual = true }, [ARMA] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function boltMin(ctx, v)
	local d = Cast.Val(ctx, BOLT, "damage_min")
	return Cast.Resist(v, d > 0 and d or 90, "magical")
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- armlet: on for a fight, off when nothing is near
	local arm = Cast.Handle(ctx, "item_armlet")
	if arm ~= nil and not me.stunned then
		local on = L.ToggleOn(ctx, "item_armlet")
		if not on and go and #foes > 0 and Cast.Ready(ctx, "item_armlet") and not L.Sloppy(ctx, "armlet", 0.6, 20) then
			hm.armAt = t
			return L.O("item_armlet", "toggle", "armlet on", 0.7, { instant = true })
		end
		if on and #L.Foes(ctx, 1600) == 0 and t - (hm.armAt or -99) > 4 and L.Knows(ctx, "armletoff", 0.35) then
			return L.O("item_armlet", "toggle", "armlet off", 0.4, { instant = true })
		end
	end

	-- 1. Bolt: channels in reach, the follow-up after a Rift, a kill on the low roll
	if Cast.Ready(ctx, BOLT) then
		local range = Cast.Range(ctx, BOLT)
		for _, w in ipairs(L.Foes(ctx, range + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(BOLT, "target", "bolt channel", 0.92, { target = w.unit }) end
		end
		if hm.boltAfter ~= nil and t < hm.boltAfter and v ~= nil and not L.Immune(v) then
			hm.boltAfter = nil
			return L.O(BOLT, "target", "bolt after rift", 0.9, { target = v.unit, instant = true })
		end
		for _, w in ipairs(L.Foes(ctx, range + 50)) do
			if not L.Immune(w) and L.Kills(ctx, "boltkill" .. w.pid, boltMin(ctx, w), w, 0.6) then
				return L.O(BOLT, "target", "bolt kill", 0.9, { target = w.unit })
			end
		end
		if go and v ~= nil and not L.Immune(v) and not L.Disabled(v) and L.Dist(ctx, v) < range + 50 then
			-- a strong CK rifts first (bolt after); a weak one throws the bolt from range and rifts after
			if not Cast.Ready(ctx, RIFT) or L.Dist(ctx, v) <= me.range + 150 or not L.Knows(ctx, "riftfirst", 0.35) then
				return L.O(BOLT, "target", "bolt", 0.8, { target = v.unit })
			end
		end
		if sit == "lane" and v ~= nil and L.Sloppy(ctx, "boltharass", 0.5, 10) and L.Dist(ctx, v) < range then
			return L.O(BOLT, "target", "bolt harass", 0.45, { target = v.unit, walk = false })
		end
	end

	-- 2. Phantasm as the fight starts (before the Rift), and as a disjoint on a big spell in flight
	if Cast.Ready(ctx, PHANT) and go and v ~= nil and #foes >= 1 and L.Dist(ctx, v) < 900 then
		local worth = #foes >= 2 or L.Hp(v) > 900 or not L.Knows(ctx, "phant1", 0.6)
		if worth then return L.O(PHANT, "self", "phantasm", 0.84) end
	end
	if Cast.Ready(ctx, PHANT) and sit == "farm" and L.Sloppy(ctx, "phantfarm", 0.4, 15) and #ctx.creeps.neutral >= 3 then
		return L.O(PHANT, "self", "phantasm farm", 0.3)
	end

	-- 3. Rift: onto the fight target out of melee reach, never into their team
	if Cast.Ready(ctx, RIFT) and (go or sit == "lane" and F.targetWhy == "kill") and v ~= nil and not L.Immune(v) then
		local d = L.Dist(ctx, v)
		if d > me.range + 120 and d <= Cast.Range(ctx, RIFT) + 40 then
			local around = #L.Foes(ctx, 650, v.loc)
			if around <= 2 or #L.Allies(ctx, 1200) >= around - 1 or L.Sloppy(ctx, "riftinto", 0.6, 6) then
				if Cast.Ready(ctx, BOLT) then hm.boltAfter = t + 1.2 end
				return L.O(RIFT, "target", "rift", 0.86, { target = v.unit })
			end
		end
	end

	-- 4. Armageddon: the charge onto the target from mid range (GUESS: see the header)
	if Cast.Ready(ctx, ARMA) and go and v ~= nil and L.Dist(ctx, v) > 400 and L.Dist(ctx, v) < 1100 and not Cast.Ready(ctx, RIFT) then
		return L.O(ARMA, "point", "armageddon", 0.6, { loc = v.loc })
	end
	return nil
end

-- A big tracking spell on its way: Phantasm's invulnerable cast dodges it (strong CKs only).
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or not Cast.Ready(ctx, PHANT) then return nil end
	if th.eta > 0.45 or th.eta < 0.05 or not L.ThreatBad(th, 300) then return nil end
	if not L.Knows(ctx, "phantdodge", 0.6) then return nil end
	return L.O(PHANT, "self", "phantasm dodge", 0.95)
end

-- Lane: a strong melee laner with crits and lifesteal: trades when the read allows.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
