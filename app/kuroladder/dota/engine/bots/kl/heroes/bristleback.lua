-- Bristleback (heroes_a). Positions: 3, 1.
--
-- Viscous Nasal Goo (unit 650, 1.75 s cd: stacking armor loss and slow, 5 s): on the hero he fights or chases, stacked
--   up before the quills; in lane only when he means to trade (it is cheap but the mana adds up early).
-- Quill Spray (no target, 700 around him, 3 s cd: 25-85 + 30 per stack on each unit, up to 500): his damage. Strong
--   use: every cooldown in a fight, on the wave and camps (it stacks on whatever stays), on a hero in lane once the
--   mana allows; weak use: sprayed out of a fight at nothing, empty of mana when the fight starts.
-- Bristleback (passive): less damage from behind and to the sides; the back sprays quills. He turns his back when he
--   runs (the core walks him away; nothing to cast).
-- Hairball (shard, point 750: lands goo and quill stacks in 700): the opener on the clump at range.
-- Warpath (ult, passive): each spell he casts stacks damage and move speed: spells keep the stacks up in a fight.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_bristleback"

local GOO, SPRAY, HAIR = "bristleback_viscous_nasal_goo", "bristleback_quill_spray", "bristleback_hairball"
H.spells = { [GOO] = { manual = true }, [SPRAY] = { manual = true }, [HAIR] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_blade_mail = { mode = "fight" } }

local function sprayR(ctx) local r = Cast.Val(ctx, SPRAY, "radius") return r > 0 and r or 700 end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1300)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	if #foes == 0 then return nil end
	local fighting = go or sit == "retreat" or sit == "defend"
	local inSpray = #A.Hittable(ctx, sprayR(ctx) - 40, nil, false)

	-- 1. Quill Spray: every cooldown on a hero in a fight / retreat; in lane with mana, with a hero in it
	if Cast.Ready(ctx, SPRAY) and inSpray >= 1 then
		if fighting then return L.O(SPRAY, "self", "quills " .. inSpray, 0.7) end
		if sit == "lane" and me.manaPct > L.Est(ctx, "quillmana", 0.4) and ctx.danger < 0.85 then return L.O(SPRAY, "self", "quills lane", 0.5) end
	end
	-- 2. Hairball (shard) on the clump at range
	if Cast.Ready(ctx, HAIR) and go then
		local loc, n = A.Clump(ctx, 650, Cast.Range(ctx, HAIR))
		if loc ~= nil and n >= 2 then return L.O(HAIR, "point", "hairball " .. n, 0.65, { loc = loc }) end
	end
	-- 3. Goo: the fight target / the runner; lane trades
	if Cast.Ready(ctx, GOO) then
		local range = Cast.Range(ctx, GOO) + 100
		local w = v
		if sit == "retreat" then w = L.Foes(ctx, 650)[1] end
		if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < range then
			if fighting then return L.O(GOO, "target", "goo", 0.62, { target = w.unit }) end
			if sit == "lane" then
				local trade = me.lastHitByHero < 2 or (F.killChance or 0) > 0.35
				if L.Sloppy(ctx, "goospam", 0.6, 4) then trade = true end
				if trade and me.manaPct > L.Est(ctx, "goomana", 0.5) then return L.O(GOO, "target", "goo lane", 0.45, { target = w.unit, walk = false }) end
			end
		end
	end
	-- a weak Bristleback sprays at nothing out of a fight
	return nil
end

-- the wave and camps: quills on two or more in reach (the stacks make the next spray kill)
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SPRAY) then return nil end
	local keep = L.Est(ctx, "quillfarm", 0.25)
	if ctx.me.manaPct < keep then return nil end
	local n = L.CountAt(group.units or {}, ctx.me.loc, sprayR(ctx) - 60)
	if n >= 2 then return L.O(SPRAY, "self", "quills farm " .. n, 0.4) end
	return nil
end
-- a last hit the swing will not get: quills when that creep and one more die (or it is out of reach)
function H.LastHit(ctx, creep, hp)
	if not Cast.Ready(ctx, SPRAY) or ctx.me.manaPct < 0.5 then return nil end
	if U.dist(ctx.me.loc, creep:GetLocation()) > sprayR(ctx) - 60 then return nil end
	local dmg = Cast.Resist(creep, Cast.Val(ctx, SPRAY, "quill_base_damage"), "physical")
	if hp <= dmg and L.Knows(ctx, "quilllh", 0.3) then return L.O(SPRAY, "self", "quills last hit", 0.5) end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.45)
	return plan
end
return H
