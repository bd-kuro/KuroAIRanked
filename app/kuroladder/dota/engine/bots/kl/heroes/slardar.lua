-- Slardar (heroes_b). Positions: 3 (blink initiator), 1, 4.
--
-- Guardian Sprint (no target, cast point 0): +10-34% move speed for 10 s, full slow resistance and a short burst.
--   Strong use: closing the gap on a target just outside Crush, the walk to a gank, running from a chaser; never in
--   the middle of a fight he is already in. Weak use: sprinting forward at full hp into a lost fight, or sprinting
--   with nobody to catch or flee.
-- Slithereen Crush (no target, cast point 0.25, 325 around him): 60-300 physical, 0.8 s stun, then a slow; leaves a
--   puddle (armor / regen for him). Strong use: the opener after Sprint or blink, the interrupt, the chaser stopped,
--   waves and camps; he casts only when the hero will still be inside after the cast point. Weak use: crushes a hero
--   at the edge who walks out during the cast point.
-- Bash of the Deep (passive): every 3rd attack on a hero bashes. Seaborn Sentinel (innate): river / puddle bonuses.
-- Corrosive Haze (unit 900, ultimate, cheap, 5 s cd): -8/-14/-20 armor and vision (also on invisible heroes) for 18 s.
--   Strong use: on the hero the team is about to focus, before the first hit; on a runner to keep vision; on Roshan.
--   Weak use: on whoever is nearest (the tank), or late in the fight.
-- Combos: Sprint -> Crush -> Haze -> hits (bash); blink -> Crush onto two -> Haze the core.
-- Roles: pos 3 plays the blink-Crush initiation and the lane bully; pos 1 farms with Crush and fights with Haze + bash.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_slardar"

