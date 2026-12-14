-- Earthshaker (heroes1). Positions: 2 (ranked), 4 and 3 in pro games.
--
-- Aftershock (passive, 350 around ES): every spell he casts stuns and hurts what is around him. Items do not. So a
-- strong ES casts his spells where they stun twice: Totem and Echo Slam next to enemies.
-- Fissure (point, 0.69 s cast point, line from ES out to its range, 225 wide, stun 1.0-1.6 s, impassable for
--   6.5-8 s): the long-range catch on a line of heroes (lead it: the cast point is long), the stun on a chaser,
--   lane kills with the partner, the wall that splits a fight. Shard: an aftershock along the line.
-- Enchant Totem (no target, 0.5 s, next hit +100..400% and +100 range; with Aghanim's a leap to a point):
--   the cheapest way to make an Aftershock next to enemies, then the big hit. In lane: harass when the hero stands
--   close, the ranged creep last hit.
-- Echo Slam (no target, 700): initial damage plus echoes from every enemy unit in range (two per real hero), so it
--   is for clumps, creeps included. The signature: blink -> Echo Slam -> Totem -> Fissure, each spell adding an
--   Aftershock. A strong ES waits for the blink that catches two or three; a weak one blinks onto one hero, or
--   slams with nobody in Aftershock range.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_earthshaker"

local FIS, TOTEM, AFTER, ECHO = "earthshaker_fissure", "earthshaker_enchant_totem", "earthshaker_aftershock", "earthshaker_echo_slam"
H.spells = { [FIS] = { manual = true }, [TOTEM] = { manual = true }, [ECHO] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function afterR(ctx)
	local r = Cast.Val(ctx, AFTER, "aftershock_range")
	return r > 0 and r or 350
end

-- Echo Slam damage on each hero around `loc` (estimate: initial + echoes of every other enemy unit in 700)
local function echoDmg(ctx, loc, nHeroes, nCreeps)
	local init = Cast.Val(ctx, ECHO, "echo_slam_initial_damage")
	local echo = Cast.Val(ctx, ECHO, "echo_slam_echo_damage")
	return (init + echo * (2 * math.max(0, nHeroes - 1) + nCreeps)) * 0.75
end
H.EchoDmg = echoDmg

local function unitsAround(ctx, loc, r)
	local nh = #L.Foes(ctx, r, loc)
	local nc = L.CountAt(ctx.creeps.enemy, loc, r) + L.CountAt(ctx.creeps.neutral or {}, loc, r)
	return nh, nc
end

-- a sequence in progress (blink -> echo -> totem -> fissure): the next step, cast as soon as the gap allows
local function seqStep(ctx)
	local hm = L.Mem(ctx)
	local q = hm.seq
	if q == nil then return nil end
	local t = GameTime()
	if t > hm.seqTill then hm.seq = nil return nil end
	if t < (hm.seqNext or 0) then return nil end
	while q[1] ~= nil do
		local name = q[1]
		table.remove(q, 1)
		if Cast.Ready(ctx, name) then
			hm.seqNext = t + ctx.P.comboGap
			if name == FIS then
				local v = L.Foes(ctx, Cast.Range(ctx, FIS))[1]
				if v ~= nil then return L.O(FIS, "point", "seq fissure", 0.85, { target = v, aim = "lead", instant = true }) end
			else
				if #L.Foes(ctx, afterR(ctx) + 100) > 0 or name == ECHO then return L.O(name, "self", "seq " .. name:sub(13), 0.88, { instant = true }) end
			end
		end
	end
	hm.seq = nil
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local step = seqStep(ctx)
	if step ~= nil then return step end
	local ar = afterR(ctx)
	local foes = L.Foes(ctx, 1700)

	-- 1. blink -> Echo Slam (-> Totem -> Fissure): onto the spot with the most heroes inside Aftershock range
	local blink = L.Blink(ctx)
	if sit == "fight" and blink ~= nil and Cast.Ready(ctx, ECHO) and (F.shouldFight or F.odds > 0.5) and #foes > 0 then
		local heroes = L.Foes(ctx, 1200 + ar)
		local loc, n = Cast.BestAoE(ctx, heroes, ar - 40, 1150)
		local want = 2
		if #heroes >= 3 and L.Knows(ctx, "wait3", 0.7) then want = 3 end
		if L.Sloppy(ctx, "blinkone", 0.6, 6) then want = 1 end
		if loc ~= nil and n >= want and U.dist(me.loc, loc) > 300 then
			hm.seq, hm.seqTill, hm.seqNext = { ECHO, TOTEM, FIS }, GameTime() + 3, GameTime() + 0.05 + ctx.P.comboGap
			L.Note(ctx, "blink echo " .. n)
			return L.O(blink, "point", "blink echo " .. n, 0.9, { loc = loc, instant = true })
		end
	end

	-- 2. Echo Slam where he stands: a clump, or a kill
	if Cast.Ready(ctx, ECHO) and (sit == "fight" or sit == "defend" or sit == "push") then
		local nh, nc = unitsAround(ctx, me.loc, 650)
		local nAfter = #L.Foes(ctx, ar - 30)
		local kill = false
		for _, v in ipairs(L.Foes(ctx, 650)) do
			if L.Kills(ctx, "ek" .. v.pid, echoDmg(ctx, me.loc, nh, nc), v, 0.3) then kill = true end
		end
		local good = (nh >= 2 and (nAfter >= 1 or not L.Knows(ctx, "echoclose", 0.5))) or (kill and nh >= 1)
		if sit ~= "fight" and nh < 2 then good = false end
		if good or (nh >= 1 and sit == "fight" and L.Sloppy(ctx, "echoone", 0.5, 8)) then
			hm.seq, hm.seqTill, hm.seqNext = { TOTEM, FIS }, GameTime() + 3, GameTime() + 0.6 + ctx.P.comboGap
			return L.O(ECHO, "self", "echo " .. nh .. "h " .. nc .. "c", 0.85)
		end
	end

	-- 3. Enchant Totem for the Aftershock next to enemies (and the hit)
	if Cast.Ready(ctx, TOTEM) then
		local close = L.Foes(ctx, ar - 40)
		local free = 0
		for _, v in ipairs(close) do if not L.Disabled(v) and not L.Immune(v) then free = free + 1 end end
		if free >= 1 and (sit == "fight" or (sit == "retreat" and free >= 1) or (sit == "lane" and me.manaPct > L.Est(ctx, "tm", 0.45))) then
			return L.O(TOTEM, "self", "totem shock " .. free, sit == "retreat" and 0.85 or 0.7)
		end
	end

	-- 4. Fissure
	if Cast.Ready(ctx, FIS) and #foes > 0 then
		local range = Cast.Range(ctx, FIS)
		local w = Cast.Val(ctx, FIS, "fissure_radius")
		if w <= 0 then w = 225 end
		local heroes = L.Foes(ctx, range)
		if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
			local loc, n = Cast.BestLine(ctx, heroes, w / 2 + 30, range)
			if loc ~= nil and n >= 2 then return L.O(FIS, "point", "fissure line " .. n, 0.8, { loc = loc, clamp = true }) end
			local v = F.target
			if v ~= nil and v.unit ~= nil and not L.Disabled(v) and not L.Immune(v) and L.Dist(ctx, v) <= range then
				return L.O(FIS, "point", "fissure focus", 0.75, { target = v, aim = "lead", clamp = true })
			end
		elseif sit == "retreat" then
			local v = heroes[1]
			if v ~= nil and L.Dist(ctx, v) < 900 and not L.Disabled(v) then
				return L.O(FIS, "point", "fissure chaser", 0.86, { target = v, aim = "lead", clamp = true, walk = false })
			end
		elseif sit == "lane" and ctx.danger < 0.9 then
			local loc, n = Cast.BestLine(ctx, heroes, w / 2 + 20, range)
			local kc = F.killChance or 0
			if loc ~= nil and (n >= 2 or (kc > 0.5 and #L.Allies(ctx, 900) > 0)) and me.manaPct > 0.4 then
				return L.O(FIS, "point", "fissure lane " .. n, 0.6, { loc = loc, clamp = true, walk = false })
			end
		end
	end
	return nil
end

-- Lane: melee with a strong first hit (Totem): trades when the Totem is up.
function H.Lane(ctx, plan)
	if Cast.Ready(ctx, TOTEM) then plan.harass = math.max(plan.harass or 0, 0.4) end
	return plan
end

-- Enchant Totem's charged hit for last hits (the core asks for the hit's damage)
function H.AttackBonus(ctx, target)
	local ok, has = pcall(ctx.bot.HasModifier, ctx.bot, "modifier_earthshaker_enchant_totem")
	if ok and has then return ctx.me.dmg * Cast.Val(ctx, TOTEM, "totem_damage_percentage") / 100 * 0.7 end
	return nil
end
return H
