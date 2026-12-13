-- Skywrath Mage (heroes2). Position: 4 / 5 (and 2).
--
-- Arcane Bolt (unit 875, 2-5 s cd, slow projectile 500/s): 60-150 + 1.5 x intelligence magic damage. Strong use:
--   spammed on heroes in fights and lane trades (cheap, short cooldown), the finish on a low hero; weak use: thrown
--   at a hero who walks out of vision before it lands, or left unused.
-- Concussive Shot (no target, 1600): hits the NEAREST visible enemy hero, 120-300 damage and a 40% slow in 250 for
--   4 s. Strong use: only when the nearest hero is the one he wants (the fight target, a runner), the slow before the
--   Flare; weak use: cast with a different hero closest (the slow lands on the wrong one).
-- Ancient Seal (unit 700-850): silence 3-6 s and -16..-28% magic resistance. Strong use: first, on the target the burst
--   goes on (amplifies every spell after it) or on their key caster; weak use: after the burst.
-- Mystic Flare (point 1200, 170 radius, 2 s): 800-1450 damage split between the heroes inside. Strong use: on one hero
--   who cannot leave it (stunned, rooted, slowed by Concussive Shot), after Seal; weak use: on a hero walking freely
--   (most of it misses) or on two heroes (split).
-- Shield of the Scion (innate passive).
-- Combo: Seal -> Concussive Shot -> Arcane Bolt -> Mystic Flare on the held / slowed target.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_skywrath_mage"

local BOLT, SHOT, SEAL, FLARE = "skywrath_mage_arcane_bolt", "skywrath_mage_concussive_shot", "skywrath_mage_ancient_seal", "skywrath_mage_mystic_flare"
H.spells = { [BOLT] = { manual = true }, [SHOT] = { manual = true }, [SEAL] = { manual = true }, [FLARE] = { manual = true } }
H.items = { item_rod_of_atos = { mode = "before_flare" }, item_force_staff = { mode = "save" } }

local function int(ctx)
	local ok, v = pcall(ctx.bot.GetAttributeValue, ctx.bot, ATTRIBUTE_INTELLECT or 2)
	return (ok and type(v) == "number") and v or 20
end
function H.BoltDmg(ctx, v)
	local raw = Cast.Val(ctx, BOLT, "bolt_damage") + Cast.Val(ctx, BOLT, "int_multiplier") * int(ctx)
	return Cast.Resist(v, raw, "magical")
end
local function modOn(u, name)
	if u == nil or not U.seen(u) then return false end
	local ok, v = pcall(u.HasModifier, u, name)
	return ok and v == true
end
local function slowed(v) return modOn(v.unit, "modifier_skywrath_mage_concussive_shot_slow") or modOn(v.unit, "modifier_rod_of_atos_debuff") end
local function sealed(v) return modOn(v.unit, "modifier_skywrath_mage_ancient_seal") end

-- share of the Flare's 2 s the hero stays inside: held all of it, slowed most, walking freely little
local function stays(ctx, v)
	if L.Disabled(v) or L.Rooted(v) or L.Channeling(v) then return 1.0 end
	if slowed(v) then return 0.75 end
	local moved = U.dist(Cast.Lead(ctx, v, 0, 1.0) or v.loc, v.loc)
	if moved < 60 then return 0.7 end
	return 0.3
end
H.FlareStays = stays

-- the hero a Concussive Shot hits now: the nearest seen enemy hero within its launch radius
local function shotVictim(ctx)
	local list = L.Foes(ctx, 1600)
	return list[1]
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Seal first on the target (or, for a strong bot, a channel / the caster near a team-mate)
	if Cast.Ready(ctx, SEAL) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, SEAL) + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(SEAL, "target", "seal channel", 0.9, { target = w.unit }) end
		end
		if go and v ~= nil and not L.Immune(v) and not sealed(v) and L.Dist(ctx, v) < Cast.Range(ctx, SEAL) + 250 then
			return L.O(SEAL, "target", "seal", 0.82, { target = v.unit })
		end
	end

	-- 2. Concussive Shot: only when the nearest hero is the one he wants (a weak Skywrath fires anyway)
	if Cast.Ready(ctx, SHOT) then
		local hit = shotVictim(ctx)
		if hit ~= nil and not L.Immune(hit) then
			local want = (v ~= nil and hit.pid == v.pid) or L.Sloppy(ctx, "shotwrong", 0.6, 6)
			if sit == "retreat" and L.Dist(ctx, hit) < 900 then return L.O(SHOT, "self", "shot chaser", 0.8) end
			if go and want then return L.O(SHOT, "self", "concussive", 0.78) end
			if sit == "lane" and want and me.manaPct > L.Est(ctx, "shotmana", 0.6) and v ~= nil then return L.O(SHOT, "self", "shot harass", 0.5) end
		end
	end

	-- 3. Mystic Flare: a lone hero who stays in it and dies to what lands (after the Seal for a strong bot)
	if Cast.Ready(ctx, FLARE) and (go or sit == "lane") and v ~= nil and not L.Immune(v) then
		local r = Cast.Radius(ctx, FLARE)
		if r <= 0 then r = 170 end
		local at = Cast.Lead(ctx, v, 0, Cast.CastPoint(ctx, FLARE) + 0.3) or v.loc
		local inside = math.max(1, L.CountAt(L.Foes(ctx, 1600), at, r + 60))
		local frac = stays(ctx, v)
		if L.Sloppy(ctx, "flarefree", 0.7, 8) then frac = 1.0 end      -- a weak Skywrath thinks the walker stays
		local dmg = Cast.Resist(v, Cast.Val(ctx, FLARE, "damage"), "magical") * frac / inside
		local sealFirst = Cast.Ready(ctx, SEAL) and not sealed(v) and L.Knows(ctx, "sealfirst", 0.3)
		if not sealFirst and L.Dist(ctx, at) < Cast.Range(ctx, FLARE) + 150 and L.Kills(ctx, "flare" .. v.pid, dmg + H.BoltDmg(ctx, v) * 0.5, v, 2.0) then
			return L.O(FLARE, "point", "mystic flare", 0.85, { loc = at })
		end
	end

	-- 4. Arcane Bolt: the finish, fight spam, lane harass
	if Cast.Ready(ctx, BOLT) then
		local range = Cast.Range(ctx, BOLT)
		for _, w in ipairs(L.Foes(ctx, range + 50)) do
			if not L.Immune(w) and L.Kills(ctx, "bolt" .. w.pid, H.BoltDmg(ctx, w), w, L.Dist(ctx, w) / 500) then
				return L.O(BOLT, "target", "bolt kill", 0.85, { target = w.unit, walk = false })
			end
		end
		if v ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= range + 100 then
			if go then return L.O(BOLT, "target", "bolt", 0.65, { target = v.unit }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "boltmana", 0.35) and ctx.danger < 0.85 then
				return L.O(BOLT, "target", "bolt harass", 0.5, { target = v.unit, walk = false })
			end
		end
		if sit == "retreat" and foes[1] ~= nil and L.Dist(ctx, foes[1]) < range then
			return L.O(BOLT, "target", "bolt chaser", 0.6, { target = foes[1].unit, walk = false })
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
