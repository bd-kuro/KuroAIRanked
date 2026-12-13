-- Monkey King (heroes1). Positions: 1, 2.
--
-- Boundless Strike (point 1100, line 150 radius, stun 0.75-1.5 s, crit 120-150% of his attack + flat, True Strike,
--   counts toward Jingu): the stun in a fight (through two when they line up), the kill from range, the catch on a
--   runner; with Jingu charges a lane hit on the enemy core. Weak MKs strike into nothing or into creeps.
-- Jingu Mastery (passive): four hits on the same hero give four charged hits with bonus damage and lifesteal. In
--   lane a mid / safe-lane MK trades hard on the enemy hero to build it (H.Lane).
-- Tree Dance (tree 1000): jump to a tree; away from danger (escape) or toward the fight. Taking damage on the ground
--   puts it on cooldown, so a strong MK leaves early, a weak one too late.
-- Primal Spring (from a tree, point 800, channel up to 1.75 s, 375 radius damage + slow by channel time): the gank
--   from the trees onto a hero that cannot leave the circle in time.
-- Mischief (innate, disguise, 0.1 s invulnerable): breaks a chase that has lost sight of him.
-- Wukong's Command (point, rings 300 / 750, soldiers hit heroes for 14 s, +armor, MK must stay inside): on top of a
--   stunned clump, or where two or more enemies cannot walk out; never on one hero who walks away.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_monkey_king"

local STRIKE, TREE, SPRING, JINGU, ULT, MISCHIEF = "monkey_king_boundless_strike", "monkey_king_tree_dance", "monkey_king_primal_spring",
	"monkey_king_jingu_mastery", "monkey_king_wukongs_command", "monkey_king_mischief"
H.spells = { [STRIKE] = { manual = true }, [TREE] = { manual = true }, [SPRING] = { manual = true }, [ULT] = { manual = true },
	[MISCHIEF] = { manual = true }, monkey_king_primal_spring_early = { manual = true }, monkey_king_untransform = { manual = true },
	monkey_king_transfiguration = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function strikeDmg(ctx, v)
	local crit = Cast.Val(ctx, STRIKE, "strike_crit_mult") / 100
	local raw = ctx.me.dmg * math.max(1, crit) + Cast.Val(ctx, STRIKE, "strike_flat_damage")
	return Cast.Resist(v, raw, "physical")
end
H.StrikeDmg = strikeDmg

-- a tree `dist` (+-300) away from `from`, on the side away from `away` (nil: any), not closer to danger
local function treeAway(ctx, away, dist)
	local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, 1000)
	if not ok or type(trees) ~= "table" then return nil end
	local best, bs
	for i = 1, math.min(#trees, 40) do
		local okL, p = pcall(GetTreeLocation, trees[i])
		if okL and p ~= nil then
			local d = U.dist(ctx.me.loc, p)
			if d > 350 and d < 1000 then
				local sc = -math.abs(d - (dist or 800))
				if away ~= nil then sc = sc + 1.5 * (U.dist(p, away) - U.dist(ctx.me.loc, away)) end
				if bs == nil or sc > bs then best, bs = trees[i], sc end
			end
		end
	end
	return best
end
H.TreeAway = treeAway

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)

	-- 1. perched: Primal Spring onto a hero below
	if Cast.Ready(ctx, SPRING) then
		for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SPRING) + 100)) do
			if not L.Immune(v) and (sit ~= "retreat") then
				local hold = (L.Disabled(v) or L.Rooted(v)) and 1.75 or L.Est(ctx, "sprh", 1.0)
				return L.O(SPRING, "point", "spring", 0.8, { target = v, aim = "lead", hold = hold })
			end
		end
	end

	-- 2. running: a tree away from them (before the damage locks it), else Mischief when they lost sight
	if sit == "retreat" then
		local near = foes[1]
		if near ~= nil and Cast.Ready(ctx, TREE) and L.Dist(ctx, near) < 900 then
			local tree = treeAway(ctx, near.loc, 850)
			if tree ~= nil then return L.O(TREE, "tree", "tree escape", 0.88, { tree = tree }) end
		end
		if near ~= nil and L.Dist(ctx, near) < 700 and Cast.Ready(ctx, STRIKE) and not L.Disabled(near) then
			return L.O(STRIKE, "point", "strike chaser", 0.85, { target = near, aim = "lead", walk = false })
		end
		if Cast.Ready(ctx, MISCHIEF) and me.lastHitByHero > 1.0 and (near == nil or L.Dist(ctx, near) > 650) and L.Knows(ctx, "mischief", 0.45) then
			return L.O(MISCHIEF, "self", "mischief", 0.7)
		end
		return nil
	end

	-- 3. Wukong's Command: on a stunned or clumped group (two or more inside 300-750)
	if Cast.Ready(ctx, ULT) and sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local r1 = Cast.Val(ctx, ULT, "first_radius")
		local range = Cast.Val(ctx, ULT, "cast_range")
		if range <= 0 then range = 625 end
		local heroes = L.Foes(ctx, range + 500)
		local loc, n = Cast.BestAoE(ctx, heroes, (r1 > 0 and r1 or 300) + 150, range)
		local held = 0
		for _, v in ipairs(heroes) do if L.Disabled(v) or L.Rooted(v) then held = held + 1 end end
		if loc ~= nil and (n >= 2 or (held >= 1 and n >= 1 and F.odds > 0.55) or L.Sloppy(ctx, "ultone", 0.5, 8)) then
			return L.O(ULT, "point", "wukong " .. n .. " held " .. held, 0.8, { loc = loc })
		end
	end

	-- 4. Boundless Strike
	if Cast.Ready(ctx, STRIKE) and #foes > 0 then
		local range = Cast.Range(ctx, STRIKE)
		local w = Cast.Val(ctx, STRIKE, "strike_radius")
		if w <= 0 then w = 150 end
		local heroes = L.Foes(ctx, range + 100)
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			local loc, n = Cast.BestLine(ctx, heroes, w + 20, range)
			if loc ~= nil and n >= 2 then return L.O(STRIKE, "point", "strike line " .. n, 0.8, { loc = loc, clamp = true }) end
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Disabled(v) and L.Dist(ctx, v) <= range then
				-- in hitting range a strong MK hits instead and keeps the stun for when it is needed (a runner, a channel)
				local inReach = L.Dist(ctx, v) <= me.range + 100
				if not inReach or L.Kills(ctx, "sk" .. v.pid, strikeDmg(ctx, v), v, 0.5) or not L.Knows(ctx, "holdstun", 0.6) or L.Channeling(v) then
					return L.O(STRIKE, "point", "strike focus", 0.75, { target = v, aim = "lead", clamp = true })
				end
			end
		elseif sit == "lane" then
			for _, v in ipairs(heroes) do
				if L.Kills(ctx, "skl" .. v.pid, strikeDmg(ctx, v), v, 0.5) then
					return L.O(STRIKE, "point", "strike kill", 0.8, { target = v, aim = "lead", walk = false })
				end
			end
		end
	end
	return nil
end

-- Lane: Jingu wants four hits on the same hero; a core MK trades hard in lane.
function H.Lane(ctx, plan)
	if (ctx.pos or 1) <= 2 then
		plan.harass = math.max(plan.harass or 0, 0.55)
		plan.posture = "trade"
	end
	return plan
end
return H
