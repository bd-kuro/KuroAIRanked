-- Troll Warlord (heroes_b). Positions: 1.
--
-- Switch Stance (innate toggle; GUESS: toggled on = melee): melee has a faster attack, armor and Berserker's Rage
--   (chance to root / maim); ranged has 500 range. Strong use: ranged to harass in lane and to kite, melee to fight on
--   top of a hero and to farm; weak use: stays ranged next to a hero he could root, or swaps back and forth.
-- Whirling Axes (ranged, unit 950): five axes in a fan, 60-120 magic and a slow. Strong use: lane harass, the slow on
--   a runner, the chase. Weak use: thrown at a hero standing still in melee range.
-- Whirling Axes (melee, no target, 450): axes spin around him, 75-210 magic and a 60% blind. Strong use: right-clickers
--   on top of him, waves and camps.
-- Fervor (passive): stacking attack speed on the same target. Berserker's Rage (passive, melee).
-- Battle Trance (ult): attack speed, lifesteal and move speed for 6.5 s. Strong use: once he is hitting the hero he
--   kills (or when the fight turns and he needs the lifesteal); weak use: with nobody in reach.
-- Combos: ranged Axes (slow) -> melee stance -> Trance -> hits; melee Axes blind against their carry.
-- Roles: pos 1 only: a farmer who takes fights with Trance.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_troll_warlord"

local AXR, AXM, FERVOR, RAGE, TRANCE, STANCE = "troll_warlord_whirling_axes_ranged", "troll_warlord_whirling_axes_melee",
	"troll_warlord_fervor", "troll_warlord_berserkers_rage", "troll_warlord_battle_trance", "troll_warlord_switch_stance"
H.spells = { [AXR] = { manual = true }, [AXM] = { manual = true }, [TRANCE] = { manual = true }, [STANCE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

function H.Melee(ctx) return L.ToggleOn(ctx, STANCE) end

local function stance(ctx, melee, why)
	local hm = L.Mem(ctx)
	if H.Melee(ctx) == melee or not Cast.Ready(ctx, STANCE) then return nil end
	if GameTime() - (hm.stanceAt or -99) < 2.0 then return nil end
	hm.stanceAt = GameTime()
	return L.O(STANCE, "toggle", (melee and "melee: " or "ranged: ") .. why, 0.6, { instant = true })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local axR = Cast.Val(ctx, AXM, "max_range")
	if axR <= 0 then axR = 450 end

	if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil then
			local d = L.Dist(ctx, v)
			-- 1. Battle Trance once he is hitting the kill (or needs the lifesteal)
			if Cast.Ready(ctx, TRANCE) and F.shouldFight then
				local inReach = d <= me.range + 150
				if (inReach and (L.HpPct(v) < 0.7 or me.hpPct < 0.5)) or L.Sloppy(ctx, "trancefar", 0.7, 8) then
					return L.O(TRANCE, "self", "battle trance", 0.85)
				end
			end
			-- 2. ranged Axes on the runner / at range
			if Cast.Ready(ctx, AXR) and not L.Immune(v) and d > 250 and d <= Cast.Range(ctx, AXR) - 50 then
				return L.O(AXR, "target", "axes slow", 0.75, { target = v })
			end
			-- 3. melee Axes: right-clickers on him
			if Cast.Ready(ctx, AXM) and #L.Foes(ctx, axR - 80) >= 1 then
				return L.O(AXM, "self", "axes blind", 0.7)
			end
			-- 4. stance: melee on top of the target, ranged when it is out of reach and faster
			if d <= 350 and L.Knows(ctx, "meleefight", 0.35) then
				local o = stance(ctx, true, "fight") if o ~= nil then return o end
			elseif d > 600 and (v.ms or 300) >= (me.ms or 300) then
				local o = stance(ctx, false, "reach") if o ~= nil then return o end
			end
		end
	end

	-- 5. lane: ranged stance, Axes harass with mana to spare
	if sit == "lane" then
		local o = stance(ctx, false, "lane")
		if o ~= nil then return o end
		if Cast.Ready(ctx, AXR) and me.manaPct > L.Est(ctx, "axlane", 0.6) then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, AXR) - 100)) do
				if not L.Immune(v) then return L.O(AXR, "target", "axes harass", 0.5, { target = v, walk = false }) end
			end
		end
	end
	-- 6. out: ranged Axes slow the chaser
	if sit == "retreat" and Cast.Ready(ctx, AXR) and me.lastHitByHero < 2 then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, AXR) - 50 then return L.O(AXR, "target", "axes chaser", 0.85, { target = v }) end
	end

	-- 7. farm: melee stance, melee Axes on the wave / camp
	if (sit == "farm" or sit == "push") and #foes == 0 then
		local o = stance(ctx, true, "farm")
		if o ~= nil and L.Knows(ctx, "meleefarm", 0.3) then return o end
		return H.Farm(ctx, nil)
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, AXM) or ctx.me.manaPct < 0.4 or #L.Foes(ctx, 1300) > 0 then return nil end
	local r = Cast.Val(ctx, AXM, "max_range")
	if r <= 0 then r = 450 end
	local n = L.CountAt(ctx.creeps.enemy, ctx.me.loc, r - 100) + L.CountAt(ctx.creeps.neutral or {}, ctx.me.loc, r - 100)
	if n >= 3 then return L.O(AXM, "self", "axes farm " .. n, 0.35) end
	return nil
end

-- Lane: a ranged-stance laner who can trade.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
