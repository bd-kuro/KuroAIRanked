-- Enchantress (heroes_c). Position: 4 / 5 (also 1).
--
-- Impetus (attack modifier, 575): pure damage of 5-20% of the distance between her and the target (up to 1750).
--   Strong use: every hit at a hero in trades and fights (from max range: more damage, and she kites); weak use:
--   left off (no autocast) or spent on creeps.
-- Enchant (unit 500-800, 12-30 s cd): on a creep, she takes it for 45-120 s (a neutral up to level 4-6, not an
--   ancient); on a hero, a 30-60% slow for 3.5-5 s. Strong use: a big neutral (wolf, centaur, satyr) kept at all
--   times for the early jungle and its spells; the slow on the runner and on the diver on her; weak use: forgets to
--   take a creep, or slows a hero she is not chasing or running from.
-- Nature's Attendants (no target, 35 s cd): wisps heal her and allies in 275 for 7-13 s. Strong use: when the trade
--   or the fight has cost her (or a team-mate next to her), never at full hp; weak use: at full hp.
-- Bunny Hop (shard): a hop that shoots up to two targets. Out of melee range of a diver.
-- Little Friends (scepter, unit 750): creeps near the target attack it; she roots it. On a hero with creeps around.
-- Untouchable (ultimate, passive): attackers are slowed a lot.
-- Rabble-Rouser (innate passive).
-- The dominated creep is a unit of hers; the engine casts Enchant, the creep follows whatever unit control the game
-- gives it (its own spells are not cast here).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_enchantress"

local IMPETUS, ENCHANT, NATURE, HOP, FRIENDS, UNTOUCH = "enchantress_impetus", "enchantress_enchant", "enchantress_natures_attendants",
	"enchantress_bunny_hop", "enchantress_little_friends", "enchantress_untouchable"
H.spells = { [IMPETUS] = { manual = true }, [ENCHANT] = { manual = true }, [NATURE] = { manual = true }, [HOP] = { manual = true },
	[FRIENDS] = { manual = true } }
H.items = { item_force_staff = { mode = "escape" }, item_hurricane_pike = { mode = "escape" } }

local function ancient(c)
	local ok, a = pcall(c.IsAncientCreep, c)
	return ok and a == true
end
local function creepHp(c)
	local ok, hp = pcall(c.GetMaxHealth, c)
	return (ok and type(hp) == "number") and hp or 0
end
-- does she still have a dominated creep (as she remembers)?
local function hasCreep(ctx)
	local m = L.Mem(ctx)
	local dur = Cast.Val(ctx, ENCHANT, "dominate_duration")
	if dur <= 0 then dur = 45 end
	return m.domAt ~= nil and GameTime() - m.domAt < dur
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end

	-- the creep she took (the core records the cast)
	local cast, at = L.CastSince(ctx, ENCHANT, (hm.encSeen or -1) + 0.01)
	if cast then
		hm.encSeen = at
		if hm.encCreep then hm.domAt = at end
	end

	-- 1. Bunny Hop (shard): a diver on her
	if Cast.Ready(ctx, HOP) and #foes > 0 and L.Dist(ctx, foes[1]) < 300 and (sit == "retreat" or me.lastHitByHero < 1.5) then
		return L.O(HOP, "self", "hop", 0.85)
	end

	-- 2. Nature's Attendants: hurt her (or a team-mate next to her); a weak one at full hp
	if Cast.Ready(ctx, NATURE) then
		local hurt = me.hpPct < L.Est(ctx, "naturehp", 0.55)
		for _, a in ipairs(L.Allies(ctx, 250)) do if a.hpPct < 0.45 then hurt = true end end
		if hurt and (#foes > 0 or me.hpPct < 0.4) then return L.O(NATURE, "self", "attendants", 0.8) end
		if go and me.hpPct > 0.9 and L.Sloppy(ctx, "naturefull", 0.5, 10) then return L.O(NATURE, "self", "attendants full", 0.5) end
	end

	-- 3. Enchant on heroes: the runner she chases, the diver on her
	if Cast.Ready(ctx, ENCHANT) and #foes > 0 then
		local range = Cast.Range(ctx, ENCHANT)
		if sit == "retreat" and L.Dist(ctx, foes[1]) < range and not L.Immune(foes[1]) then
			hm.encCreep = false
			return L.O(ENCHANT, "target", "enchant chaser", 0.82, { target = foes[1].unit })
		end
		if go and v ~= nil and L.Dist(ctx, v) <= range and (L.HpPct(v) < 0.5 or L.Dist(ctx, v) > me.range) and not L.Immune(v) then
			hm.encCreep = false
			return L.O(ENCHANT, "target", "enchant slow", 0.7, { target = v.unit })
		end
	end

	-- 4. Little Friends (scepter): a hero with creeps around him
	if Cast.Ready(ctx, FRIENDS) and go and v ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, FRIENDS) then
		if #L.CreepsAt(ctx, v.loc, 700) >= 2 then return L.O(FRIENDS, "target", "little friends", 0.65, { target = v.unit }) end
	end

	-- 5. Impetus: every hit at a hero
	if Cast.Ready(ctx, IMPETUS) and v ~= nil and not L.Immune(v) then
		if go and not L.Sloppy(ctx, "impetusforget", 0.6, 6) then
			return L.O(IMPETUS, "target", "impetus", 0.6, { target = v.unit, attack = true })
		end
		if sit == "lane" and me.manaPct > 0.45 and L.Dist(ctx, v) <= me.range + 60 and ctx.danger < 0.9 then
			return L.O(IMPETUS, "target", "impetus harass", 0.45, { target = v.unit, attack = true, walk = false })
		end
	end

	-- 6. Enchant a creep: the biggest neutral she can take, when she has none
	if Cast.Ready(ctx, ENCHANT) and not hasCreep(ctx) and #foes == 0 and not L.Sloppy(ctx, "enchantforget", 0.6, 30)
		and (sit == "farm" or sit == "lane" or sit == "idle" or sit == "travel" or sit == "push") then
		local best, bh
		for _, c in ipairs(ctx.creeps.neutral) do
			if U.valid(c) and not ancient(c) and U.dist(c:GetLocation(), me.loc) <= 1000 then
				local h = creepHp(c)
				if bh == nil or h > bh then best, bh = c, h end
			end
		end
		if best ~= nil then
			hm.encCreep = true
			return L.O(ENCHANT, "target", "enchant creep", 0.45, { target = best })
		end
	end
	return nil
end

-- Lane: a ranged harasser (Impetus from max range).
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.5)
	return plan
end
return H
