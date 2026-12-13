-- Ringmaster (heroes_a). Positions: 5, 4.
--
-- Tame the Beasts (point 700, a 1 s channelled whip in a cone 450 -> 200 wide: 50-480 and a 0.1-1.2 s fear, both
--   growing with the time charged; Crack releases early): the lane poke and the fight fear. Strong use: charged in
--   full on a hero who cannot step out of the cone (held, or in melee with his team). The engine holds the whole 1 s
--   channel (Cast.Busy blocks a Crack order mid-channel), so the bot never cracks early; weak use: charged in full on a juking hero at the cone's edge.
-- Escape Act (ally hero 600: shut in a box, invisible, 50-80% magic resistance for 2-3.2 s): the save on the ally
--   being burst. Weak use: on an ally nobody is hitting.
-- Impalement Arts (point 2400, a dagger that stops at the first unit: impact damage, a short root-like slow, a bleed
--   of 3-6% max health per second): the long poke and the finish on a runner. Strong use: on a hero with no creep in
--   the line; weak use: through the wave (a creep eats it).
-- Spotlight (shard, point 1500): beams that blind; on the clump of right-clickers.
-- Wheel of Wonder (ult, point 1400, min 700: rolls out and every hero within 500 that looks at it is mesmerized 2.5-3 s,
--   then it explodes for 275-575): the teamfight. Strong use: on two or more, in front of them (they face it while
--   chasing his team); weak use: on one hero, or behind them.
-- Souvenirs (one at a time in slot 4): Whoopee Cushion (leap) and Funhouse Mirror (illusion) on the way out, Strongman
--   Tonic on the ally being hit, Weighted Pie (blind, push) on the chaser. The rest stay unused.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_ringmaster"

local WHIP, BOX, DAGGER, SPOT, WHEEL, CRACK = "ringmaster_tame_the_beasts", "ringmaster_the_box", "ringmaster_impalement", "ringmaster_spotlight",
	"ringmaster_wheel", "ringmaster_tame_the_beasts_crack"
local MIRROR, TONIC, CUSHION, PIE, UNICYCLE, BALL = "ringmaster_funhouse_mirror", "ringmaster_strongman_tonic", "ringmaster_whoopee_cushion",
	"ringmaster_weighted_pie", "ringmaster_summon_unicycle", "ringmaster_crystal_ball"
