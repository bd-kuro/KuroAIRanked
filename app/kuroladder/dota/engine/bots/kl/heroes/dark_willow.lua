-- Dark Willow (heroes_a). Positions: 4, 5.
--
-- Bramble Maze (point 1000-1300: 8 brambles in a 500 ring that root 1-2.5 s whoever touches one): the zone and the catch.
--   Strong use: on a held hero (he wakes up inside it), on a clump that must walk through it; weak use: on a free hero
--   in open ground (he walks between the brambles).
-- Shadow Realm (no target, 5 s: untargetable, +600 attack range, the next attack deals 120-360 charged over 3 s): the
--   escape and the dodge of targeted spells, and a long-range nuke. Strong use: as a stun / nuke flies at her, out of a
--   dive, in a fight to stay safe while charging the shot; weak use: in lane for the poke with no mana left after.
-- Cursed Crown (unit 700: after 4 s stuns the target and everyone within 360 for 1.5-2.4 s): the delayed stun. Strong
--   use: on the hero in the middle of his team (several stunned), on the fight target early so the stun lands as
--   her team arrives; weak use: on a hero alone at the edge of nothing when a faster disable was needed.
-- Bedlam (ult, 5.5 s: the wisp circles her and attacks a unit in 300 for 70-150 every 0.25 s): on when heroes are next
--   to her; pairs with Shadow Realm.
-- Terrorize (ult, point 1200, 1 s cast: 2.8-3.2 s fear in 450-550): the teamfight and the save (fears the divers off an
--   ally). Strong use: two or more, or the heroes on a dying ally; weak use: on one hero.
-- Pixie Dust (innate): regen amp. Combos: Bramble on a crowned target; Terrorize then Bramble.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_dark_willow"

local MAZE, REALM, CROWN, BEDLAM, TERROR = "dark_willow_bramble_maze", "dark_willow_shadow_realm", "dark_willow_cursed_crown",
	"dark_willow_bedlam", "dark_willow_terrorize"
H.spells = { [MAZE] = { manual = true }, [REALM] = { manual = true }, [CROWN] = { manual = true }, [BEDLAM] = { manual = true },
	[TERROR] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

local function terrorR(ctx) local r = Cast.Val(ctx, TERROR, "destination_radius") return r > 0 and r or 450 end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	if #foes == 0 then return nil end

	-- 1. Shadow Realm out of a dive
	if Cast.Ready(ctx, REALM) and (sit == "retreat" or (sit == "fight" and me.hpPct < 0.45)) and me.lastHitByHero < 1.5 and #L.Foes(ctx, 800) > 0 then
		return L.O(REALM, "self", "shadow realm out", 0.88)
	end
	-- 2. Terrorize: the heroes on a dying ally, or two or more
	if Cast.Ready(ctx, TERROR) and (go or sit == "retreat" or sit == "defend") then
		local r = terrorR(ctx)
		local save = Fight.Save(ctx)
		if save ~= nil and save.loc ~= nil then
			local on = A.Hittable(ctx, 500, save.loc)
			if #on >= 1 and U.dist(me.loc, save.loc) < Cast.Range(ctx, TERROR) + 200 then
				local loc = Cast.BestAoE(ctx, on, r - 60, Cast.Range(ctx, TERROR))
				if loc ~= nil then return L.O(TERROR, "point", "terrorize save", 0.9, { loc = loc }) end
			end
		end
		local loc, n = A.Clump(ctx, r - 80, Cast.Range(ctx, TERROR))
		local need = 2
		if L.Sloppy(ctx, "terrorone", 0.6, 8) then need = 1 end
		if loc ~= nil and n >= need then return L.O(TERROR, "point", "terrorize " .. n, 0.85, { loc = loc }) end
	end
	-- 3. Cursed Crown: the hero among the most of his team; the fight target
	if Cast.Ready(ctx, CROWN) and (go or sit == "retreat" or (sit == "lane" and (F.killChance or 0) > 0.4)) then
		local range = Cast.Range(ctx, CROWN) + 100
		local best, bn
		for _, w in ipairs(A.Hittable(ctx, range)) do
			local n = #A.Hittable(ctx, 340, w.loc)
			if bn == nil or n > bn or (n == bn and w == v) then best, bn = w, n end
		end
		if best ~= nil then return L.O(CROWN, "target", "crown " .. bn, 0.78, { target = best.unit }) end
	end
	-- 4. Bramble Maze: a held / crowned / clumped target
	if Cast.Ready(ctx, MAZE) and (go or sit == "retreat") then
		local loc, n = A.Clump(ctx, 350, Cast.Range(ctx, MAZE))
		if loc ~= nil and n >= 2 then return L.O(MAZE, "point", "bramble clump", 0.75, { loc = loc }) end
		local w = v or L.Foes(ctx, 700)[1]
		if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < Cast.Range(ctx, MAZE) + 100 then
			if A.Held(w) or L.Sloppy(ctx, "bramblefree", 0.7, 6) then return L.O(MAZE, "point", "bramble", 0.72, { loc = w.loc }) end
		end
	end
	-- 5. Bedlam with heroes next to her
	if Cast.Ready(ctx, BEDLAM) and (go or sit == "retreat") and #A.Hittable(ctx, 380) > 0 then return L.O(BEDLAM, "self", "bedlam", 0.7) end
	-- 6. Shadow Realm as the long shot in a fight (charged while she is untargetable)
	if Cast.Ready(ctx, REALM) and go and v ~= nil and L.Dist(ctx, v) < me.range + 600 then return L.O(REALM, "self", "shadow realm shot", 0.6) end
	return nil
end

-- Shadow Realm (untargetable) as a targeted stun or big nuke flies at her
function H.Dodge(ctx, th)
	if th.kind ~= "tracking" or th.eta < 0.05 or not Cast.Ready(ctx, REALM) then return nil end
	if not L.ThreatBad(th, 250) or not L.Knows(ctx, "realmdodge", 0.35) then return nil end
	return L.O(REALM, "self", "shadow realm dodge", 0.95)
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.3)
	return plan
end
return H