local SPRINT, CRUSH, BASH, HAZE = "slardar_sprint", "slardar_slithereen_crush", "slardar_bash", "slardar_amplify_damage"
H.spells = { [SPRINT] = { manual = true }, [CRUSH] = { manual = true }, [HAZE] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function crushR(ctx)
	local r = Cast.Val(ctx, CRUSH, "crush_radius")
	return r > 0 and r or 325
end

-- Will v still be inside Crush when it goes off? A held hero stays; a moving one can walk out of the edge during the
-- cast point (a strong Slardar leaves that margin, a weak one does not).
function H.CrushHits(ctx, v)
	local d = L.Dist(ctx, v)
	local r = crushR(ctx)
	if L.Disabled(v) or L.Rooted(v) then return d <= r + 20 end
	local margin = (v.ms or 300) * (Cast.CastPoint(ctx, CRUSH) + 0.05)
	if L.Sloppy(ctx, "crushedge", 0.85, 5) then margin = 0 end
	return d <= r - margin
end

-- Haze: the focus target unless it already has it. The debuff is on the model (a player sees it): the modifier when
-- the API shows it (name GUESSED), else the bot's own record of its last Haze (18 s).
local function hazed(ctx, v)
	local u = v.unit
	if u ~= nil then
		local ok, has = pcall(u.HasModifier, u, "modifier_slardar_amplify_damage")
		if ok and has == true then return true end
	end
	local hm = L.Mem(ctx)
	local c = ctx.mem.casting
	if c ~= nil and c.name == HAZE and U.isRec(c.target) and c.target.pid ~= nil then
		hm.haze = hm.haze or {}
		hm.haze[c.target.pid] = c.at + Cast.Val(ctx, HAZE, "duration")
	end
	local till = hm.haze and hm.haze[v.pid]
	return till ~= nil and GameTime() < till - 2
end
local function hazeOn(ctx, v, why, prio)
	if hazed(ctx, v) then return nil end
	return L.O(HAZE, "target", why, prio or 0.7, { target = v })
end
H.Hazed = hazed

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local r = crushR(ctx)

	-- 1. Crush: channels, the chaser, the fight target
	if Cast.Ready(ctx, CRUSH) and #foes > 0 then
		for _, v in ipairs(L.Foes(ctx, r + 20)) do
			if L.Channeling(v) then return L.O(CRUSH, "self", "crush channel", 0.92) end
		end
		if sit == "retreat" and me.lastHitByHero < 2 then
			for _, v in ipairs(L.Foes(ctx, r)) do if H.CrushHits(ctx, v) then return L.O(CRUSH, "self", "crush chaser", 0.88) end end
		end
		if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
			local n = 0
			for _, v in ipairs(L.Foes(ctx, r + 50)) do if H.CrushHits(ctx, v) then n = n + 1 end end
			if n > 0 and (F.shouldFight or sit == "lane") then return L.O(CRUSH, "self", "crush " .. n, 0.85) end
		end
	end

	-- 2. blink -> Crush onto the clump (two when there are two)
	local blink = L.Blink(ctx)
	if blink ~= nil and sit == "fight" and Cast.Ready(ctx, CRUSH) and (F.shouldFight or F.odds > 0.5) then
		local heroes = L.Foes(ctx, 1200 + r)
		local loc, n = Cast.BestAoE(ctx, heroes, r - 60, 1150)
		local want = (#heroes >= 2 and L.Knows(ctx, "crush2", 0.45)) and 2 or 1
		if loc ~= nil and n >= want and U.dist(me.loc, loc) > r then
			return L.O(blink, "point", "blink crush " .. n, 0.9, { loc = loc, instant = true })
		end
	end

	-- 3. Haze the focus before the hits (a weak Slardar hazes the nearest instead)
	if Cast.Ready(ctx, HAZE) and (sit == "fight" or sit == "gank") and F.shouldFight then
		local v = F.target
		if L.Sloppy(ctx, "hazenear", 0.7, 8) and foes[1] ~= nil then v = foes[1] end
		if v ~= nil and v.live and v.unit ~= nil and L.Dist(ctx, v) <= Cast.Range(ctx, HAZE) + 100 then
			local o = hazeOn(ctx, v, "haze focus", 0.75)
			if o ~= nil then return o end
		end
	end
	-- a runner keeps vision (and armor) on it
	if Cast.Ready(ctx, HAZE) and sit == "fight" and F.target ~= nil and F.target.live and F.target.unit ~= nil
		and L.Dist(ctx, F.target) > 500 and L.Dist(ctx, F.target) <= Cast.Range(ctx, HAZE) and L.Knows(ctx, "hazerun", 0.35) then
		local o = hazeOn(ctx, F.target, "haze runner", 0.65)
		if o ~= nil then return o end
	end

	-- 4. Sprint: close the gap on the target, or run
	if Cast.Ready(ctx, SPRINT) then
		if sit == "retreat" and #L.Foes(ctx, 900) > 0 and (me.lastHitByHero < 3 or ctx.danger > 0.6) then
			return L.O(SPRINT, "self", "sprint out", 0.85, { instant = true })
		end
		if (sit == "fight" or sit == "gank") and F.shouldFight and F.target ~= nil and F.target.loc ~= nil then
			local d = L.Dist(ctx, F.target)
			if d > r + 80 and d < 1400 and (Cast.Ready(ctx, CRUSH) or (F.target.ms or 300) >= (me.ms or 300) - 20) then
				return L.O(SPRINT, "self", "sprint in", 0.7, { instant = true })
			end
		end
		if sit == "fight" and not F.shouldFight and L.Sloppy(ctx, "sprintin", 0.4, 8) and #foes > 0 then
			return L.O(SPRINT, "self", "sprint (no reason)", 0.5)
		end
	end

	-- 5. farm: Crush the wave / camp
	if (sit == "farm" or sit == "push") and Cast.Ready(ctx, CRUSH) and #foes == 0 and me.manaPct > 0.4 then
		local n = L.CountAt(ctx.creeps.enemy, me.loc, r - 25) + L.CountAt(ctx.creeps.neutral or {}, me.loc, r - 25)
		if n >= 3 and L.Knows(ctx, "crushfarm", 0.3) then return L.O(CRUSH, "self", "crush farm " .. n, 0.35) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, CRUSH) or ctx.me.manaPct < 0.4 or #L.Foes(ctx, 1300) > 0 then return nil end
	local n = L.CountAt(group and group.units or {}, ctx.me.loc, crushR(ctx) - 25)
	if n >= 3 then return L.O(CRUSH, "self", "crush farm " .. n, 0.35) end
	return nil
end

-- Lane: a melee bully with bash: trades when the read allows it.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
