-- Sniper (heroes1; grew out of core's reference module). Positions: 2 (ranked), 1.
--
-- Shrapnel (point 1800, 3 charges, lands after 1.2 s, 10 s field, slow, damage every second, reveals): the zone in a
--   fight (on the clump, a little ahead of where the focus walks), the escape route of a fleeing hero, wave clears
--   when the lane is pushed in and the charges are full. A strong Sniper keeps one charge for the fight; a weak one
--   spends all three on creeps.
-- Headshot (passive) and Keen Scope (innate: more damage the further the target is) make range everything: Sniper
--   stands at the edge of his range behind his team.
-- Take Aim (no target, 3 s: +75..300 range, 100% Headshot, but slows Sniper 65% and narrows his vision): the shot
--   that finishes or holds a hero that is just out of reach, sieging; never with a melee enemy close.
-- Concussive Grenade (shard, point 600, 375 radius, knocks back both sides, 200 damage, 50% slow): the escape
--   from a melee hero on him (dropped between them so both are pushed apart).
-- Assassinate (unit 3000, 2 s aim, 300/400/500 + attack): finishes a hero that got away; only when nobody can reach
--   Sniper during the aim. Refreshed on a kill.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_sniper"

local SHRAP, AIM, GREN, ASS = "sniper_shrapnel", "sniper_take_aim", "sniper_concussive_grenade", "sniper_assassinate"
H.spells = {
	[SHRAP] = { manual = true }, [AIM] = { manual = true }, [GREN] = { manual = true }, [ASS] = { manual = true },
}
H.items = { item_hurricane_pike = { mode = "escape" }, blink = { mode = "escape" } }

local function charges(ctx)
	local ab = Cast.Handle(ctx, SHRAP)
	if ab == nil then return 0 end
	local ok, c = pcall(ab.GetCurrentCharges, ab)
	return (ok and type(c) == "number") and c or 1
end

-- Assassinate's damage on v. GUESS: the 7.42 tooltip says "Sniper's attack damage" plus bonus at range; the file
-- has damage 300/400/500 and attack_factor_tooltip 100: read as the flat damage plus one attack.
local function assDmg(ctx, v)
	local raw = Cast.Val(ctx, ASS, "damage") + ctx.me.dmg
	return Cast.Resist(v, raw, "magical")
end
H.AssDmg = assDmg

local function meleeOnMe(ctx, r)
	for _, v in ipairs(L.Foes(ctx, r)) do if v.melee then return v end end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1900)

	-- 1. Concussive Grenade off a melee hero on Sniper (both pushed apart), in a fight or running
	if Cast.Ready(ctx, GREN) and (sit == "retreat" or sit == "fight" or sit == "lane") then
		local v = meleeOnMe(ctx, 330)
		if v ~= nil and (sit ~= "fight" or me.hpPct < 0.6 or me.lastHitByHero < 1) and L.Knows(ctx, "grenade", 0.3) then
			local mid = U.toward(me.loc, v.loc, L.Dist(ctx, v) / 2)
			return L.O(GREN, "point", "grenade off " .. (v.name or "?"), 0.88, { loc = mid, walk = false })
		end
	end

	-- 2. Assassinate: a hero out of reach that it kills, nobody near Sniper for the aim
	if Cast.Ready(ctx, ASS) and sit ~= "retreat" then
		local safe = #L.Foes(ctx, 900) == 0 or (#L.Foes(ctx, 600) == 0 and (F.threatToMe or 0) < 40)
		if safe or L.Sloppy(ctx, "assunsafe", 0.6, 5) then
			for _, v in ipairs(foes) do
				if not L.Immune(v) and Cast.InRange(ctx, ASS, v, 0) and L.Dist(ctx, v) > me.range + 120
					and L.Kills(ctx, "as" .. v.pid, assDmg(ctx, v), v, 2.3) then
					return L.O(ASS, "target", "assassinate finish", 0.82, { target = v.unit, walk = false })
				end
			end
		end
		-- a channel far away gets the ministun
		for _, v in ipairs(foes) do
			if L.Channeling(v) and Cast.InRange(ctx, ASS, v, 0) and L.Dist(ctx, v) > me.range + 200 and safe and L.Knows(ctx, "asschan", 0.55) then
				return L.O(ASS, "target", "assassinate channel", 0.8, { target = v.unit, walk = false })
			end
		end
	end

	-- 3. Shrapnel
	if Cast.Ready(ctx, SHRAP) then
		local c = charges(ctx)
		local keep = L.Knows(ctx, "keepcharge", 0.45) and 1 or 0
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #foes > 0 then
			local r = Cast.Radius(ctx, SHRAP)
			local heroes = L.Foes(ctx, Cast.Range(ctx, SHRAP) + r)
			local loc, n = Cast.BestAoE(ctx, heroes, r - 60, Cast.Range(ctx, SHRAP))
			local v = F.target
			if n < 2 and v ~= nil and v.unit ~= nil then
				-- one target: a strong Sniper puts it where the hero walks to (the field stays 10 s)
				return L.O(SHRAP, "point", "shrapnel focus", 0.7, { target = v, aim = "lead" })
			end
			if loc ~= nil then return L.O(SHRAP, "point", "shrapnel " .. n, 0.72, { loc = loc, aim = "aoe" }) end
		elseif sit == "retreat" then
			local v = foes[1]
			if v ~= nil and L.Dist(ctx, v) < 800 and c > 0 then
				return L.O(SHRAP, "point", "shrapnel chaser", 0.8, { loc = U.toward(v.loc, me.loc, 150), walk = false })
			end
		elseif sit == "lane" and c > keep + 1 and me.manaPct > 0.45 then
			-- a hero standing in his creeps: both take it
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SHRAP))) do
				if L.CountAt(ctx.creeps.enemy, v.loc, 350) >= 2 and L.Knows(ctx, "shrapharass", 0.3) then
					return L.O(SHRAP, "point", "shrapnel harass", 0.5, { target = v, aim = "lead", walk = false })
				end
			end
		elseif (sit == "push" or sit == "farm") and #foes == 0 and me.manaPct > 0.4 then
			local spend = L.Sloppy(ctx, "shrapfarm", 0.7, 20) and 0 or keep
			if c > spend + (ctx.pos == 1 and 1 or 0) then
				local units = Cast.Units(ctx, "enemy_creeps", Cast.Range(ctx, SHRAP))
				local loc, n = Cast.BestAoE(ctx, units, Cast.Radius(ctx, SHRAP) - 50, Cast.Range(ctx, SHRAP))
				if loc ~= nil and n >= 4 then return L.O(SHRAP, "point", "shrapnel wave " .. n, 0.4, { loc = loc }) end
			end
		end
	end

	-- 4. Take Aim: the hero just out of reach, nobody to punish the slow
	if Cast.Ready(ctx, AIM) and (sit == "fight" or sit == "push" or sit == "lane") then
		local bonus = Cast.Val(ctx, AIM, "active_attack_range_bonus")
		local reach = me.range + me.hull + 24
		if meleeOnMe(ctx, 700) == nil and L.Knows(ctx, "takeaim", 0.3) then
			for _, v in ipairs(foes) do
				local d = L.Dist(ctx, v)
				if d > reach and d < reach + bonus - 30 and (sit == "fight" or L.HpPct(v) < 0.35) then
					return L.O(AIM, "self", "take aim " .. math.floor(d), 0.55)
				end
			end
		end
	end
	return nil
end

-- Lane: 550 range and more with the passive: free hits on melee heroes, Sniper stands at the back of the wave.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.55)
	plan.standOff = (plan.standOff or 0) + 40
	return plan
end
return H
