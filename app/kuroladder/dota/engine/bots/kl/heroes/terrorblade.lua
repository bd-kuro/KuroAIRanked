-- Terrorblade (heroes_d). Position: 1.
--
-- Reflection (point 700, 400 radius, 23-14 s): every enemy hero in the area gets an invulnerable illusion of itself
--   that attacks it, plus a 15-30% move / attack slow. Strong use: on the clump as the fight starts, on a runner to
--   keep him slowed. Weak use: on one hero walking away from his team, or as a nuke on full-hp tanks with no follow-up.
-- Conjure Image (no target, 16 s): an illusion for 34 s (25-40% damage, takes 250%). The farm engine: one image per
--   cooldown in farm / push, images on the next camp or wave, images to make a fight look bigger. Weak use: never
--   (no images while farming) or casting them in lane to die to creeps.
-- Metamorphosis (no target, 145-130 s): demon for 35-50 s, ranged 450-600, +20-80 damage, its aura gives images the
--   form. Strong use: a won fight, a tower to take, a big farm push with images. Weak use: on cooldown in the jungle
--   when a fight comes 30 s later, or after the fight is lost.
-- Demon Zeal (shard, no target): 20% current hp for attack / move speed; good before Sunder (lower hp% to swap).
-- Terror Wave (scepter, immediate): a wave from TB that fears every enemy hero it reaches for 2 s and makes him a
--   demon briefly. Strong use: when three are on him, or to peel and run. Weak use: one hero, no follow-up.
-- Sunder (unit 475, both teams, 110-40 s): swaps hp PERCENT with the target (each down to 35-25% at least).
--   Strong use: at about 25-35% hp onto the enemy hero with the highest hp% (or an ally if no enemy is in reach),
--   then kill him while he is at TB's old percentage; Zeal / a hit taken first lowers his own percentage.
--   Weak use: at 50-60% hp (little gained), onto a low hero (gains nothing), or too late (dead first).
-- Combos: Metamorphosis -> Reflection on the clump -> attacks; low: Sunder the healthiest, turn around and fight.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local D = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_d")
local H = {}
H.name = "npc_dota_hero_terrorblade"

local REFL, IMAGE, META, ZEAL, WAVE, SUNDER = "terrorblade_reflection", "terrorblade_conjure_image", "terrorblade_metamorphosis",
	"terrorblade_demon_zeal", "terrorblade_terror_wave", "terrorblade_sunder"
