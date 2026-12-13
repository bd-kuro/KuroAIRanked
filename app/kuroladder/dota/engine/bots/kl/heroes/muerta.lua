-- Muerta (heroes_d). Positions: 1, 2 (sometimes 4 early).
--
-- Dead Shot (vector, unit or tree, 1000, 16-10 s): 100-325 magic and a full 1 s slow on what it hits, then a
--   ricochet 1.5x the shot's distance further along the aimed direction; every enemy the ricochet touches is FEARED
--   (0.8-1.25 s) away from Muerta. Strong use: shoot the creep / tree / hero in front so the ricochet runs through
--   the enemy behind it (the fear is the disable), lane harass and last hits on a ranged creep, the finish on a
--   runner. Weak use: straight into the hero for the damage only, or into nothing.
--   GUESS: the bot API has no vector order; a unit-targeted cast is assumed to aim the ricochet straight on from
--   Muerta through the target (the default direction), so the module looks for an enemy BEHIND the target.
-- The Calling (point 600, 30-24 s): revenants circle for 5-8 s; touching one silences 1.5-3 s and the area slows 20%.
--   Strong use: on blinkers / casters as a fight starts, on a channel, on top of herself when divers jump her.
--   Weak use: cast where nobody walks, or late after the enemy has already cast.
-- Gunslinger (toggle in the data; 20-50% chance of a second shot at another unit near). Kept on.
-- Spectral Slug (unit 575): magic damage, 30% slow and a short knockback; a peel and a harass.
-- Pierce the Veil (ult, 8 s): her attacks deal magic damage, she is ethereal (no physical damage to her).
--   Strong use: the fight is on and physical heroes are on her or she can hit a low-magic-resist target; the kill
--   on a hero under 40% when she can stay in range. Weak use: into a magic-burst lineup, or with nobody in range.
-- Combos: Calling on the clump -> Dead Shot ricochet into the silenced heroes -> Pierce the Veil and attack.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_muerta"