H.spells = { [WHIP] = { manual = true }, [BOX] = { manual = true }, [DAGGER] = { manual = true }, [SPOT] = { manual = true }, [WHEEL] = { manual = true },
	[CRACK] = { manual = true }, [MIRROR] = { manual = true }, [TONIC] = { manual = true }, [CUSHION] = { manual = true }, [PIE] = { manual = true },
	[UNICYCLE] = { manual = true }, [BALL] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

-- is v inside the whip's cone from the bot (aimed at v), and how centred (0 = middle, 1 = edge)?
function H.InWhip(ctx, v)
	local len = Cast.Range(ctx, WHIP)
	if len <= 0 then len = 700 end
	return L.Dist(ctx, v) <= len - 30
end
-- a dagger line to v with no creep or other hero in front of it
function H.DaggerClear(ctx, v)
	local n = L.Blockers(ctx.me.loc, v.loc, 65, L.LineUnits(ctx), v.unit)
	if n > 0 then return false end
	for _, w in ipairs(L.Foes(ctx, L.Dist(ctx, v))) do
		if w.pid ~= v.pid and L.SegDist(ctx.me.loc, v.loc, w.loc) <= 65 + 24 then return false end
	end
	return true
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local m = L.Mem(ctx)

	-- 1. Escape Act on the ally about to die
	if Cast.Ready(ctx, BOX) and #foes > 0 then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) < Cast.Range(ctx, BOX) + 100 then return L.O(BOX, "target", "escape act", 0.9, { target = a.unit }) end
		if go and L.Sloppy(ctx, "boxearly", 0.5, 6) then
			local x = L.Allies(ctx, Cast.Range(ctx, BOX))[1]
			if x ~= nil then return L.O(BOX, "target", "escape act early", 0.6, { target = x.unit }) end
		end
	end
	-- souvenirs on the way out / for the ally
	if sit == "retreat" and #L.Foes(ctx, 700) > 0 then
		if Cast.Ready(ctx, CUSHION) then return L.O(CUSHION, "self", "whoopee out", 0.85) end
		if Cast.Ready(ctx, MIRROR) then return L.O(MIRROR, "self", "mirror out", 0.8) end
		local c = L.Foes(ctx, 700)[1]
		if c ~= nil and Cast.Ready(ctx, PIE) then return L.O(PIE, "target", "pie the chaser", 0.82, { target = c.unit }) end
	end
	if Cast.Ready(ctx, TONIC) and (sit == "fight" or sit == "retreat") then
		local hurt = A.HurtAllies(ctx, Cast.Range(ctx, TONIC), 1)[1]
		if hurt ~= nil then return L.O(TONIC, "target", "strongman tonic", 0.75, { target = hurt.unit }) end
	end
	if #foes == 0 then return nil end

	-- 2. Wheel of Wonder: two or more together (placed on them; they face it as they come)
	if Cast.Ready(ctx, WHEEL) and (go or sit == "defend" or sit == "retreat") then
		local r = Cast.Val(ctx, WHEEL, "mesmerize_radius")
		if r <= 0 then r = 500 end
		local loc, n = A.Clump(ctx, r - 100, Cast.Range(ctx, WHEEL))
		local need = 2
		if L.Sloppy(ctx, "wheelone", 0.6, 8) then need = 1 end
		if loc ~= nil and n >= need then return L.O(WHEEL, "point", "wheel " .. n, 0.85, { loc = loc, clamp = true }) end
	end

	-- 3. Tame the Beasts: a hero who stays in the cone (held / in melee / steady), the channel interrupt by fear
	if Cast.Ready(ctx, WHIP) and (go or sit == "lane" or sit == "retreat") then
		for _, w in ipairs(A.Hittable(ctx, 1000)) do
			if H.InWhip(ctx, w) and (L.Channeling(w) or (go and (A.Held(w) or L.Steady(w) > 0.8)) or (sit == "retreat" and L.Dist(ctx, w) < 450)) then
				return L.O(WHIP, "point", "whip", 0.8, { loc = w.loc })
			end
		end
		if sit == "lane" and v ~= nil and H.InWhip(ctx, v) and me.manaPct > L.Est(ctx, "whipmana", 0.55) and ctx.danger < 0.85 then
			return L.O(WHIP, "point", "whip poke", 0.5, { loc = v.loc, walk = false })
		end
	end

	-- 4. Impalement Arts: a clear line onto the hero (the finish, the runner, the poke)
	if Cast.Ready(ctx, DAGGER) then
		local range = math.min(Cast.Range(ctx, DAGGER), 1600)
		for _, w in ipairs(A.Hittable(ctx, range)) do
			local clear = H.DaggerClear(ctx, w)
			if L.Sloppy(ctx, "daggerwave", 0.6, 5) then clear = true end
			local why = (go and "dagger") or (sit == "retreat" and "dagger chaser") or (sit == "lane" and me.manaPct > 0.4 and "dagger poke") or nil
			if clear and why ~= nil then return L.O(DAGGER, "point", why, 0.6, { target = w, aim = "lead", walk = false }) end
		end
	end

	-- 5. Spotlight (shard) on the clump
	if Cast.Ready(ctx, SPOT) and go then
		local loc, n = A.Clump(ctx, 275, Cast.Range(ctx, SPOT))
		if loc ~= nil and n >= 2 then return L.O(SPOT, "point", "spotlight", 0.6, { loc = loc }) end
	end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.3)
	return plan
end
return H