H.spells = { [REFL] = { manual = true }, [IMAGE] = { manual = true }, [META] = { manual = true }, [ZEAL] = { manual = true },
	[WAVE] = { manual = true }, [SUNDER] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

local function hpPctOf(x)
	if U.isRec(x) then return L.HpPct(x) end
	return x.hpPct or 1
end

-- Sunder: what TB gains (target's hp% - his own), the best target among enemies and allies in reach
function H.SunderPick(ctx)
	local me = ctx.me
	local range = Cast.Range(ctx, SUNDER) + 100
	local floorPct = Cast.Val(ctx, SUNDER, "hit_point_minimum_pct") / 100
	if floorPct <= 0 then floorPct = 0.3 end
	local best, gain, enemy
	for _, v in ipairs(L.Foes(ctx, range)) do
		if not L.Immune(v) then
			local g = hpPctOf(v) - math.max(me.hpPct, floorPct)
			if gain == nil or g > gain then best, gain, enemy = v, g, true end
		end
	end
	-- an ally only when no enemy gives as much (a strong TB prefers the enemy: it hurts them too)
	for _, a in ipairs(L.Allies(ctx, range)) do
		local g = (a.hpPct or 1) - math.max(me.hpPct, floorPct) - 0.15
		if gain == nil or g > gain then best, gain, enemy = a, g, false end
	end
	return best, gain or 0, enemy
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local hm = L.Mem(ctx)

	-- 1. Sunder when low and someone has a lot more hp% (a weak TB swaps early or onto anyone)
	if Cast.Ready(ctx, SUNDER) and #foes > 0 and (sit == "fight" or sit == "retreat" or sit == "lane" or sit == "gank") then
		local line = L.Est(ctx, "sunderline", 0.35)
		if L.Sloppy(ctx, "sunderearly", 0.6, 8) then line = 0.65 end
		local hurt = me.hpPct < line and (me.lastHitByHero < 3 or (F.threatToMe or 0) > 0)
		if hurt then
			local v, gain = H.SunderPick(ctx)
			if v ~= nil and gain > 0.25 then
				-- Demon Zeal first lowers his own hp% (strong TB, shard)
				if Cast.Ready(ctx, ZEAL) and me.hpPct > 0.3 and L.Knows(ctx, "zealsunder", 0.7) then return L.O(ZEAL, "self", "zeal before sunder", 0.92, { instant = true }) end
				return L.O(SUNDER, "target", "sunder +" .. math.floor(gain * 100), 0.93, { target = v.unit })
			end
		end
	end

	-- 2. Terror Wave: three on him, or two on him while he runs
	if Cast.Ready(ctx, WAVE) and (sit == "fight" or sit == "retreat") then
		local n = #L.Foes(ctx, 700)
		if n >= 3 or (sit == "retreat" and n >= 1 and me.hpPct < 0.4) then return L.O(WAVE, "self", "terror wave " .. n, 0.85) end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #foes > 0 then
		-- 3. Metamorphosis for a fight he takes (a weak TB has used it farming a minute ago, or keeps it)
		if Cast.Ready(ctx, META) and #L.Foes(ctx, 900) > 0 and (F.odds > 0.45 or F.targetWhy == "kill") then
			return L.O(META, "self", "metamorphosis", 0.82, { instant = true })
		end
		-- 4. Reflection on the clump (two), else on the focus when it is a fight
		if Cast.Ready(ctx, REFL) then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, REFL) + 400), Cast.Radius(ctx, REFL), Cast.Range(ctx, REFL) + 200)
			if loc ~= nil and n >= 2 then return L.O(REFL, "point", "reflection " .. n, 0.8, { loc = loc }) end
			local v = F.target
			if v ~= nil and v.unit ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, REFL) + 200 then
				return L.O(REFL, "point", "reflection focus", 0.7, { loc = v.loc })
			end
		end
		-- 5. images for more damage once the fight is on
		if Cast.Ready(ctx, IMAGE) and me.manaPct > 0.25 then return L.O(IMAGE, "self", "image in fight", 0.5) end
		return nil
	end

	-- 6. a runner: Reflection slows him
	if (sit == "gank" or sit == "fight") and Cast.Ready(ctx, REFL) and F.target ~= nil and F.target.unit ~= nil and L.HpPct(F.target) < 0.5 then
		if L.Dist(ctx, F.target) <= Cast.Range(ctx, REFL) + 100 then return L.O(REFL, "point", "reflection runner", 0.72, { loc = F.target.loc }) end
	end

	-- 7. farm / push: an image every cooldown; Metamorphosis for a tower or a big stacked push (strong TB only)
	if (sit == "farm" or sit == "push") and #foes == 0 then
		return H.Farm(ctx, nil)
	end
	return nil
end

function H.Farm(ctx, group)
	local me = ctx.me
	if #L.Foes(ctx, 1400) > 0 then return nil end
	if Cast.Ready(ctx, IMAGE) and me.manaPct > L.Est(ctx, "imagemana", 0.3) and L.Knows(ctx, "imagefarm", 0.25) then
		return L.O(IMAGE, "self", "image farm", 0.4)
	end
	if ctx.sit == "push" and Cast.Ready(ctx, META) and ctx.towers.enemy ~= nil and U.valid(ctx.towers.enemy)
		and U.dist(me.loc, ctx.towers.enemy:GetLocation()) < 900 and L.Knows(ctx, "metatower", 0.5) then
		return L.O(META, "self", "meta tower", 0.55)
	end
	return nil
end

-- Images: fight what TB fights; on their own in farm, clear the creeps nearest TB (the core runs their split farm);
-- leave lane creeps alone while TB lanes (an image there is a waste), run with him.
function H.Minion(ctx, unit)
	return D.Basic(ctx, unit, { key = "tb", need = 0.3, leash = 1400, lane = "follow" })
end

return H
