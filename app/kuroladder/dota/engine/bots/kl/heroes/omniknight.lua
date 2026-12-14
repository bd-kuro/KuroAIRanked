-- Omniknight (heroes_a). Positions: 5, 4, 3.
--
-- Purification (ally 700: heals 90-300 and deals the same as pure damage in 260 around the healed unit): the heal on the
--   ally being hit that also burns the heroes on him, the lane poke by healing himself / an own creep standing next to
--   their hero, the finish. Strong use: on the hurt ally with enemies around him (both halves count); weak use: a heal
--   on a full-hp ally, or the poke that leaves no mana for the save.
-- Martyr (ally hero 700, 5 s: +60% magic resistance and 8-20 hp regen; GUESS from the 7.42 values: no dispel field in
--   the files): on the ally the casters are bursting or who is held, on himself when he is the target.
-- Hammer of Purity (attack modifier, autocast: pure damage, a short 75% slow, heals him for part of it): every hit on a
--   hero in a fight or a chase; not wasted on creeps in lane at the top.
-- Guardian Angel (ult, 700 around him, 4-5.5 s physical immunity for allies): the teamfight save when the right-
--   clickers jump his team. Strong use: when two allies are being hit (or the core is about to die) and the fight
--   is on; weak use: at the first hit on anybody, or after the core is dead.
-- Degen Aura (innate passive): enemies near him are slowed; he stands next to the core's target.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_omniknight"

local PURI, MARTYR, HAMMER, ANGEL, FLIGHT = "omniknight_purification", "omniknight_martyr", "omniknight_hammer_of_purity",
	"omniknight_guardian_angel", "omniknight_angelic_flight"
H.spells = { [PURI] = { manual = true }, [MARTYR] = { manual = true }, [HAMMER] = { manual = true }, [ANGEL] = { manual = true },
	[FLIGHT] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

local function puriR(ctx) local r = Cast.Val(ctx, PURI, "radius") return r > 0 and r or 260 end

-- value of a Purification on unit u (handle) at loc with hp pct: heal worth + heroes it burns
function H.PuriValue(ctx, loc, hpPct)
	local burned = #A.Hittable(ctx, puriR(ctx) - 10, loc)
	return burned, math.min(1, 1 - (hpPct or 1)) * 2 + burned
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local inFight = sit == "fight" or sit == "retreat" or sit == "defend"

	-- 1. Guardian Angel: two allies being hit, or the core about to die, with right-clickers on them
	if Cast.Ready(ctx, ANGEL) and #foes > 0 and inFight then
		local r = Cast.Val(ctx, ANGEL, "radius")
		if r <= 0 then r = 700 end
		local hurt = A.HurtAllies(ctx, r - 50, 1.2)
		local n = #hurt + ((me.lastHitByHero < 1.2) and 1 or 0)
		local saveCore = false
		for _, a in ipairs(hurt) do if (a.pos or 5) <= 2 and (a.hpPct or 1) < 0.45 then saveCore = true end end
		local need = 2
		if L.Sloppy(ctx, "angelearly", 0.6, 6) then need = 1 end
		if n >= need or saveCore then return L.O(ANGEL, "self", "guardian angel " .. n, 0.92) end
	end

	-- 2. Martyr / Purification on the ally about to die
	local save = Fight.Save(ctx)
	if save ~= nil and save.unit ~= nil and #foes > 0 then
		if Cast.Ready(ctx, PURI) and L.Dist(ctx, save) < Cast.Range(ctx, PURI) + 100 then
			return L.O(PURI, "target", "purification save", 0.9, { target = save.unit })
		end
		if Cast.Ready(ctx, MARTYR) and L.Dist(ctx, save) < Cast.Range(ctx, MARTYR) + 100 then
			return L.O(MARTYR, "target", "martyr save", 0.88, { target = save.unit })
		end
	end
	if Cast.Ready(ctx, MARTYR) and inFight then
		-- the held ally (a disable on him and heroes around), or himself when he is held / bursting
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, MARTYR) + 100)) do
			if (L.Disabled(a) or L.Rooted(a)) and #A.Hittable(ctx, 700, a.loc) > 0 then
				return L.O(MARTYR, "target", "martyr held ally", 0.82, { target = a.unit })
			end
		end
		if me.lastHitByHero < 0.8 and me.hpPct < 0.5 then return L.O(MARTYR, "target", "martyr self", 0.8, { target = ctx.bot }) end
	end
	if #foes == 0 then
		-- out of a fight: top the core up when the mana allows (no waste on full-hp allies)
		if Cast.Ready(ctx, PURI) and me.manaPct > 0.7 and (sit == "farm" or sit == "push" or sit == "idle" or sit == "travel") then
			for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, PURI))) do
				if (a.hpPct or 1) < 0.45 then return L.O(PURI, "target", "purification top-up", 0.35, { target = a.unit, walk = false }) end
			end
		end
		return nil
	end

	-- 3. Purification: the kill, the hurt ally with heroes around him (heal + burn), the lane poke
	if Cast.Ready(ctx, PURI) then
		local range = Cast.Range(ctx, PURI) + 100
		local dmg = Cast.Val(ctx, PURI, "heal")
		-- candidates: himself, allies, own creeps next to their hero
		local cands = { { u = ctx.bot, loc = me.loc, hp = me.hpPct } }
		for _, a in ipairs(L.Allies(ctx, range)) do cands[#cands + 1] = { u = a.unit, loc = a.loc, hp = a.hpPct } end
		if sit == "lane" then
			for _, c in ipairs(ctx.creeps.ally) do
				if U.valid(c) and U.dist(me.loc, c:GetLocation()) < range then cands[#cands + 1] = { u = c, loc = c:GetLocation(), hp = 1, creep = true } end
			end
		end
		local best, bv, bn
		for _, c in ipairs(cands) do
			local burned, val = H.PuriValue(ctx, c.loc, c.hp)
			-- a kill on a hero in the burn
			for _, w in ipairs(A.Hittable(ctx, puriR(ctx) - 10, c.loc)) do
				if L.Kills(ctx, "puri" .. w.pid, dmg, w, 0.3) then return L.O(PURI, "target", "purification kill", 0.88, { target = c.u }) end
			end
			if bv == nil or val > bv then best, bv, bn = c, val, burned end
		end
		if best ~= nil then
			if inFight and (bn >= 1 or best.hp < 0.6) then return L.O(PURI, "target", "purification fight", 0.72, { target = best.u }) end
			if sit == "lane" and bn >= 1 and ctx.danger < 0.85 then
				local keep = L.Est(ctx, "purimana", 0.55)
				if L.Sloppy(ctx, "purispam", 0.6, 6) then keep = 0.15 end
				if me.manaPct > keep then return L.O(PURI, "target", "purification poke", 0.5, { target = best.u, walk = false }) end
			end
		end
		-- a weak Omniknight heals a full-hp ally because someone is near
		if inFight and L.Sloppy(ctx, "purifull", 0.5, 6) then
			local a = L.Allies(ctx, range)[1]
			if a ~= nil then return L.O(PURI, "target", "purification wasted", 0.6, { target = a.unit }) end
		end
	end

	-- 4. Hammer of Purity on the hero he fights / chases
	if Cast.Ready(ctx, HAMMER) and v ~= nil and (go or sit == "gank") and not L.Immune(v) and U.dist(me.loc, v.loc) < me.range + 200 then
		return L.O(HAMMER, "target", "hammer", 0.6, { target = v.unit, attack = true })
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
