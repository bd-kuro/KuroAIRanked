-- Techies (heroes2). Position: 4 / 5.
--
-- Sticky Bomb (point 1000, 7-16 s cd): a bomb that latches onto the nearest enemy in 300 and explodes after 1.5 s
--   (95-320 in 350, slows). Strong use: on the hero standing still / held, lane harass with the creeps away from it, the
--   finish; weak use: thrown into creeps (it latches onto the wrong unit).
-- Reactive Tazer (ally unit 600, 14-26 s cd): speed for 6 s; attackers are disarmed 2.25-3 s; it explodes at the end.
--   Strong use: on himself or a team-mate a right-clicker is hitting, to run; weak use: with nobody hitting.
-- Blast Off! (point 1000, 1 s cast point, 25-40 s cd): he leaps to the point, 200-500 damage and a 0.8-1.4 s stun in
--   400 where he lands (costs some of his hp). Strong use: onto two or more, or onto a held / low target, the escape
--   over a cliff; weak use: onto one healthy hero in their team.
-- Proximity Mines (ultimate, point 450): mines that explode near enemies (400-700). Strong use: on the path the chasers
--   take as he runs, under a fight their heroes stand in, on a lane in front of a tower being pushed; weak use: planted
--   where nobody walks.
-- Mutually Assured Destruction (innate passive).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_techies"

local BOMB, TAZER, BLAST, MINES = "techies_sticky_bomb", "techies_reactive_tazer", "techies_suicide", "techies_land_mines"
H.spells = { [BOMB] = { manual = true }, [TAZER] = { manual = true }, [BLAST] = { manual = true }, [MINES] = { manual = true },
	techies_reactive_tazer_stop = { manual = true }, techies_focused_detonate = { manual = true } }
H.items = { item_force_staff = { mode = "save" }, item_glimmer_cape = { mode = "save" } }

local function blastR(ctx)
	local r = Cast.Val(ctx, BLAST, "radius")
	return r > 0 and r or 400
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	if #foes == 0 then return nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Reactive Tazer: a right-clicker on him or a team-mate
	if Cast.Ready(ctx, TAZER) then
		if me.lastHitByHero < 1 and #L.Foes(ctx, 400) > 0 then return L.O(TAZER, "target", "tazer self", 0.85, { target = ctx.bot, instant = true }) end
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, TAZER) + 100)) do
			local ok, ago = pcall(a.unit.TimeSinceDamagedByAnyHero, a.unit)
			if ok and type(ago) == "number" and ago < 1 and #L.Foes(ctx, 350, a.loc) > 0 then return L.O(TAZER, "target", "tazer ally", 0.8, { target = a.unit }) end
		end
	end

	-- 2. Proximity Mines on the chasers' path as he runs
	if Cast.Ready(ctx, MINES) and sit == "retreat" and L.Dist(ctx, foes[1]) < 900 then
		return L.O(MINES, "point", "mines behind", 0.8, { loc = U.toward(me.loc, foes[1].loc, 200), walk = false })
	end

	-- 3. Blast Off: onto two or more, or a held / low target
	if Cast.Ready(ctx, BLAST) and go then
		local range = Cast.Range(ctx, BLAST)
		local r = blastR(ctx) - 40
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + r), r, range)
		local ok = loc ~= nil and n >= 2
		if not ok and v ~= nil and L.Dist(ctx, v) < range then
			local dmg = Cast.Resist(v, Cast.Val(ctx, BLAST, "damage"), "magical")
			if L.Disabled(v) or L.Kills(ctx, "boff" .. v.pid, dmg + 150, v, 1.2) or L.Sloppy(ctx, "blastone", 0.6, 8) then
				ok, loc, n = true, Cast.Lead(ctx, v, 0, Cast.CastPoint(ctx, BLAST)) or v.loc, 1
			end
		end
		if ok and me.hpPct > 0.35 then return L.O(BLAST, "point", "blast off " .. n, 0.85, { loc = loc }) end
	end

	-- 4. Sticky Bomb: the target with no creep nearer the landing spot (it latches onto the nearest)
	if Cast.Ready(ctx, BOMB) then
		local range = Cast.Range(ctx, BOMB) + 100
		local r = Cast.Radius(ctx, BOMB)
		if r <= 0 then r = 300 end
		local function clear(w)
			if L.Sloppy(ctx, "bombcreep", 0.7, 6) then return true end
			local at = w.loc
			local creeps = L.CountAt(ctx.creeps.enemy, at, 200) + L.CountAt(ctx.creeps.neutral or {}, at, 200)
			return creeps == 0
		end
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) and clear(w) and L.Kills(ctx, "sb" .. w.pid, Cast.Resist(w, Cast.Val(ctx, BOMB, "damage"), "magical"), w, 1.6) then
				return L.O(BOMB, "point", "bomb kill", 0.85, { loc = w.loc })
			end
		end
		if v ~= nil and L.Dist(ctx, v) < range and not L.Immune(v) and clear(v) then
			if go then return L.O(BOMB, "point", "sticky bomb", 0.7, { loc = Cast.Lead(ctx, v, 500, 0.1) or v.loc }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "bombmana", 0.55) and ctx.danger < 0.85 then
				return L.O(BOMB, "point", "bomb harass", 0.5, { loc = v.loc, walk = false })
			end
		end
	end

	-- 5. Mines under a fight their heroes stand in (he is not on top of it)
	if Cast.Ready(ctx, MINES) and go and v ~= nil and L.Dist(ctx, v) < Cast.Range(ctx, MINES) + 150 and #L.Foes(ctx, 250) == 0 then
		return L.O(MINES, "point", "mines fight", 0.6, { loc = v.loc })
	end
	return nil
end
return H
