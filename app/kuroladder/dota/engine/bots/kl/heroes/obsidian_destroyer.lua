-- Outworld Destroyer (heroes_b). Positions: 2.
--
-- Arcane Orb (attack modifier, autocast): pure damage = 9-12% of his current mana, costs mana. Strong use: every hit on
--   a hero he fights or trades with while mana stays for Imprison + Eclipse; weak use: orbing creeps down to no mana.
-- Astral Imprisonment (unit 650, ally or enemy, cast point 0.3): banishes the unit 1.75-4 s (untouchable, can do
--   nothing), damage when it ends, steals max mana. Strong use: the channel stop, the save of a team-mate about to die
--   (and of himself), removing the enemy who would turn the fight (their carry / their disabler) while his team kills
--   the rest, lane harass. Weak use: imprisoning the enemy his team is about to kill (it SAVES him), or a full-hp
--   team-mate.
-- Objurgation (no target): a barrier from his mana. Strong use: when the damage starts on him; weak use: at full hp.
-- Sanity's Eclipse (ult, point 700, 500-550): base + 0.35 x (his mana - their mana) magic damage. Strong use: the kill
--   on low-mana heroes, 2+ heroes in the circle; weak use: on one full-hp int hero (little damage).
-- Equilibrium (innate): mana back from his attacks / spells.
-- Combos: orb harass -> Imprison when they commit on him -> Eclipse on the clump; Imprison the enemy carry, kill the rest.
-- Roles: pos 2 only: a mana-pool right-clicker who wins the mid with orbs and Imprison.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_obsidian_destroyer"

local ORB, PRISON, OBJ, ECLIPSE = "obsidian_destroyer_arcane_orb", "obsidian_destroyer_astral_imprisonment",
	"obsidian_destroyer_objurgation", "obsidian_destroyer_sanity_eclipse"
H.spells = { [ORB] = { manual = true }, [PRISON] = { manual = true }, [OBJ] = { manual = true }, [ECLIPSE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_force_staff = { mode = "escape" } }

function H.OrbDmg(ctx, v)
	return ctx.me.mana * Cast.Val(ctx, ORB, "mana_pool_damage_pct") / 100
end
-- Eclipse damage on v (magic): base + multiplier x mana difference (their mana as last seen)
function H.EclipseDmg(ctx, v)
	local diff = math.max(0, ctx.me.mana - (v.mana or 0))
	local raw = Cast.Val(ctx, ECLIPSE, "base_damage") + Cast.Val(ctx, ECLIPSE, "damage_multiplier") * diff
	return Cast.Resist(v, raw, "magical")
end
local function eclipseR(ctx)
	local r = Cast.Val(ctx, ECLIPSE, "radius")
	return r > 0 and r or 500
end

-- who would turn the fight: the enemy in range with the most damage that is NOT the one dying
local function turnHero(ctx, F)
	local best, bv
	for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, PRISON) + 100)) do
		if not L.Immune(v) and v ~= F.target then
			local val = (v.dmg or 50) / math.max(0.3, v.aps or 1.6) + (L.DisableUp(v) and 60 or 0)
			if bv == nil or val > bv then best, bv = v, val end
		end
	end
	return best
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)

	-- 1. Imprison: channels, the save (an ally or himself), then the enemy who would turn the fight
	if Cast.Ready(ctx, PRISON) then
		local range = Cast.Range(ctx, PRISON)
		for _, v in ipairs(L.Foes(ctx, range + 100)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(PRISON, "target", "prison channel", 0.92, { target = v }) end
		end
		local a = Fight.Save(ctx)
		if a ~= nil and U.dist(a.loc, me.loc) <= range + 100 and L.Knows(ctx, "prisonsave", 0.35) then
			return L.O(PRISON, "target", "prison save", 0.9, { target = a.unit })
		end
		if (sit == "retreat" or sit == "fight") and me.hpPct < 0.25 and me.lastHitByHero < 1 and #foes > 0 and L.Knows(ctx, "prisonself", 0.4) then
			return L.O(PRISON, "target", "prison self", 0.9, { target = ctx.bot, instant = true })
		end
		if sit == "fight" and F.shouldFight and #foes >= 2 then
			local v = turnHero(ctx, F)
			if L.Sloppy(ctx, "prisonfocus", 0.75, 8) then v = F.target end
			if v ~= nil and v.live and v.unit ~= nil then return L.O(PRISON, "target", "prison isolate", 0.78, { target = v }) end
		end
		if sit == "lane" and me.manaPct > L.Est(ctx, "prisonlane", 0.7) and L.Knows(ctx, "prisonlane", 0.4) then
			local v = foes[1]
			if v ~= nil and L.Dist(ctx, v) <= range and not L.Immune(v) then
				return L.O(PRISON, "target", "prison harass", 0.5, { target = v, walk = false })
			end
		end
	end

	-- 2. Sanity's Eclipse: a kill, or two+ heroes in the circle
	if Cast.Ready(ctx, ECLIPSE) and (sit == "fight" or sit == "gank") then
		local r = eclipseR(ctx)
		local cand = L.Foes(ctx, Cast.Range(ctx, ECLIPSE) + r)
		local loc, n = Cast.BestAoE(ctx, cand, r - 60, Cast.Range(ctx, ECLIPSE))
		if loc ~= nil then
			local kills = 0
			for _, v in ipairs(cand) do
				if U.dist(v.loc, loc) <= r - 60 and L.Kills(ctx, "ecl" .. v.pid, H.EclipseDmg(ctx, v), v, 0.3) then kills = kills + 1 end
			end
			if kills >= 1 or (n >= 2 and F.shouldFight) then return L.O(ECLIPSE, "point", "eclipse " .. n .. " k" .. kills, 0.85, { loc = loc }) end
		end
	end

	-- 3. Objurgation: when the damage starts on him
	if Cast.Ready(ctx, OBJ) and me.lastHitByHero < 1 and #foes > 0 and (me.hpPct < 0.8 or (F.threatToMe or 0) > me.hp * 0.1) then
		return L.O(OBJ, "self", "objurgation", 0.8, { instant = true })
	end

	-- 4. Arcane Orb on heroes (keeps mana for Imprison)
	if Cast.Ready(ctx, ORB) and (sit == "fight" or sit == "gank" or sit == "lane") then
		local v = F.target
		if sit == "lane" or v == nil or not v.live then v = foes[1] end
		local prisonCost = (Cast.Handle(ctx, PRISON) and Cast.Handle(ctx, PRISON):GetManaCost()) or 150
		if v ~= nil and v.live and v.unit ~= nil and L.Dist(ctx, v) <= me.range + 60 and not L.Immune(v)
			and (me.mana - prisonCost > me.maxMana * 0.25 or sit == "fight" or L.Sloppy(ctx, "orbdry", 0.6, 6)) then
			return L.O(ORB, "target", "arcane orb", 0.6, { target = v, attack = true, walk = false })
		end
	end
	return nil
end

-- Lane: a ranged mid who trades with orbs.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.5)
	return plan
end
return H
