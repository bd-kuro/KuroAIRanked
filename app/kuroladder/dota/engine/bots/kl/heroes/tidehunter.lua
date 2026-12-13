-- Tidehunter (heroes_a). Positions: 3, 4.
--
-- Gush (unit 700, projectile; 100-280, -40% move speed and -3..6 armor for 4 s): the lane's poke, the slow on a
--   runner (his or his team's), the armor break on the focus. Strong use: on the hero, at the moment he trades or
--   runs; weak use: on a creep, or spent at the start of a lane so it is down for the kill.
-- Kraken Shell (passive block that purges every 450-600 damage taken; active: 4 s of double reduction and a strong
--   dispel, slows him): pressed when he is rooted / slowed / dotted in a fight, or taking a beating that a dispel and
--   more reduction turn. Weak use: pressed out of a fight, or never.
-- Anchor Smash (no target, his attack range +225 around him: physical hit and -25..-40% damage of the units hit for
--   6 s): wave and camp clear, the lane poke on a melee hero next to the creeps, the damage cut on the enemies on him.
-- Dead in the Water (shard, hero 350): leashes a hero to an anchor for 10 s: the runner, the hero that would walk out
--   of Ravage.
-- Ravage (ult, 1250 around him, travels out at 725/s; stun 2-2.4 s): the teamfight. Strong use: blink into the middle
--   of two or three, after their BKBs; weak use: on one hero, from the edge where it hits nobody else, or as he dies.
-- Combos: blink -> Ravage -> Anchor Smash; Gush the runner.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_tidehunter"

local GUSH, SHELL, SMASH, DITW, RAVAGE = "tidehunter_gush", "tidehunter_kraken_shell", "tidehunter_anchor_smash",
	"tidehunter_dead_in_the_water", "tidehunter_ravage"
H.spells = { [GUSH] = { manual = true }, [SHELL] = { manual = true }, [SMASH] = { manual = true }, [DITW] = { manual = true },
	[RAVAGE] = { manual = true }, tidehunter_arm_of_the_deep = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

-- Anchor Smash reach: attack range + additional_range (GUESS: the 7.42 value keeps the smash centred on him)
local function smashR(ctx)
	local add = Cast.Val(ctx, SMASH, "additional_range")
	if add <= 0 then add = 225 end
	return (ctx.me.range or 150) + add
end
local function ravR(ctx) local r = Cast.Val(ctx, RAVAGE, "radius") return r > 0 and r or 1250 end

-- how many heroes Ravage hits from a spot (the stun goes out to the radius)
function H.RavageCount(ctx, at)
	return #A.Hittable(ctx, ravR(ctx) - 100, at)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1600)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local t = GameTime()

	-- 0. Ravage right after the blink
	if hm.next == RAVAGE and t < (hm.nextTill or 0) then
		hm.next = nil
		if Cast.Ready(ctx, RAVAGE) then return L.O(RAVAGE, "self", "ravage after blink", 0.95, { instant = true }) end
	end
	-- 1. Kraken Shell: a dispel when rooted / slowed by heroes, or more reduction under a beating
	if Cast.Ready(ctx, SHELL) and #foes > 0 and (sit == "fight" or sit == "retreat") then
		local slowed = me.rooted or (me.ms ~= nil and me.ms < 220)
		local beaten = me.lastHitByHero < 0.8 and F.threatToMe ~= nil and F.threatToMe > me.hp * 0.12
		if (slowed or beaten) and L.Knows(ctx, "shellactive", 0.3) then return L.O(SHELL, "self", slowed and "shell dispel" or "shell block", 0.86) end
	end
	if #foes == 0 then return nil end

	-- 2. Ravage: two or more (three when there are three to get), from where he stands or after a blink
	if Cast.Ready(ctx, RAVAGE) and (go or sit == "retreat" or sit == "defend") then
		local here = H.RavageCount(ctx, me.loc)
		local avail = #A.Hittable(ctx, 2400)
		local need = math.min(3, math.max(2, avail))
		if sit == "retreat" then need = math.min(need, 2) end
		if L.Sloppy(ctx, "ravageone", 0.6, 8) then need = 1 end
		if here >= need then return L.O(RAVAGE, "self", "ravage " .. here, 0.92) end
		local blink = L.Blink(ctx)
		if blink ~= nil and go and avail >= need then
			local loc, n = Cast.BestAoE(ctx, A.Hittable(ctx, 2400), 500, 1150)
			if loc ~= nil and H.RavageCount(ctx, loc) >= need and H.RavageCount(ctx, loc) > here then
				hm.next, hm.nextTill = RAVAGE, t + 1.2
				return L.O(blink, "point", "blink for ravage", 0.93, { loc = loc })
			end
		end
	end

	-- 3. Dead in the Water: the runner, or the hero walking out while the team commits
	if Cast.Ready(ctx, DITW) and (go or sit == "fight") then
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, DITW) + 100)) do
			if not L.Immune(w) and (A.Fleeing(w, me.loc) or L.HpPct(w) < 0.4) then return L.O(DITW, "target", "anchor the runner", 0.8, { target = w.unit }) end
		end
	end

	-- 4. Gush: the kill, the runner, the focus in a fight; lane poke when he trades
	if Cast.Ready(ctx, GUSH) then
		local range = Cast.Range(ctx, GUSH) + 100
		for _, w in ipairs(A.Hittable(ctx, range)) do
			if L.Kills(ctx, "gush" .. w.pid, Cast.Damage(ctx, GUSH, w), w, 0.5) then return L.O(GUSH, "target", "gush kill", 0.85, { target = w.unit }) end
		end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then return L.O(GUSH, "target", "gush focus", 0.7, { target = v.unit }) end
		if sit == "retreat" then
			local c = L.Foes(ctx, 650)[1]
			if c ~= nil and not L.Immune(c) then return L.O(GUSH, "target", "gush chaser", 0.8, { target = c.unit, walk = false }) end
		end
		if sit == "lane" and ctx.danger < 0.85 then
			local w = A.Hittable(ctx, range)[1]
			local trading = w ~= nil and (L.Dist(ctx, w) < 450 or me.lastHitByHero < 2 or (F.killChance or 0) > 0.4)
			if L.Sloppy(ctx, "gushspam", 0.6, 6) then trading = w ~= nil end
			if trading and me.manaPct > L.Est(ctx, "gushmana", 0.45) then return L.O(GUSH, "target", "gush lane", 0.5, { target = w.unit, walk = false }) end
		end
	end

	-- 5. Anchor Smash: heroes in reach (fight, lane poke next to the wave)
	if Cast.Ready(ctx, SMASH) then
		local r = smashR(ctx) - 20
		local nh = #A.Hittable(ctx, r, nil, true)
		if nh >= 1 and (go or sit == "retreat") then return L.O(SMASH, "self", "smash heroes " .. nh, 0.65) end
		if nh >= 1 and sit == "lane" and me.manaPct > 0.5 and ctx.danger < 0.8 then
			local creeps = L.CountAt(ctx.creeps.enemy, me.loc, r)
			if creeps >= 1 then return L.O(SMASH, "self", "smash lane", 0.45) end
		end
	end
	return nil
end

-- camps and waves: Anchor Smash on three or more in reach
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SMASH) or ctx.me.manaPct < 0.3 then return nil end
	local n = L.CountAt(group.units or {}, ctx.me.loc, smashR(ctx) - 20)
	if n >= 3 then return L.O(SMASH, "self", "smash farm " .. n, 0.35) end
	return nil
end
-- Kraken Shell active is a strong dispel: a stun / root in flight is not dodged by it (it cannot be cast while
-- stunned), so no H.Dodge.
return H
