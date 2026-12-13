-- Tinker (heroes_c). Position: 2.
--
-- Laser (unit 600, 16-19 s cd): 75-300 pure damage and a 3-4.5 s blind (every attack misses). Strong use: the nuke on
--   the hero he can kill, and the blind on the right-clicker who is on him or on a team-mate; weak use: on a caster
--   (the blind does nothing) while the carry hits freely.
-- March of the Machines (point 300, 29-35 s cd): robots walk 1800 toward the point across a 900-wide front for 6 s,
--   13-40 damage each. Strong use: waves and camps (Tinker's farm), toward their wave when defending, the zone in a
--   choke; weak use: into the empty side of a wave.
-- Deploy Turrets (point 600, 18-24 s cd, 7.42): drops turrets that land for 40-160 and then fire missiles at enemies
--   in 650-800 for 4.5 s. Strong use: in the fight onto the heroes, on a wave; weak use: far from anything.
-- Warp Grenade (shard, unit 700): pushes the target away and slows. The peel on a diver.
-- Keen Teleport (no learn, 3 s channel, 50 s cd): teleports to an allied building. Used here only to go home when he is
--   low and nobody is near (GUESS: point = the fountain).
-- Rearm (ultimate, 1.25-2.75 s channel): refreshes his spells. Strong use: after the spells are spent, from a place
--   nobody can reach him in the channel (behind his team, in the trees), and between Marches while farming; weak use:
--   in the middle of their heroes (stunned in the channel), or while his spells are still up.
-- Eureka (innate passive): cooldown reduction from intelligence.
-- Combos: Laser -> Turrets -> Rearm -> Laser; March -> Rearm -> March on a wave or a camp.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_tinker"

local LASER, MARCH, TURRET, WARP, KEEN, REARM = "tinker_laser", "tinker_march_of_the_machines", "tinker_deploy_turrets",
	"tinker_warp_grenade", "tinker_keen_teleport", "tinker_rearm"
H.spells = { [LASER] = { manual = true }, [MARCH] = { manual = true }, [TURRET] = { manual = true }, [WARP] = { manual = true },
	[KEEN] = { manual = true }, [REARM] = { manual = true } }
H.items = { blink = { mode = "escape" }, bkb = { minHeroes = 3 } }

local function cdLeft(ctx, name)
	local ab = Cast.Handle(ctx, name)
	if ab == nil or ab:GetLevel() < 1 then return 0 end
	return ab:GetCooldownTimeRemaining()
end
local function manaOf(ctx, name)
	local ab = Cast.Handle(ctx, name)
	return ab ~= nil and ab:GetManaCost() or 0
end
-- is a place safe to channel Rearm (no enemy hero that reaches him in the channel)?
local function safeToChannel(ctx)
	local ch = Cast.Val(ctx, REARM, "channel_time")
	if ch <= 0 then local ab = Cast.Handle(ctx, REARM) ch = ab and ab:GetChannelTime() or 2 end
	for _, v in ipairs(L.Foes(ctx, 1500)) do
		local reach = math.max(v.range or 150, 550) + (v.ms or 300) * ch
		if L.Dist(ctx, v) < reach * 0.6 then return false end
	end
	return true
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- 0. Keen Teleport home: low, nobody near
	if Cast.Ready(ctx, KEEN) and (sit == "retreat" or sit == "heal") and me.hpPct < 0.4 and #L.Foes(ctx, 1300) == 0 and ctx.fountain ~= nil
		and L.Dist(ctx, ctx.fountain) > 5000 then
		return L.O(KEEN, "point", "keen home", 0.7, { loc = ctx.fountain })
	end

	-- 1. Warp Grenade (shard): the diver on him
	if Cast.Ready(ctx, WARP) and #foes > 0 then
		local near = foes[1]
		if L.Dist(ctx, near) < 400 and not L.Immune(near) and (sit == "retreat" or me.lastHitByHero < 1.5) then
			return L.O(WARP, "target", "warp diver", 0.88, { target = near.unit })
		end
	end

	-- 2. Laser: the kill, the blind on the right-clicker hitting him or a team-mate, the fight nuke
	if Cast.Ready(ctx, LASER) and #foes > 0 then
		local range = Cast.Range(ctx, LASER)
		for _, w in ipairs(L.Foes(ctx, range + 100)) do
			if L.Kills(ctx, "laserkill" .. w.pid, Cast.Damage(ctx, LASER, w), w, 0.5) then
				return L.O(LASER, "target", "laser kill", 0.92, { target = w.unit })
			end
		end
		if go or sit == "retreat" then
			-- the right-clicker on him or a team-mate: the hero with the most attack damage near them
			local smart = L.Knows(ctx, "laserblind", 0.4)
			local best, bv
			for _, w in ipairs(L.Foes(ctx, range + 50)) do
				local val = smart and ((w.dmg or 50) / math.max(0.3, w.aps or 1.6)) or (1e4 - L.Dist(ctx, w))
				if smart and L.Dist(ctx, w) > (w.range or 150) + 250 then
					local onAlly = false
					for _, a in ipairs(L.Allies(ctx, 1200)) do if U.dist(a.loc, w.loc) < (w.range or 150) + 150 then onAlly = true end end
					if not onAlly then val = val * 0.5 end
				end
				if bv == nil or val > bv then best, bv = w, val end
			end
			if best ~= nil then return L.O(LASER, "target", "laser", 0.8, { target = best.unit }) end
		end
		if sit == "lane" and me.manaPct > 0.7 and v ~= nil and L.Dist(ctx, v) <= range and ctx.danger < 0.7 then
			return L.O(LASER, "target", "laser harass", 0.45, { target = v.unit, walk = false })
		end
	end

	-- 3. March: waves and camps (farm), toward their wave when defending
	if Cast.Ready(ctx, MARCH) and (sit == "farm" or sit == "push" or sit == "defend" or sit == "lane") then
		local cr = L.CreepsAt(ctx, me.loc, 1000)
		local need = (sit == "lane") and 5 or 3
		if #cr >= need and me.manaPct > ((sit == "lane") and 0.6 or 0.3) and (sit ~= "lane" or ctx.pos ~= 2 or me.level >= 6) then
			local sx, sy, n = 0, 0, 0
			for _, u in ipairs(cr) do local p = u:GetLocation() sx, sy, n = sx + p.x, sy + p.y, n + 1 end
			local c = U.vec(sx / n, sy / n)
			return L.O(MARCH, "point", "march " .. n, 0.4, { loc = U.toward(me.loc, c, 250), walk = false })
		end
	end

	-- 4. Turrets: onto the heroes in the fight, waves
	if Cast.Ready(ctx, TURRET) then
		local range = Cast.Range(ctx, TURRET)
		if go and #foes > 0 then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, range + 300), 300, range)
			if loc ~= nil and n >= 1 then return L.O(TURRET, "point", "turrets " .. n, 0.7, { loc = loc }) end
		end
		if (sit == "push" or sit == "defend" or sit == "farm") and #foes == 0 and me.manaPct > 0.5 then
			local loc, n = Cast.BestAoE(ctx, L.CreepsAt(ctx, me.loc, range + 250), 300, range)
			if loc ~= nil and n >= 3 then return L.O(TURRET, "point", "turrets wave", 0.35, { loc = loc }) end
		end
	end

	-- 5. Rearm: spells spent, mana for the next round, and a place he can channel
	if Cast.Ready(ctx, REARM) then
		local spent = cdLeft(ctx, LASER) > 2 or cdLeft(ctx, TURRET) > 2
		local farmSpent = cdLeft(ctx, MARCH) > 2 and (sit == "farm" or sit == "push")
		local need = Cast.Handle(ctx, REARM):GetManaCost() + (farmSpent and manaOf(ctx, MARCH) or (manaOf(ctx, LASER) + manaOf(ctx, TURRET)))
		if (spent and (go or sit == "retreat") or farmSpent) and me.mana >= need then
			if safeToChannel(ctx) or L.Sloppy(ctx, "rearmopen", 0.6, 6) then
				return L.O(REARM, "self", farmSpent and "rearm farm" or "rearm", 0.75)
			end
		end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, MARCH) or ctx.me.manaPct < 0.3 or #group.units < 3 then return nil end
	return L.O(MARCH, "point", "march farm", 0.4, { loc = U.toward(ctx.me.loc, group.loc, 250), walk = false })
end

-- Lane: a ranged mid who harasses with right-clicks and keeps Laser for the kill.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
