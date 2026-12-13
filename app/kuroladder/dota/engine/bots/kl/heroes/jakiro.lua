-- Jakiro (heroes_a). Positions: 5, 4.
--
-- Dual Breath (unit 850, a cone 150 -> 275 wide: burn and 25-40% move / attack slow): the lane's poke through the hero
--   and his wave, the slow on the clump at the start of a fight, the wave clear. Strong use: hero and creeps in one
--   cone, two heroes; weak use: on a creep wave with the mana the stun needs.
-- Ice Path (point 1100, forms 0.2 s after a 0.65 s cast: stun 1.25-2 s on a 150-wide line): the stun. Strong use: a
--   line through two heroes, a held / channelling target, a hero walking straight at or away from him (led); weak use:
--   at a juking hero from max range (he walks around it).
-- Liquid Fire / Liquid Ice (attack modifiers sharing a cooldown): Fire on towers and groups (burn, attack slow; towers
--   take 75%), Ice on the hero he fights (slow, and each spell on him adds damage). Jakiro is the support who takes
--   towers: Fire every time he hits one.
-- Macropyre (ult, point 1400, a 500-wide line of fire for 10 s): on two or more heroes in a line, on a held hero, on
--   the high ground they must walk through. Weak use: on one hero who walks out of it.
-- Double Trouble (innate): his attack hits twice at half damage.
-- Combos: Ice Path -> Dual Breath -> Macropyre on the held clump.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_jakiro"

local BREATH, PATH, FIRE, ICE, PYRE, DETONATE = "jakiro_dual_breath", "jakiro_ice_path", "jakiro_liquid_fire", "jakiro_liquid_ice",
	"jakiro_macropyre", "jakiro_ice_path_detonate"
