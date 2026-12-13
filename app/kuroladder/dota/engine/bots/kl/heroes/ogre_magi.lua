-- Ogre Magi (heroes1). Positions: 5, 4, 3.
--
-- Multicast (passive ultimate): targeted spells may repeat (Fireblast on the same target, Ignite / Bloodlust /
--   Fire Shield onto others near Ogre). No decision beyond casting the targeted spells when they matter.
-- Fireblast (unit 525, 0.45 s cast point, 1.2 s stun, 100-250): the stun of the fight, the channel interrupt, the
--   peel, the lane kill with the partner. Strong Ogres hold it for the moment, weak ones open with it on anyone.
-- Ignite (unit 700-1000, burn + 25% slow 7 s): lane harass (cheap, long), the slow on a runner, fight damage.
-- Bloodlust (ally unit 650, 30 s attack speed + move speed; more on Ogre; towers too): the right-click core before a
--   fight, the carry farming, Ogre himself when he fights; kept up on the core between fights (autocast in a
--   real game; here cast on the best ally in range without it).
-- Fire Shield (shard, ally 600): the ally being hit by heroes.
-- Unrefined Fireblast (scepter): the second stun, cast like Fireblast.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_ogre_magi"

local BLAST, IGNITE, LUST, UNREF, SHIELD = "ogre_magi_fireblast", "ogre_magi_ignite", "ogre_magi_bloodlust", "ogre_magi_unrefined_fireblast",
	"ogre_magi_smash"
H.spells = { [BLAST] = { manual = true }, [IGNITE] = { manual = true }, [LUST] = { manual = true }, [UNREF] = { manual = true },
	[SHIELD] = { manual = true } }

local function hasLust(u)
	local ok, v = pcall(u.HasModifier, u, "modifier_ogre_magi_bloodlust")
	return ok and v == true
end

-- the best Bloodlust target in range: a right-click core in a fight or farming, else Ogre himself in a fight
local function lustTarget(ctx, sit)
	local best, bv
	for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, LUST) + 100)) do
		if a.unit ~= nil and not hasLust(a.unit) then
			local val = (a.pos ~= nil and a.pos <= 3 and 3 or 1) + (a.level or 1) / 10
			if bv == nil or val > bv then best, bv = a.unit, val end
		end
	end
	if best == nil and sit == "fight" and not hasLust(ctx.bot) then best = ctx.bot end
	return best
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1200)
	local blast = (Cast.Ready(ctx, UNREF) and UNREF) or (Cast.Ready(ctx, BLAST) and BLAST) or nil

	-- 1. channels, then the peel
	if blast ~= nil then
		for _, v in ipairs(foes) do
			if L.Channeling(v) and not L.Immune(v) and Cast.InRange(ctx, blast, v, 80) then return L.O(blast, "target", "blast channel", 0.9, { target = v.unit }) end
		end
		if sit == "fight" or sit == "retreat" then
			local a = Fight.Save(ctx)
			local v = a and L.Foes(ctx, 400, a.loc)[1]
			if v ~= nil and not L.Disabled(v) and not L.Immune(v) and Cast.InRange(ctx, blast, v, 150) then
				return L.O(blast, "target", "blast peel", 0.88, { target = v.unit })
			end
		end
	end
	-- 2. Fire Shield on the ally the heroes hit
	if Cast.Ready(ctx, SHIELD) and (sit == "fight" or sit == "retreat") then
		local a = Fight.Save(ctx)
		if a ~= nil and Cast.InRange(ctx, SHIELD, a.unit, 100) then return L.O(SHIELD, "target", "fire shield", 0.85, { target = a.unit }) end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) then
			-- the stun: a strong Ogre on the target that is not already held, when it lands into team damage
			if blast ~= nil and not L.Disabled(v) and L.Dist(ctx, v) < Cast.Range(ctx, blast) + 200 then
				return L.O(blast, "target", "blast focus", 0.8, { target = v.unit })
			end
			if Cast.Ready(ctx, IGNITE) and L.Dist(ctx, v) < Cast.Range(ctx, IGNITE) + 100 then
				return L.O(IGNITE, "target", "ignite focus", 0.65, { target = v.unit })
			end
		end
		if Cast.Ready(ctx, LUST) then
			local tg = lustTarget(ctx, sit)
			if tg ~= nil then return L.O(LUST, "target", "bloodlust fight", 0.6, { target = tg }) end
		end
		return nil
	end
	if sit == "retreat" then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 600 and not L.Disabled(v) then
			if blast ~= nil and Cast.InRange(ctx, blast, v, 0) then return L.O(blast, "target", "blast chaser", 0.86, { target = v.unit, walk = false }) end
			if Cast.Ready(ctx, IGNITE) and Cast.InRange(ctx, IGNITE, v, 0) then return L.O(IGNITE, "target", "ignite chaser", 0.8, { target = v.unit, walk = false }) end
		end
		return nil
	end
	if sit == "lane" then
		local kc = F.killChance or 0
		for _, v in ipairs(foes) do
			if blast ~= nil and kc > 0.5 and #L.Allies(ctx, 900) > 0 and Cast.InRange(ctx, blast, v, 0) then
				return L.O(blast, "target", "blast lane kill", 0.7, { target = v.unit, walk = false })
			end
			-- a weak Ogre blasts for harass and has no stun when it matters
			if blast ~= nil and L.Sloppy(ctx, "blastharass", 0.6, 8) and Cast.InRange(ctx, blast, v, 0) then
				return L.O(blast, "target", "blast harass", 0.5, { target = v.unit, walk = false })
			end
			if Cast.Ready(ctx, IGNITE) and me.manaPct > L.Est(ctx, "ig", 0.5) and Cast.InRange(ctx, IGNITE, v, 0) and ctx.danger < 0.9 then
				return L.O(IGNITE, "target", "ignite harass", 0.5, { target = v.unit, walk = false })
			end
		end
	end
	-- 3. Bloodlust kept on the core between fights (the farming carry next to Ogre)
	if Cast.Ready(ctx, LUST) and me.manaPct > 0.35 and (sit == "lane" or sit == "farm" or sit == "push" or sit == "idle" or sit == "travel") then
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, LUST) + 50)) do
			if a.unit ~= nil and (a.pos or 5) <= 3 and not hasLust(a.unit) and L.Knows(ctx, "lustcore", 0.3) then
				return L.O(LUST, "target", "bloodlust core", 0.4, { target = a.unit, walk = false })
			end
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)       -- a tanky melee support with a big hit
	return plan
end
return H
