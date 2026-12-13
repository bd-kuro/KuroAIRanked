-- Spectre (heroes2). Position: 1.
--
-- Spectral Dagger (unit or point 1800, 16-22 s cd): 80-200 damage, a shadow path behind it (speed for her, slow for
--   them) and on the target. Strong use: the chase on a runner, the escape (thrown away from them toward safety), lane
--   harass from range; weak use: thrown into their team, or left for nothing in a chase.
-- Shadow Step (unit 1000, 15-24 s cd, 7.42): an illusion on the target that hits it; Reality can swap her onto it.
--   Strong use: on the fight target out of reach, then Reality onto it.
-- Dispersion (passive), Desolate (innate).
-- Reality (no learn, 1.5 s cd): she swaps to the illusion nearest the point. Used right after Haunt / Shadow Step.
-- Haunt (ultimate, global): an illusion on every enemy hero for 6 s. Strong use: when a team-mate's fight is on far away
--   (two or more of them there) or a seen hero anywhere is low, then Reality onto the one that matters; weak use: Haunt
--   and no Reality, or Haunt with no fight anywhere.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local World = require(GetScriptDirectory() .. "/kl/world")
local H = {}
H.name = "npc_dota_hero_spectre"

local DAGGER, STEP, REALITY, HAUNT = "spectre_spectral_dagger", "spectre_shadow_step", "spectre_reality", "spectre_haunt"
H.spells = { [DAGGER] = { manual = true }, [STEP] = { manual = true }, [REALITY] = { manual = true }, [HAUNT] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_blade_mail = { mode = "fight" } }

-- a far fight of the team worth Haunting into: a live enemy near an ally who is in trouble, or a low enemy seen anywhere
function H.HauntTarget(ctx)
	local best, bv
	for _, w in ipairs(World.Enemies(ctx)) do
		if w.live and w.loc ~= nil and L.Dist(ctx, w) > 2500 then
			local allies = 0
			for _, a in pairs(ctx.W.allies or {}) do
				if a.alive and a.loc ~= nil and a.unit ~= ctx.bot and U.dist(a.loc, w.loc) < 1000 then allies = allies + 1 end
			end
			local low = L.HpPct(w) < 0.35
			local val = allies * 2 + (low and 3 or 0)
			if (allies >= 1 or low) and (bv == nil or val > bv) then best, bv = w, val end
		end
	end
	return best
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()

	-- 0. Reality right after Haunt / Shadow Step: onto the target (re-checked: still live, its place known now)
	if hm.realityTill ~= nil and t < hm.realityTill and Cast.Ready(ctx, REALITY) then
		local w = hm.realityPid and World.Enemy(ctx, hm.realityPid)
		if w ~= nil and w.alive and w.live and w.loc ~= nil then
			hm.realityTill = nil
			return L.O(REALITY, "point", "reality", 0.93, { loc = w.loc, walk = false, instant = true })
		end
	end

	-- 1. Haunt into a far fight (not while fighting here)
	if Cast.Ready(ctx, HAUNT) and sit ~= "retreat" and #L.Foes(ctx, 1200) == 0 and me.hpPct > 0.5 then
		local w = H.HauntTarget(ctx)
		if w ~= nil then
			if L.Knows(ctx, "reality", 0.3) then hm.realityPid, hm.realityTill = w.pid, t + 4 end
			return L.O(HAUNT, "self", "haunt", 0.88)
		end
	end

	local foes = L.Foes(ctx, 1800)
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 2. escape: the dagger toward safety (its path is her speed)
	if sit == "retreat" and Cast.Ready(ctx, DAGGER) and ctx.safe ~= nil and L.Dist(ctx, foes[1]) < 900 then
		return L.O(DAGGER, "point", "dagger out", 0.85, { loc = U.toward(me.loc, ctx.safe, 1200), walk = false })
	end

	-- 3. Shadow Step onto the target out of reach, then Reality
	if go and v ~= nil and Cast.Ready(ctx, STEP) and L.Dist(ctx, v) > me.range + 300 and Cast.InRange(ctx, STEP, v, 0) then
		if #L.Foes(ctx, 700, v.loc) <= 2 or (F.odds or 0.5) > 0.6 then
			if L.Knows(ctx, "reality", 0.3) then hm.realityPid, hm.realityTill = v.pid, t + 2 end
			return L.O(STEP, "target", "shadow step", 0.8, { target = v.unit })
		end
	end

	-- 4. Dagger: the runner, the kill, lane harass
	if Cast.Ready(ctx, DAGGER) then
		local range = Cast.Range(ctx, DAGGER) + 100
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) and L.Kills(ctx, "sd" .. w.pid, Cast.Damage(ctx, DAGGER, w), w, 1) then
				return L.O(DAGGER, "target", "dagger kill", 0.85, { target = w.unit })
			end
		end
		if v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
			if go and L.Dist(ctx, v) > me.range + 150 then return L.O(DAGGER, "target", "dagger chase", 0.75, { target = v.unit }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "sdmana", 0.65) and ctx.danger < 0.8 then
				return L.O(DAGGER, "target", "dagger harass", 0.45, { target = v.unit, walk = false })
			end
		end
	end
	return nil
end
return H
