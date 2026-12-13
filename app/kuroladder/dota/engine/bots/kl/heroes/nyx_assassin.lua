-- Nyx Assassin (heroes_a). Positions: 4, 3.
--
-- Impale (point 750, a 140-wide line of spikes: stun 1.25-2 s and 100-280): the stun. Strong use: through two heroes,
--   on a held / channelling target, the opener right after the Vendetta hit; weak use: at a juking hero from the edge.
-- Mind Flare (unit 800; data name nyx_assassin_jolt: damage = 20-35% of the target's max mana, and a mana burn): the
--   nuke for intelligence heroes and big mana pools; on a strength carry with no mana it does almost nothing. Strong
--   use: the caster / the kill; weak use: on whoever is the fight target.
-- Spiked Carapace (no target, 2 s: reflects damage and stuns each hero that damages him, once): pressed as a disable or
--   a big nuke is about to land on him (the projectile is seen), or as a right-clicker starts hitting him. Weak use:
--   pressed at random, then the stun lands on him a second later.
-- Burrow (scepter): not cast.
-- Vendetta (ult, 45-55 s invisibility, +300-500 damage on the first hit, breaks passives): the walk to a pick and the
--   escape. Strong use: invisible on the way to an isolated hero, hit, Impale, Mind Flare; out of a lost fight.
-- Combos: Vendetta -> hit -> Impale -> Mind Flare.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_nyx_assassin"

local IMPALE, FLARE, CARA, BURROW, VENDETTA, UNBURROW = "nyx_assassin_impale", "nyx_assassin_jolt", "nyx_assassin_spiked_carapace",
	"nyx_assassin_burrow", "nyx_assassin_vendetta", "nyx_assassin_unburrow"
H.spells = { [IMPALE] = { manual = true }, [FLARE] = { manual = true }, [CARA] = { manual = true }, [BURROW] = { manual = true },
	[VENDETTA] = { manual = true }, [UNBURROW] = { manual = true } }
H.items = { blink = { mode = "init" } }

local function invisible(ctx) return ctx.me.invis or A.Modifier(ctx.bot, "modifier_nyx_assassin_vendetta") end
-- Mind Flare damage on v: a share of its max mana (as last seen)
function H.FlareDamage(ctx, v)
	local pct = Cast.Val(ctx, FLARE, "max_mana_as_damage_pct")
	if pct <= 0 then pct = 25 end
	local mm = v.maxMana or (v.unit and v.unit:GetMaxMana()) or 300
	return Cast.Resist(v, mm * pct / 100, "magical")
end
local function impaleLine(ctx, loc)
	local len = Cast.Val(ctx, IMPALE, "length")
	if len <= 0 then len = 750 end
	local endp = U.toward(ctx.me.loc, loc, len)
	local n = 0
	for _, f in ipairs(A.Hittable(ctx, len + 100)) do
		if L.SegDist(ctx.me.loc, endp, f.loc) <= 140 + 24 then n = n + 1 end
	end
	return n, len
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local inv = invisible(ctx)

	-- 1. Vendetta: out of a lost fight, or on the way in to a pick that is still out of reach
	if Cast.Ready(ctx, VENDETTA) and not inv then
		if sit == "retreat" and #L.Foes(ctx, 900) > 0 and me.hpPct < 0.6 then return L.O(VENDETTA, "self", "vendetta out", 0.9) end
		if go and v ~= nil and L.Dist(ctx, v) > 700 and L.Knows(ctx, "vendettawalk", 0.3) then
			return L.O(VENDETTA, "self", "vendetta in", 0.75)
		end
	end
	if #foes == 0 then return nil end
	-- invisible and not yet in reach: no spell breaks it (the hit opens)
	if inv and v ~= nil and L.Dist(ctx, v) > me.range + 100 then return nil end

	-- 2. Carapace: a right-clicker / melee on him in a fight, or in the retreat with a hero on him
	if Cast.Ready(ctx, CARA) and (sit == "fight" or sit == "retreat") and me.lastHitByHero < 0.6 then
		local near = #L.Foes(ctx, 600)
		if near >= 1 and L.Knows(ctx, "carahit", 0.25) then return L.O(CARA, "self", "carapace on hit", 0.88) end
	end
	if Cast.Ready(ctx, CARA) and go and L.Sloppy(ctx, "caraearly", 0.6, 5) then return L.O(CARA, "self", "carapace early", 0.6) end

	-- 3. Impale: channel, two in a line, held / steady / close target, the chaser
	if Cast.Ready(ctx, IMPALE) and (go or sit == "retreat" or sit == "lane") then
		for _, w in ipairs(L.Foes(ctx, 850)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(IMPALE, "point", "impale channel", 0.9, { loc = w.loc }) end
		end
		if go then
			for _, w in ipairs(A.Hittable(ctx, 850)) do
				if impaleLine(ctx, w.loc) >= 2 then return L.O(IMPALE, "point", "impale two", 0.85, { target = w, aim = "lead" }) end
			end
		end
		local w = v
		if sit == "retreat" then w = L.Foes(ctx, 650)[1] end
		if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < 800 then
			local ok = A.Held(w) or L.Steady(w) > 0.8 or L.Dist(ctx, w) < 450 or L.Sloppy(ctx, "impalejuke", 0.6, 5)
			if sit == "lane" then ok = ok and (F.killChance or 0) > 0.4 end
			if ok then return L.O(IMPALE, "point", "impale", 0.82, { target = w, aim = "lead" }) end
		end
	end

	-- 4. Mind Flare: the high-mana hero (the caster), the kill
	if Cast.Ready(ctx, FLARE) and (go or sit == "lane" or sit == "retreat") then
		local range = Cast.Range(ctx, FLARE) + 100
		local best, bd
		for _, w in ipairs(A.Hittable(ctx, range)) do
			local d = H.FlareDamage(ctx, w)
			if L.Kills(ctx, "flare" .. w.pid, d, w, 0.5) then return L.O(FLARE, "target", "mind flare kill", 0.86, { target = w.unit }) end
			if bd == nil or d > bd then best, bd = w, d end
		end
		if go and best ~= nil then
			-- a weak Nyx flares the fight target whatever its mana
			if L.Sloppy(ctx, "flarefocus", 0.6, 6) and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
				return L.O(FLARE, "target", "mind flare focus", 0.7, { target = v.unit })
			end
			if bd >= 120 or (best == v and L.HpPct(best) < 0.5) then return L.O(FLARE, "target", "mind flare", 0.7, { target = best.unit }) end
		end
		if sit == "lane" and best ~= nil and bd >= 150 and me.manaPct > L.Est(ctx, "flaremana", 0.6) and ctx.danger < 0.8 then
			return L.O(FLARE, "target", "mind flare poke", 0.5, { target = best.unit, walk = false })
		end
	end
	return nil
end

-- Spiked Carapace as a stun / big nuke flies at him (the stun goes back to the caster)
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.05 or not Cast.Ready(ctx, CARA) then return nil end
	if not L.ThreatBad(th, 250) then return nil end
	if not L.Knows(ctx, "caradodge", 0.35) then return nil end
	return L.O(CARA, "self", "carapace dodge", 0.95)
end
return H
