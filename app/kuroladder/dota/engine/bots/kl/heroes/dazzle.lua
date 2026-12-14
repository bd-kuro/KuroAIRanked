-- Dazzle (heroes2). Position: 5 / 4.
--
-- Poison Touch (unit 500-800, 15-24 s cd): a cone of poison on 2-8 enemies, damage over 3.5-8 s and a growing slow.
--   Strong use: on the fight target with others behind it in the cone, lane harass when the cone also catches the
--   support; weak use: on creeps.
-- Shallow Grave (ally unit 900, 18-30 s cd): the target cannot die for 4-5.5 s. Strong use: late, on the team-mate
--   who dies in the next second or two (low and being hit), himself as well; weak use: early on a hurt but safe ally
--   (it runs out before the burst), or too late (the ally is already dead).
-- Shadow Wave (ally unit 800, 7-10 s cd): heals 85-145 on up to 3-6 allies bouncing within 475 and deals the same around
--   each healed unit (185). Strong use: heals the hurt team-mates in a fight with enemies next to them (damage too),
--   lane harass through his own creep next to the enemy hero; weak use: healing full allies.
-- Nothl Projection (ultimate, 7.42 rework; read from the files, unsure): not used by the bot (its soul-return mechanics
--   are not readable through the API). Weave / Bad Juju facets stay with the generic rules.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_dazzle"

local TOUCH, GRAVE, WAVE, PROJ = "dazzle_poison_touch", "dazzle_shallow_grave", "dazzle_shadow_wave", "dazzle_nothl_projection"
H.spells = { [TOUCH] = { manual = true }, [GRAVE] = { manual = true }, [WAVE] = { manual = true }, [PROJ] = { manual = true },
	dazzle_nothl_projection_end = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- seconds until this ally (A record / the bot) dies to what is on it, as the bot reads it
local function lifeLeft(ctx, a, hp, ago)
	if ago == nil or ago > 1.5 then return 99 end
	local foes = L.Foes(ctx, 900, a.loc or ctx.me.loc)
	local dps = 0
	for _, v in ipairs(foes) do dps = dps + (v.dmg or 60) / math.max(0.4, v.aps or 1.5) + 40 end
	if dps <= 0 then return 99 end
	return hp / dps
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local inFight = sit == "fight" or sit == "retreat" or sit == "defend" or sit == "gank"

	-- 1. Shallow Grave: the one who dies in the next ~1.5 s (late, not early); weak: early on a hurt ally
	if Cast.Ready(ctx, GRAVE) and #foes > 0 and inFight then
		local range = Cast.Range(ctx, GRAVE) + 100
		local line = L.Est(ctx, "gravelife", 1.5)
		local best, bl
		for _, a in ipairs(L.Allies(ctx, range)) do
			local ok, ago = pcall(a.unit.TimeSinceDamagedByAnyHero, a.unit)
			local life = lifeLeft(ctx, a, L.Hp(a), ok and ago or nil)
			if life <= line and (bl == nil or life < bl) then best, bl = a.unit, life end
		end
		local mine = lifeLeft(ctx, { loc = me.loc }, me.hp, me.lastHitByHero)
		if mine <= line and (bl == nil or mine < bl) then best, bl = ctx.bot, mine end
		if best == nil and L.Sloppy(ctx, "graveearly", 0.6, 6) then
			for _, a in ipairs(L.Allies(ctx, range)) do if (a.hpPct or 1) < 0.6 then best = a.unit break end end
		end
		if best ~= nil then return L.O(GRAVE, "target", "shallow grave", 0.95, { target = best, instant = bl ~= nil and bl < 0.8 }) end
	end

	-- 2. Shadow Wave: hurt team-mates (more with enemies beside them); lane harass through a creep by the enemy
	if Cast.Ready(ctx, WAVE) then
		local range = Cast.Range(ctx, WAVE) + 100
		local heal = Cast.Val(ctx, WAVE, "damage")
		local dr = Cast.Val(ctx, WAVE, "damage_radius")
		if dr <= 0 then dr = 185 end
		local best, bv
		local cands = L.Allies(ctx, range)
		for _, a in ipairs(cands) do
			local missing = (a.maxHp or 1000) * (1 - (a.hpPct or 1))
			local val = math.min(missing, heal) + heal * #L.Foes(ctx, dr, a.loc)
			if (missing >= heal * 0.6 or #L.Foes(ctx, dr, a.loc) > 0) and (bv == nil or val > bv) then best, bv = a.unit, val end
		end
		if me.maxHp * (1 - me.hpPct) >= heal * 0.6 and (bv == nil or heal > bv) then best, bv = ctx.bot, heal end
		if best ~= nil and (inFight or (sit == "lane" and bv >= heal)) then return L.O(WAVE, "target", "shadow wave", 0.75, { target = best }) end
		if sit == "lane" and me.manaPct > L.Est(ctx, "swmana", 0.5) and #foes > 0 and L.Knows(ctx, "wavecreep", 0.4) then
			for _, c in ipairs(ctx.creeps.ally) do
				if U.valid(c) and U.dist(me.loc, c:GetLocation()) < range and #L.Foes(ctx, dr - 20, c:GetLocation()) > 0 then
					return L.O(WAVE, "target", "wave harass", 0.5, { target = c, walk = false })
				end
			end
		end
	end

	-- 3. Poison Touch: the fight target (more behind it), lane harass
	if Cast.Ready(ctx, TOUCH) and #foes > 0 then
		local v = F.target
		local range = Cast.Range(ctx, TOUCH) + 100
		if v ~= nil and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
			if inFight and (F.shouldFight or F.targetWhy == "kill" or sit == "retreat") then return L.O(TOUCH, "target", "poison touch", 0.7, { target = v.unit }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "ptmana", 0.6) and ctx.danger < 0.85 then
				return L.O(TOUCH, "target", "touch harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end
	return nil
end
return H
