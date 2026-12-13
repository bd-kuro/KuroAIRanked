-- Beastmaster (heroes_c). Position: 3 (also 4).
--
-- Wild Axes (point 1500, two axes that fly out 450 apart and come back, 175 wide, 8 s cd): 45-165 damage and a
--   stacking damage amplification on whatever they cut, out and back. Strong use: lane harass from far on a hero
--   standing apart from his creeps, the fight nuke through two heroes, waves and camps; weak use: thrown at a hero
--   in the middle of his wave for nothing extra, or at max range so only the far edge clips.
-- Summon Boar (no target, 30 s cd, 60 s): a slowing ranged unit. Strong use: kept up for pushing and fights,
--   resummoned before they start; weak use: forgotten.
-- Summon Hawk (no target, 25 s cd, 25 s): two hawks that circle him with 600-750 vision and dive heroes in 500 for a
--   root and damage. Strong use: as a fight / gank starts (the root), to see a runner into the fog; weak use: never.
-- Thunderhide (scepter, summon): a big unit with a slam. Before a fight.
-- Primal Roar (ultimate, unit 600, pierces BKB, 3-4 s stun, 60% slow on the sides): Strong use: on the enemy who
--   decides the fight (their core, a channeling hero, the one about to save); with a blink from the fog; the channel
--   interrupt. Weak use: on the nearest tank, or at the start into four heroes with nobody to follow.
-- Inner Beast (innate aura): attack speed for him and nearby allies.
-- Combos: hawks -> (blink) Roar -> axes through the stunned hero -> boar hits.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_beastmaster"

local AXES, BOAR, HAWK, HIDE, ROAR = "beastmaster_wild_axes", "beastmaster_summon_razorback", "beastmaster_summon_raptor",
	"beastmaster_summon_thunderhide", "beastmaster_primal_roar"
H.spells = { [AXES] = { manual = true }, [BOAR] = { manual = true }, [HAWK] = { manual = true }, [HIDE] = { manual = true },
	[ROAR] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function up(ctx, key, dur)
	local m = L.Mem(ctx)
	return m[key] ~= nil and GameTime() - m[key] < dur - 3
end

-- the hero who decides the fight, as the bot reads it
local function roarValue(v, ctx)
	local val = (v.dmg or 50) / math.max(0.3, v.aps or 1.6) + (v.level or 1) * 4
	local p = L.PosOf(v, ctx)
	if p ~= nil and p <= 2 then val = val * 1.3 end
	if L.Channeling(v) then val = val * 3 end
	if L.HpPct(v) < 0.2 then val = val * 0.4 end
	return val
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- 1. Roar: channels anywhere in reach; then the decider; blink -> Roar from out of reach
	if Cast.Ready(ctx, ROAR) then
		local range = Cast.Range(ctx, ROAR)
		for _, w in ipairs(L.Foes(ctx, range + 100)) do
			if L.Channeling(w) then return L.O(ROAR, "target", "roar channel", 0.94, { target = w.unit }) end
		end
		if go and #foes > 0 then
			local pick, bv
			local smart = L.Knows(ctx, "roarpick", 0.4)
			for _, w in ipairs(L.Foes(ctx, range + 1100)) do
				local val = smart and roarValue(w, ctx) or (1e4 - L.Dist(ctx, w))
				if bv == nil or val > bv then pick, bv = w, val end
			end
			if pick ~= nil then
				local d = L.Dist(ctx, pick)
				local blink = L.Blink(ctx)
				if d <= range + 60 then
					return L.O(ROAR, "target", "roar", 0.9, { target = pick.unit })
				elseif blink ~= nil and d < 1150 + range then
					hm.roarNext, hm.roarTill = pick, t + 1.0
					return L.O(blink, "point", "blink roar", 0.9, { loc = U.toward(pick.loc, me.loc, range - 150), clamp = true, instant = true })
				end
			end
		end
		if hm.roarNext ~= nil and t < hm.roarTill and hm.roarNext.live and hm.roarNext.unit ~= nil then
			local w = hm.roarNext
			hm.roarNext = nil
			return L.O(ROAR, "target", "roar after blink", 0.92, { target = w.unit, instant = true })
		end
	end

	-- 2. summons before the fight / while pushing
	if go and #foes > 0 then
		if Cast.Ready(ctx, HAWK) and not up(ctx, "hawkAt", 25) then
			hm.hawkAt = t
			return L.O(HAWK, "self", "hawks", 0.7)
		end
		if Cast.Ready(ctx, HIDE) and L.Scepter(ctx) and L.Dist(ctx, foes[1]) < 1000 then return L.O(HIDE, "self", "thunderhide", 0.7) end
	end
	if Cast.Ready(ctx, BOAR) and not up(ctx, "boarAt", 60) and not L.Sloppy(ctx, "boarforget", 0.5, 20) then
		if (go and #foes > 0) or ((sit == "push" or sit == "farm") and (#ctx.creeps.enemy + #ctx.creeps.neutral) >= 2)
			or (sit == "lane" and me.level >= 3) then
			hm.boarAt = t
			return L.O(BOAR, "self", "boar " .. sit, go and 0.65 or 0.35)
		end
	end

	-- 3. Wild Axes: through two heroes / the fight target, lane harass on a hero apart from his wave, waves and camps
	if Cast.Ready(ctx, AXES) then
		local range = Cast.Range(ctx, AXES)
		local w = Cast.Val(ctx, AXES, "radius")
		if w <= 0 then w = 175 end
		local heroes = L.Foes(ctx, math.min(range, 1300))
		if go and #heroes > 0 then
			local loc, n = Cast.BestLine(ctx, heroes, w, math.min(range, 1300))
			if loc ~= nil and n >= 2 then return L.O(AXES, "point", "axes " .. n, 0.7, { loc = loc }) end
			if v ~= nil and L.Dist(ctx, v) < 1200 then return L.O(AXES, "point", "axes", 0.65, { target = v, loc = v.loc, aim = "lead" }) end
		end
		if sit == "lane" and me.manaPct > 0.5 and ctx.danger < 0.9 then
			for _, h in ipairs(heroes) do
				local d = L.Dist(ctx, h)
				-- a hero apart from his creeps (the axe goes through him, not the wave) at a range the axes reach fully
				local apart = L.CountAt(ctx.creeps.enemy, h.loc, 300) == 0
				if d < 1000 and (apart or L.Sloppy(ctx, "axeswave", 0.6, 8)) then
					return L.O(AXES, "point", "axes harass", 0.45, { target = h, loc = h.loc, aim = "lead", walk = false })
				end
			end
		end
		if (sit == "farm" or sit == "push") and #foes == 0 and me.manaPct > 0.4 then
			local cr = L.CreepsAt(ctx, me.loc, 900)
			local loc, n = Cast.BestLine(ctx, cr, w, 900)
			if loc ~= nil and n >= 3 then return L.O(AXES, "point", "axes farm " .. n, 0.35, { loc = loc }) end
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
