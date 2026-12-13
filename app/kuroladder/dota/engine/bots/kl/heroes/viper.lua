-- Viper (heroes_fix; was core's reference module: Poison Attack harass and the trade lane plan are kept).
-- Positions: 2 (mid), 3 (offlane), sometimes 1. A lane bully: ranged, slows, armour-free damage over time.
--
-- Poison Attack (unit 600, attack modifier, 20 mana, stacking slow + magic damage per second, 4 s): the harass. Strong
--   use: every hit on the enemy hero in lane while the mana lasts, always on the focus in a fight (the stacking slow is
--   what keeps a runner in reach); weak use: plain right-clicks on the hero (forgets the modifier) or the modifier on
--   creeps for nothing.
-- Nethertoxin (point 900, 400 radius, 14 s): damage that grows with missing hp and Break on everyone in it. Strong
--   use: under the enemy hero standing in his wave (harass and the creeps together), on two heroes in a fight, to clear
--   a wave or a camp with spare mana; weak use: on an empty spot or a single full-hp creep wave at low mana.
-- Corrosive Skin (passive), Predator (innate: more damage on low-hp targets).
-- Nose Dive (scepter, point 700): dives onto a spot and hits around it. Strong use: closing on a runner the slows do
--   not keep in reach; out of a fight toward safety. Weak use: diving into their team.
-- Viper Strike (ultimate, unit 750, 30-50 s): a big slow and damage over time. Strong use: on the focus in a fight (a
--   core, or the kill), on a chaser who would catch a team-mate or Viper; weak use: on a support at full hp for
--   nothing, or held so long that the fight is over.
-- Combo: Viper Strike -> Poison Attack hits on the slowed hero -> Nethertoxin under him (Break turns off his
--   passives). The rules below give it in that order frame by frame.
-- Roles: as pos 2 / 3 the lane plan is "trade" (harass first); as pos 1 Nethertoxin clears more (farm) and the
--   harass mana bar is higher; the build is builds_data's for the position.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_viper"

local POISON, TOXIN, STRIKE, DIVE = "viper_poison_attack", "viper_nethertoxin", "viper_viper_strike", "viper_nose_dive"
H.spells = { [POISON] = { manual = true }, [TOXIN] = { manual = true }, [STRIKE] = { manual = true }, [DIVE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function toxinR(ctx)
	local r = Cast.Radius(ctx, TOXIN)
	if r <= 0 then r = 400 end
	return r
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live or v.loc == nil) then v = nil end
	local go = (sit == "fight" or sit == "gank") and (F.shouldFight or F.targetWhy == "kill")

	-- 1. Viper Strike: a chaser on Viper / a team-mate, the focus in a won fight (a weak one: whoever is first)
	if Cast.Ready(ctx, STRIKE) and #foes > 0 then
		local range = Cast.Range(ctx, STRIKE) + 50
		if sit == "retreat" and L.Dist(ctx, foes[1]) < 450 and not L.Immune(foes[1]) and me.hpPct < 0.5 then
			return L.O(STRIKE, "target", "strike chaser", 0.88, { target = foes[1].unit, walk = false })
		end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range + 200 then
			local worth = F.targetWhy == "kill" or (L.PosOf(v, ctx) or 3) <= 3 or L.HpPct(v) < 0.6 or F.them.n >= 2
			if worth or L.Sloppy(ctx, "vipstrikeany", 0.6, 8) then return L.O(STRIKE, "target", "viper strike", 0.8, { target = v.unit }) end
		end
	end

	-- 2. Nose Dive (scepter): onto a runner out of reach, or toward safety
	if Cast.Ready(ctx, DIVE) then
		local range = Cast.Range(ctx, DIVE)
		if go and v ~= nil and L.Dist(ctx, v) > me.range + 150 and L.Dist(ctx, v) < range + 100 and #L.Foes(ctx, 700, v.loc) <= 1 then
			return L.O(DIVE, "point", "dive chase", 0.75, { loc = v.loc, clamp = true })
		end
		if sit == "retreat" and #foes > 0 and L.Dist(ctx, foes[1]) < 500 and ctx.safe ~= nil then
			return L.O(DIVE, "point", "dive out", 0.85, { loc = U.toward(me.loc, ctx.safe, range), clamp = true, walk = false })
		end
	end

	-- 3. Nethertoxin: two heroes / the focus in a fight, the hero in his wave in lane, the kill
	if Cast.Ready(ctx, TOXIN) then
		local range, r = Cast.Range(ctx, TOXIN), toxinR(ctx)
		local inRange = L.Foes(ctx, range + r - 50)
		if #inRange > 0 then
			local loc, n = Cast.BestAoE(ctx, inRange, r - 40, range)
			if loc ~= nil and n >= 1 then
				if go and (n >= 2 or v ~= nil) then return L.O(TOXIN, "point", "toxin " .. n, 0.65, { loc = loc }) end
				if sit == "lane" and ctx.danger < 0.85 then
					local creeps = #L.CreepsAt(ctx, loc, r)
					local mana = (ctx.pos == 1) and 0.7 or 0.55
					if me.manaPct > L.Est(ctx, "vtmana", mana) and (creeps >= 2 or L.HpPct(inRange[1]) < 0.5) then
						return L.O(TOXIN, "point", "toxin harass", 0.5, { loc = loc, walk = false })
					end
				end
			end
		end
		-- clear: a wave or a camp with no hero about
		if (sit == "farm" or sit == "push") and #foes == 0 and me.manaPct > ((ctx.pos == 1) and 0.4 or 0.55) then
			local units = L.CreepsAt(ctx, me.loc, range + r)
			if #units >= 3 then
				local loc, n = Cast.BestAoE(ctx, units, r - 40, range)
				if loc ~= nil and n >= 3 then return L.O(TOXIN, "point", "toxin clear " .. n, 0.4, { loc = loc }) end
			end
		end
	end

	-- 4. Poison Attack: on the hero the bot is hitting (harass in lane with mana to spare, always in a fight)
	if Cast.Ready(ctx, POISON) and v ~= nil and not v.immune then
		local inReach = L.Dist(ctx, v) <= me.range + me.hull + 24
		if go then
			return L.O(POISON, "target", "poison", 0.55, { target = v.unit, attack = true })
		end
		if sit == "lane" and inReach and me.manaPct > L.Est(ctx, "vpmana", (ctx.pos == 1) and 0.6 or 0.5) and ctx.danger < 0.8
			and L.Knows(ctx, "vipharass", 0.2) then
			return L.O(POISON, "target", "poison harass", 0.45, { target = v.unit, walk = false, attack = true })
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.6)
	plan.posture = "trade"
	return plan
end
return H
