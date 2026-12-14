-- Nature's Prophet (heroes_a; furion). Positions: 1, 3, 4.
--
-- Sprout (unit 625-850, enemy or ally: a ring of trees for 2.5-4 s; on an enemy it also roots and damages in 275 by the
--   7.42 values): the trap on the runner / the target his team can reach, the vision in a fight. Also the escape: a
--   ring on himself blocks melee chasers. Strong use: on a hero his team is next to, on the runner before he reaches
--   the trees; weak use: on a hero none of his team can reach (the enemy cuts out or waits).
-- Teleportation (global point, 3 s cast): the reason to pick him. Strong use: to the far lane / camp he farms, onto a
--   fight his team is losing a hero in (behind his team, not into them), to the base out of a lost spot when nobody
--   is on him. Weak use: into the middle of their team, or never (walking across the map).
-- Force of Nature (point 750: turns trees in 150-375 into 2-5 treants for 50 s): the push and the farm, extra bodies in
--   a fight. Needs trees: cast where the most trees stand.
-- Wrath of Nature (ult, unit, global: bounces between up to 16 enemies, more damage each bounce): the kill on a low
--   hero the team sees, the teamfight damage from anywhere. Weak use: on a full-hp hero alone.
-- Spirit of the Forest (innate): damage from trees around him.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local World = require(GetScriptDirectory() .. "/kl/world")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_furion"

local SPROUT, TP, FORCE, WRATH, GSPROUT, FEY = "furion_sprout", "furion_teleportation", "furion_force_of_nature", "furion_wrath_of_nature",
	"furion_greater_sprout", "furion_summon_fey"