local SHOT, CALL, GUN, SLUG, VEIL = "muerta_dead_shot", "muerta_the_calling", "muerta_gunslinger", "muerta_spectral_slug", "muerta_pierce_the_veil"
H.spells = { [SHOT] = { manual = true }, [CALL] = { manual = true }, [GUN] = { manual = true }, [SLUG] = { manual = true },
	[VEIL] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- enemy heroes the ricochet would fear if the shot hits `target` (a unit or a tree place)
local function ricochetFear(ctx, tloc, skip)
	local d = U.dist(ctx.me.loc, tloc)
	local mult = Cast.Val(ctx, SHOT, "ricochet_distance_multiplier")
	local len = d * (mult > 0 and mult or 1.5)
	local w = Cast.Val(ctx, SHOT, "ricochet_radius_start")
	return D.Behind(ctx.me.loc, tloc, len, (w > 0 and w or 115) + 24, L.Foes(ctx, 2500), skip)
end

-- the best Dead Shot: a creep, tree or hero in range whose ricochet fears the most heroes behind it
local function bestShot(ctx)
	local range = Cast.Range(ctx, SHOT)
	local best, bn = nil, 0
	local function try(kind, x, loc)
		if loc == nil or U.dist(ctx.me.loc, loc) > range then return end
		local hit = ricochetFear(ctx, loc, x)
		local n = #hit
		if kind == "hero" then n = n + 0.5 end                  -- the first hero takes the damage too
		if n > bn then best, bn = { kind = kind, x = x, loc = loc, n = #hit }, n end
	end
	for _, c in ipairs(L.LineUnits(ctx)) do try("creep", c, c:GetLocation()) end
	for _, v in ipairs(L.Foes(ctx, range)) do if not L.Immune(v) then try("hero", v, v.loc) end end
	if L.Knows(ctx, "shottree", 0.55) then
		for _, tr in ipairs(D.Trees(ctx, ctx.me.loc, range)) do try("tree", tr.id, tr.loc) end
	end
	return best
end

local function shotOrder(ctx, s, why, prio)
	if s.kind == "tree" then return L.O(SHOT, "tree", why, prio, { tree = s.x }) end
	local unit = U.isRec(s.x) and s.x.unit or s.x
	return L.O(SHOT, "target", why, prio, { target = unit })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)

	-- Gunslinger stays on (a weak Muerta forgets it after a respawn)
	local hm = L.Mem(ctx)
	if sit ~= "fight" and sit ~= "retreat" and Cast.Ready(ctx, GUN) and not L.ToggleOn(ctx, GUN) and GameTime() - (hm.gunAt or -99) > 10
		and not L.Sloppy(ctx, "gunoff", 0.4, 30) then
		hm.gunAt = GameTime()
		return L.O(GUN, "toggle", "gunslinger on", 0.3, { instant = true })
	end
	if #foes == 0 then
		if (sit == "farm" or sit == "push") then return H.Farm(ctx, nil) end
		return nil
	end

	-- 1. a channel or a blink-in caster: The Calling on him (silence), else a fear shot
	for _, v in ipairs(foes) do
		if L.Channeling(v) and not L.Immune(v) then
			if Cast.Ready(ctx, CALL) and L.Dist(ctx, v) <= Cast.Range(ctx, CALL) + 100 then
				return L.O(CALL, "point", "calling channel", 0.9, { loc = v.loc })
			end
			if Cast.Ready(ctx, SHOT) and L.Dist(ctx, v) <= Cast.Range(ctx, SHOT) then
				return L.O(SHOT, "target", "shot channel", 0.88, { target = v.unit })
			end
		end
	end

	-- 2. divers on her: Calling on herself, Slug the closest, Veil against right-clickers
	local close = L.Foes(ctx, 350)
	if #close > 0 and (sit == "fight" or sit == "retreat") and me.lastHitByHero < 2 then
		if Cast.Ready(ctx, CALL) and L.Knows(ctx, "callself", 0.4) then return L.O(CALL, "point", "calling on me", 0.86, { loc = me.loc }) end
		local phys = 0
		for _, v in ipairs(close) do if (v.dmg or 0) / math.max(0.3, v.aps or 1.6) > 60 then phys = phys + 1 end end
		if Cast.Ready(ctx, VEIL) and phys > 0 and me.hpPct < 0.6 and L.Knows(ctx, "veildefend", 0.5) then
			return L.O(VEIL, "self", "veil vs hitters", 0.85)
		end
		if Cast.Ready(ctx, SLUG) then return L.O(SLUG, "target", "slug peel", 0.8, { target = close[1].unit, walk = false }) end
	end

	-- 3. kills: Dead Shot (+ Slug) on a low hero
	for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SHOT))) do
		if not L.Immune(v) then
			local dmg = L.SpellDmg(ctx, { SHOT, SLUG }, v)
			if dmg > 0 and L.Kills(ctx, "shotkill" .. v.pid, dmg, v, 0.4) then
				if Cast.Ready(ctx, SHOT) then return L.O(SHOT, "target", "shot kill", 0.88, { target = v.unit, walk = sit == "fight" }) end
				if Cast.Ready(ctx, SLUG) then return L.O(SLUG, "target", "slug kill", 0.86, { target = v.unit }) end
			end
		end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		-- 4. The Calling on two or more (a strong Muerta waits for the clump), else on the focus if it is a caster
		if Cast.Ready(ctx, CALL) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, CALL) + 300), 300, Cast.Range(ctx, CALL) + 200)
			local need = L.Knows(ctx, "callclump", 0.4) and 2 or 1
			if loc ~= nil and n >= need then return L.O(CALL, "point", "calling " .. n, 0.8, { loc = loc }) end
		end
		-- 5. Dead Shot: the ricochet fear (strong), else straight on the focus
		if Cast.Ready(ctx, SHOT) then
			local s = bestShot(ctx)
			if s ~= nil and s.n >= 1 and L.Knows(ctx, "ricochet", 0.4) then return shotOrder(ctx, s, "shot fear " .. s.n, 0.8) end
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= Cast.Range(ctx, SHOT) + 150 then
				return L.O(SHOT, "target", "shot focus", 0.72, { target = v.unit })
			end
		end
		-- 6. Pierce the Veil: fight on, a target in her range, not into a magic-heavy lineup
		if Cast.Ready(ctx, VEIL) then
			local inRange = #L.Foes(ctx, me.range + 150)
			local magic = 0
			for _, v in ipairs(foes) do magic = magic + L.MagicThreat(v) end
			local heavy = magic > me.hp * 0.8 and not L.Sloppy(ctx, "veilmagic", 0.7, 10)
			if inRange > 0 and not heavy and (F.odds > 0.5 or (F.target ~= nil and L.HpPct(F.target) < 0.45)) then
				return L.O(VEIL, "self", "pierce the veil", 0.78)
			end
		end
		if Cast.Ready(ctx, SLUG) and F.target ~= nil and F.target.unit ~= nil and Cast.InRange(ctx, SLUG, F.target, 0) then
			return L.O(SLUG, "target", "slug focus", 0.6, { target = F.target.unit })
		end
		return nil
	end

	-- 7. running: a fear shot / Calling behind her on the chaser
	if sit == "retreat" then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 800 then
			if Cast.Ready(ctx, SHOT) and Cast.InRange(ctx, SHOT, v, 0) then return L.O(SHOT, "target", "shot chaser", 0.84, { target = v.unit, walk = false }) end
			if Cast.Ready(ctx, CALL) then return L.O(CALL, "point", "calling chaser", 0.82, { loc = U.toward(me.loc, v.loc, 250) }) end
		end
		return nil
	end

	-- 8. lane: a ricochet harass through the creep in front of their hero, or a straight shot with mana to spare
	if sit == "lane" and Cast.Ready(ctx, SHOT) and ctx.danger < 0.8 then
		local s = bestShot(ctx)
		if s ~= nil and s.n >= 1 and s.kind ~= "hero" and me.manaPct > 0.45 and L.Knows(ctx, "laneshot", 0.35) then
			return shotOrder(ctx, s, "lane ricochet", 0.55)
		end
		local v = L.Weakest(L.Foes(ctx, Cast.Range(ctx, SHOT)))
		if v ~= nil and me.manaPct > L.Est(ctx, "shotmana", 0.7) and not L.Immune(v) then
			return L.O(SHOT, "target", "lane shot", 0.5, { target = v.unit, walk = false })
		end
	end
	return nil
end

-- Farm: Dead Shot through a lined-up camp / wave is not worth its mana early; with mana spare it kills two creeps.
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SHOT) or ctx.me.manaPct < 0.6 or ctx.me.level < 7 then return nil end
	if #L.Foes(ctx, 1300) > 0 then return nil end
	local units = (group and group.units) or ctx.creeps.neutral or {}
	local best, bn
	for _, c in ipairs(units) do
		if U.valid(c) then
			local n = #D.Behind(ctx.me.loc, c:GetLocation(), U.dist(ctx.me.loc, c:GetLocation()) * 1.5, 140, units, c)
			if n >= 2 and (bn == nil or n > bn) then best, bn = c, n end
		end
	end
	if best ~= nil then return L.O(SHOT, "target", "shot farm " .. bn, 0.35, { target = best }) end
	return nil
end

-- Lane: a ranged carry with a strong harass spell trades when the shot is up
function H.Lane(ctx, plan)
	if Cast.Ready(ctx, SHOT) and plan.harass ~= nil then plan.harass = math.min(1, plan.harass + 0.15) end
	return plan
end

return H