H.spells = { [BREATH] = { manual = true }, [PATH] = { manual = true }, [FIRE] = { manual = true }, [ICE] = { manual = true },
	[PYRE] = { manual = true }, [DETONATE] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- heroes on a line from the bot toward loc (length len, half-width w)
local function onLine(ctx, loc, len, w)
	local endp = U.toward(ctx.me.loc, loc, len)
	local n = 0
	for _, f in ipairs(A.Hittable(ctx, len + 100)) do
		if L.SegDist(ctx.me.loc, endp, f.loc) <= w + 24 then n = n + 1 end
	end
	return n
end
H.OnLine = onLine
-- best line through heroes: aim point, count
local function bestHeroLine(ctx, len, w)
	local best, bn
	for _, f in ipairs(A.Hittable(ctx, len + 50)) do
		local n = onLine(ctx, f.loc, len, w)
		if bn == nil or n > bn then best, bn = f, n end
	end
	return best, bn or 0
end
local function creepsInCone(ctx, loc, len)
	local endp = U.toward(ctx.me.loc, loc, len)
	local n = 0
	for _, c in ipairs(ctx.creeps.enemy) do
		if U.valid(c) and L.SegDist(ctx.me.loc, endp, c:GetLocation()) <= 200 then n = n + 1 end
	end
	return n
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local twr = ctx.towers.enemy

	-- 0. Liquid Fire on the enemy tower he is hitting (the push)
	if Cast.Ready(ctx, FIRE) and twr ~= nil and U.valid(twr) and (sit == "push" or sit == "fight" or sit == "lane") and #foes == 0
		and U.dist(me.loc, twr:GetLocation()) < me.range + 250 then
		local ally = 0
		for _, c in ipairs(ctx.creeps.ally) do if U.valid(c) and U.dist(c:GetLocation(), twr:GetLocation()) < 800 then ally = ally + 1 end end
		if ally > 0 or sit == "push" then return L.O(FIRE, "target", "liquid fire tower", 0.55, { target = twr, attack = true }) end
	end
	if #foes == 0 then return nil end

	-- 1. Ice Path on a channel
	if Cast.Ready(ctx, PATH) then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, PATH) + 100)) do
			if L.Channeling(w) and not L.Immune(w) then return L.O(PATH, "point", "ice path channel", 0.9, { loc = w.loc }) end
		end
	end

	-- 2. Macropyre: a line through two, or a held hero, in a fight
	if Cast.Ready(ctx, PYRE) and (go or sit == "defend" or sit == "retreat") then
		local len = Cast.Range(ctx, PYRE)
		if len <= 0 then len = 1400 end
		local w = Cast.Val(ctx, PYRE, "path_width")
		if w <= 0 then w = 500 end
		local best, n = bestHeroLine(ctx, len, w / 2)
		local need = 2
		if L.Sloppy(ctx, "pyreone", 0.6, 8) then need = 1 end
		if best ~= nil and (n >= need or (A.Held(best) and (F.killChance or 0) > 0.3)) then
			return L.O(PYRE, "point", "macropyre " .. n, 0.84, { loc = U.toward(me.loc, best.loc, math.min(len, L.Dist(ctx, best) + 300)) })
		end
	end

	-- 3. Ice Path: two in a line, held, steady walker, the chaser
	if Cast.Ready(ctx, PATH) and (go or sit == "retreat" or sit == "lane") then
		local len = Cast.Range(ctx, PATH)
		local best, n = bestHeroLine(ctx, len, 150)
		if best ~= nil and n >= 2 and go then return L.O(PATH, "point", "ice path two", 0.85, { loc = U.toward(me.loc, best.loc, len) }) end
		local w = v
		if sit == "retreat" then w = L.Foes(ctx, 700)[1] end
		if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < len + 50 then
			local ok = A.Held(w) or L.Steady(w) > 0.85 or L.Dist(ctx, w) < 450 or L.Sloppy(ctx, "pathjuke", 0.7, 5)
			if sit == "lane" then ok = ok and ((F.killChance or 0) > 0.35 or A.Held(w)) end
			if ok then return L.O(PATH, "point", "ice path", 0.82, { target = w, aim = "lead" }) end
		end
	end

	-- 4. Dual Breath: the fight clump / target, the lane poke through hero + wave
	if Cast.Ready(ctx, BREATH) then
		local range = Cast.Range(ctx, BREATH) + 100
		if (go or sit == "retreat") then
			local best, n = bestHeroLine(ctx, range, 180)
			local w = (n >= 2 and best) or v or (sit == "retreat" and L.Foes(ctx, 600)[1]) or nil
			if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < range then return L.O(BREATH, "target", "dual breath " .. math.max(1, n), 0.7, { target = w.unit }) end
		end
		if sit == "lane" and ctx.danger < 0.85 then
			local best, bv
			for _, w in ipairs(A.Hittable(ctx, range)) do
				local c = creepsInCone(ctx, w.loc, range)
				if bv == nil or c > bv then best, bv = w, c end
			end
			local keep = L.Est(ctx, "dbmana", 0.55)
			if L.Sloppy(ctx, "dbspam", 0.6, 6) then keep = 0.15 end
			if best ~= nil and me.manaPct > keep then return L.O(BREATH, "target", "dual breath poke", 0.5, { target = best.unit, walk = false }) end
		end
	end

	-- 5. Liquid Ice on the hero he fights; Liquid Fire on a clump of two
	if v ~= nil and (go or sit == "lane") and not L.Immune(v) and U.dist(me.loc, v.loc) < me.range + 150 then
		local n = L.CountAt(A.Hittable(ctx, 1200), v.loc, 300)
		if Cast.Ready(ctx, FIRE) and n >= 2 then return L.O(FIRE, "target", "liquid fire clump", 0.55, { target = v.unit, attack = true }) end
		if Cast.Ready(ctx, ICE) and go then return L.O(ICE, "target", "liquid ice", 0.55, { target = v.unit, attack = true }) end
		if Cast.Ready(ctx, FIRE) and sit == "lane" and me.manaPct > 0.4 then return L.O(FIRE, "target", "liquid fire lane", 0.45, { target = v.unit, attack = true, walk = false }) end
	end
	return nil
end

-- a push / farm wave: Dual Breath (aimed at a creep: it is a unit-target spell) through four creeps
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, BREATH) or ctx.me.manaPct < 0.65 or ctx.sit ~= "push" then return nil end
	local range = Cast.Range(ctx, BREATH)
	local best, bn
	for _, c in ipairs(group.units or {}) do
		if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) <= range then
			local n = creepsInCone(ctx, c:GetLocation(), range)
			if bn == nil or n > bn then best, bn = c, n end
		end
	end
	if best ~= nil and bn >= 4 and L.Knows(ctx, "dbwave", 0.3) then return L.O(BREATH, "target", "breath wave " .. bn, 0.3, { target = best, walk = false }) end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
