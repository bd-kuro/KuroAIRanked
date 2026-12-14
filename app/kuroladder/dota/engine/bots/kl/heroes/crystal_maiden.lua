-- Crystal Maiden (heroes1). Positions: 5, 4.
--
-- Crystal Nova (point 700, 425 radius, damage + slow 4 s): lane harass when it hits the hero (and the wave too), the
--   slow at the start of a fight on the clump, the slow on chasers.
-- Frostbite (unit 600, root 1.5-3 s + damage; much more damage on creeps): the catch / peel / channel-stop-by-root
--   (it does not stop channels: not used for that), the lane kill with the partner, the last hit on a big creep.
-- Brilliance Aura (passive). Glacial Guard (innate, passive).
-- Freezing Field (channel 10 s, 810 around her, explosions + slow): the teamfight ult. A strong CM channels it when
--   two or more are inside and the enemies who can stop her are held or busy (or she has BKB / Glimmer on); a weak CM
--   channels it in front of everyone and gets stopped at once, or on one hero.
-- Crystal Clone (shard): the escape slide (not cast by the bot: vector).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_crystal_maiden"

local NOVA, BITE, FIELD, STOP = "crystal_maiden_crystal_nova", "crystal_maiden_frostbite", "crystal_maiden_freezing_field",
	"crystal_maiden_freezing_field_stop"
H.spells = { [NOVA] = { manual = true }, [BITE] = { manual = true }, [FIELD] = { manual = true }, [STOP] = { manual = true },
	crystal_maiden_crystal_clone = { manual = true }, crystal_maiden_let_it_go = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_glimmer_cape = { mode = "self_before_ult" } }

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	if #foes == 0 then
		if Cast.Ready(ctx, NOVA) and sit == "push" and me.manaPct > 0.7 then
			local loc, n = Cast.BestAoE(ctx, Cast.Units(ctx, "enemy_creeps", 1100), 380, 700)
			if loc ~= nil and n >= 4 then return L.O(NOVA, "point", "nova wave", 0.3, { loc = loc }) end
		end
		return nil
	end
	-- the peel
	if (sit == "fight" or sit == "retreat") and Cast.Ready(ctx, BITE) then
		local a = Fight.Save(ctx)
		local v = a and L.Foes(ctx, 450, a.loc)[1]
		if v ~= nil and not L.Disabled(v) and not L.Rooted(v) and not L.Immune(v) and Cast.InRange(ctx, BITE, v, 120) then
			return L.O(BITE, "target", "frostbite peel", 0.88, { target = v.unit })
		end
	end
	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local r = Cast.Radius(ctx, FIELD)
		if r <= 0 then r = 810 end
		-- Freezing Field
		if Cast.Ready(ctx, FIELD) then
			local inside = L.Foes(ctx, r - 150)
			local threats = 0
			for _, v in ipairs(L.Foes(ctx, 900)) do if not (L.Disabled(v) or L.Rooted(v)) then threats = threats + 1 end end
			local safe = me.immune or threats <= 1 or (F.them.lock or 0) < 0.6
			if L.Sloppy(ctx, "fieldfront", 0.7, 8) then safe = true end
			local want = #inside >= 2 or (#inside >= 1 and L.Sloppy(ctx, "fieldone", 0.5, 8))
			if want and safe then return L.O(FIELD, "self", "freezing field " .. #inside, 0.85) end
		end
		local v = F.target
		if v ~= nil and v.unit ~= nil and not L.Immune(v) then
			if Cast.Ready(ctx, NOVA) then
				local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1100), 380, Cast.Range(ctx, NOVA))
				if loc ~= nil and n >= 1 then return L.O(NOVA, "point", "nova " .. n, 0.7, { loc = loc, aim = "aoe" }) end
			end
			if Cast.Ready(ctx, BITE) and not L.Disabled(v) and not L.Rooted(v) and Cast.InRange(ctx, BITE, v, 150) then
				return L.O(BITE, "target", "frostbite focus", 0.75, { target = v.unit })
			end
		end
		return nil
	end
	if sit == "retreat" then
		local v = foes[1]
		if v ~= nil and L.Dist(ctx, v) < 600 and not L.Disabled(v) then
			if Cast.Ready(ctx, BITE) and Cast.InRange(ctx, BITE, v, 0) then return L.O(BITE, "target", "frostbite chaser", 0.86, { target = v.unit, walk = false }) end
			if Cast.Ready(ctx, NOVA) then return L.O(NOVA, "point", "nova chaser", 0.8, { loc = v.loc, walk = false }) end
		end
		return nil
	end
	if sit == "lane" then
		local kc = F.killChance or 0
		local v = L.Weakest(L.Foes(ctx, 1000))
		if v ~= nil then
			if Cast.Ready(ctx, BITE) and kc > 0.5 and #L.Allies(ctx, 800) > 0 and Cast.InRange(ctx, BITE, v, 0) then
				return L.O(BITE, "target", "frostbite lane kill", 0.7, { target = v.unit, walk = false })
			end
			if Cast.Ready(ctx, NOVA) and me.manaPct > L.Est(ctx, "nm", 0.6) and ctx.danger < 0.9 and L.Dist(ctx, v) < Cast.Range(ctx, NOVA) + 300 then
				return L.O(NOVA, "point", "nova harass", 0.5, { target = v, aim = "lead", walk = false, clamp = true })
			end
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	plan.standOff = (plan.standOff or 0) + 50     -- the slowest, squishiest support: a step further back
	return plan
end
return H