H.spells = { [SPROUT] = { manual = true }, [TP] = { manual = true }, [FORCE] = { manual = true }, [WRATH] = { manual = true },
	[GSPROUT] = { manual = true }, [FEY] = { manual = true }, furion_curse_of_the_forest = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

-- the best place for Force of Nature: the tree spot with the most trees in its radius (loc, count)
function H.TreeSpot(ctx)
	local r = Cast.Val(ctx, FORCE, "area_of_effect")
	if r <= 0 then r = 150 end
	local range = Cast.Range(ctx, FORCE)
	local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, range + r)
	if not ok or type(trees) ~= "table" or #trees == 0 then return nil, 0 end
	local pts = {}
	for i = 1, math.min(#trees, 30) do
		local p = GetTreeLocation(trees[i])
		if p ~= nil then pts[#pts + 1] = p end
	end
	local best, bn
	for _, p in ipairs(pts) do
		if U.dist(ctx.me.loc, p) <= range + 50 then
			local n = 0
			for _, q in ipairs(pts) do if U.dist(p, q) <= r then n = n + 1 end end
			if bn == nil or n > bn then best, bn = p, n end
		end
	end
	local maxT = Cast.Val(ctx, FORCE, "max_treants")
	if maxT > 0 and bn ~= nil then bn = math.min(bn, maxT) end
	return best, bn or 0
end

-- where a teleport should land for the running intent (far goal), or for an ally in trouble across the map
local function tpGoal(ctx, sit)
	local me = ctx.me
	local goal, kind = L.Goal(ctx)
	if goal ~= nil and U.dist(me.loc, goal) > U.knob("kl_np_tp_min", 4500) then
		if L.DangerAt(ctx, goal) < 0.6 then return U.toward(goal, ctx.base or goal, 300), "tp to " .. (kind or "goal") end
	end
	-- an ally across the map being hit (the team blackboard is our own side: allowed)
	if (sit == "farm" or sit == "push" or sit == "idle" or sit == "travel") and me.hpPct > 0.55 and me.manaPct > 0.3 and ctx.W.allies ~= nil then
		for _, a in pairs(ctx.W.allies) do
			if a.alive and a.needHelp and a.loc ~= nil and a.pid ~= ctx.pid and U.dist(me.loc, a.loc) > 4500 and L.Knows(ctx, "tphelp", 0.3) then
				return U.toward(a.loc, ctx.base or a.loc, 450), "tp to help"
			end
		end
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)

	-- 1. Wrath of Nature: a kill on any hero the bot sees, or a fight with two or more
	if Cast.Ready(ctx, WRATH) then
		local dmg = Cast.Val(ctx, WRATH, "damage")
		local live = {}
		for _, w in ipairs(World.Enemies(ctx)) do
			if w.live and w.unit ~= nil and w.loc ~= nil and not L.Immune(w) then live[#live + 1] = w end
		end
		for _, w in ipairs(live) do
			if L.Kills(ctx, "wrath" .. w.pid, Cast.Resist(w, dmg, "magical"), w, 0.8) then return L.O(WRATH, "target", "wrath kill", 0.88, { target = w.unit }) end
		end
		if go and #live >= 2 then return L.O(WRATH, "target", "wrath fight " .. #live, 0.8, { target = (v or live[1]).unit }) end
		if go and v ~= nil and L.Sloppy(ctx, "wrathone", 0.6, 8) then return L.O(WRATH, "target", "wrath one", 0.7, { target = v.unit }) end
	end

	-- 2. retreat: Sprout on himself against melee chasers; teleport home when nobody is on him
	if sit == "retreat" then
		local c = L.Foes(ctx, 450)[1]
		if c ~= nil and c.melee and Cast.Ready(ctx, SPROUT) then return L.O(SPROUT, "target", "sprout self", 0.88, { target = ctx.bot }) end
		if Cast.Ready(ctx, TP) and #L.Foes(ctx, 1100) == 0 and me.hpPct < 0.5 and ctx.fountain ~= nil and L.Knows(ctx, "tphome", 0.25) then
			return L.O(TP, "point", "tp home", 0.8, { loc = ctx.fountain })
		end
	end

	-- 3. Sprout: the trap on the runner / fight target his team can reach
	if Cast.Ready(ctx, SPROUT) and (go or sit == "lane") and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < Cast.Range(ctx, SPROUT) + 100 then
		local reach = #L.Allies(ctx, 700, v.loc) > 0 or L.Dist(ctx, v) < me.range + 100
		if L.Sloppy(ctx, "sproutalone", 0.6, 6) then reach = true end
		local runner = A.Fleeing(v, me.loc) or L.HpPct(v) < 0.5
		if reach and (runner or (F.killChance or 0) > 0.4) and (sit ~= "lane" or (F.killChance or 0) > 0.5) then
			return L.O(SPROUT, "target", "sprout trap", 0.8, { target = v.unit })
		end
	end

	-- 4. Force of Nature: bodies in a fight / push, with trees there
	if Cast.Ready(ctx, FORCE) and (go or sit == "push" or sit == "defend") then
		local loc, n = H.TreeSpot(ctx)
		if loc ~= nil and n >= 2 then return L.O(FORCE, "point", "treants " .. n, 0.55, { loc = loc }) end
	end

	-- 5. Teleportation: to the far goal / an ally in need; never in a fight or lane
	if Cast.Ready(ctx, TP) and #foes == 0 and sit ~= "fight" and sit ~= "lane" and sit ~= "retreat" then
		local to, why = tpGoal(ctx, sit)
		if to ~= nil then return L.O(TP, "point", why, 0.6, { loc = to }) end
	end
	return nil
end

-- farm / push with no hero in sight: treants on the wave or camp when trees are there and mana is spare
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, FORCE) or ctx.me.manaPct < 0.5 then return nil end
	local loc, n = H.TreeSpot(ctx)
	if loc ~= nil and n >= 2 and (group.hp or 0) > 1200 and L.Knows(ctx, "treantfarm", 0.3) then return L.O(FORCE, "point", "treants farm " .. n, 0.35, { loc = loc }) end
	return nil
end
return H
