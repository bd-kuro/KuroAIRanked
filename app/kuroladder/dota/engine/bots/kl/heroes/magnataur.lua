-- Magnus (heroes1). Positions: 3, 2.
--
-- Shockwave (unit 1200 line, damage, pulls a little, slows): lane harass and wave clears, the finish on a runner.
-- Empower (ally unit 800, cleave + damage 30-39 s): kept on the right-click core (or on Magnus when he farms); a weak
--   Magnus forgets it.
-- Skewer (point 800-1100): drags the heroes he goes through to the end point. After a Reverse Polarity (or alone on a
--   hero next to him) he skewers them toward his team or his tower; as an escape, away from them.
-- Reverse Polarity (430 in front of him, pulls and stuns 2.5-3.5 s; pierces BKB): the teamfight. With a blink onto the
--   spot with the most heroes (two for a strong Magnus, three when three can be had); then Skewer home.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_magnataur"

local WAVE, EMP, SKEWER, RP = "magnataur_shockwave", "magnataur_empower", "magnataur_skewer", "magnataur_reverse_polarity"
H.spells = { [WAVE] = { manual = true }, [EMP] = { manual = true }, [SKEWER] = { manual = true }, [RP] = { manual = true },
	magnataur_horn_toss = { manual = true }, magnataur_greater_shockwave = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function rpR(ctx)
	local r = Cast.Val(ctx, RP, "pull_radius")
	return r > 0 and r or 430
end
local function hasEmp(u)
	local ok, v = pcall(u.HasModifier, u, "modifier_magnataur_empower")
	return ok and v == true
end
-- where to skewer them: our team, else our tower, else our base
local function home(ctx)
	local allies = L.Allies(ctx, 1600)
	if #allies > 0 then
		local x, y = 0, 0
		for _, a in ipairs(allies) do x, y = x + a.loc.x, y + a.loc.y end
		return Vector(x / #allies, y / #allies, 0)
	end
	local tw = ctx.towers and ctx.towers.ally
	if tw ~= nil and U.valid(tw) then return tw:GetLocation() end
	return ctx.base
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local r = rpR(ctx)
	local foes = L.Foes(ctx, 1500)

	-- queued: RP right after the blink, Skewer home after RP
	if hm.next ~= nil and t < hm.nextTill and t >= (hm.nextAt or 0) then
		local n = hm.next
		hm.next = nil
		if n == RP and Cast.Ready(ctx, RP) and #L.Foes(ctx, r) > 0 then
			if Cast.Ready(ctx, SKEWER) and L.Knows(ctx, "rpskewer", 0.45) then hm.next, hm.nextTill, hm.nextAt = SKEWER, t + 2.5, t + 0.4 + ctx.P.comboGap end
			return L.O(RP, "self", "rp after blink", 0.95, { instant = true })
		end
		if n == SKEWER and Cast.Ready(ctx, SKEWER) then
			local to = home(ctx)
			if to ~= nil then return L.O(SKEWER, "point", "skewer home", 0.9, { loc = U.toward(me.loc, to, Cast.Val(ctx, SKEWER, "range")), clamp = true, instant = true }) end
		end
	end

	if sit == "fight" and (F.shouldFight or F.targetWhy == "kill") and #foes > 0 then
		-- RP where he stands, or blink -> RP
		if Cast.Ready(ctx, RP) then
			local inR = L.Foes(ctx, r - 40)
			if #inR >= 2 or (#inR >= 1 and L.Sloppy(ctx, "rpone", 0.5, 8)) then
				if Cast.Ready(ctx, SKEWER) and L.Knows(ctx, "rpskewer", 0.45) then hm.next, hm.nextTill, hm.nextAt = SKEWER, t + 2.5, t + 0.4 + ctx.P.comboGap end
				return L.O(RP, "self", "rp " .. #inR, 0.9)
			end
			local blink = L.Blink(ctx)
			if blink ~= nil then
				local heroes = L.Foes(ctx, 1200 + r)
				local loc, n = Cast.BestAoE(ctx, heroes, r - 60, 1150)
				local want = (#heroes >= 3 and L.Knows(ctx, "rp3", 0.7)) and 3 or 2
				if L.Sloppy(ctx, "blinkone", 0.6, 6) then want = 1 end
				if loc ~= nil and n >= want and U.dist(me.loc, loc) > r then
					hm.next, hm.nextTill, hm.nextAt = RP, t + 1.0, t + 0.05 + ctx.P.comboGap
					return L.O(blink, "point", "blink rp " .. n, 0.92, { loc = loc, instant = true })
				end
			end
		end
		-- Shockwave on the focus
		local v = F.target
		if Cast.Ready(ctx, WAVE) and v ~= nil and v.unit ~= nil and not L.Immune(v) and Cast.InRange(ctx, WAVE, v, 0) then
			return L.O(WAVE, "target", "shockwave focus", 0.65, { target = v.unit })
		end
	end
	if sit == "retreat" and Cast.Ready(ctx, SKEWER) and #L.Foes(ctx, 900) > 0 and ctx.safe ~= nil then
		return L.O(SKEWER, "point", "skewer out", 0.88, { loc = U.toward(me.loc, ctx.safe, 1000), clamp = true, walk = false })
	end
	-- Empower kept on the core (or himself when farming)
	if Cast.Ready(ctx, EMP) and sit ~= "retreat" and not L.Sloppy(ctx, "noemp", 0.7, 30) then
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, EMP) + 100)) do
			if a.unit ~= nil and (a.pos or 5) <= 2 and not hasEmp(a.unit) then return L.O(EMP, "target", "empower core", 0.45, { target = a.unit, walk = false }) end
		end
		if not hasEmp(ctx.bot) and (sit == "farm" or sit == "push" or sit == "fight") then return L.O(EMP, "target", "empower self", 0.4, { target = ctx.bot }) end
	end
	-- Shockwave in lane / for waves
	if Cast.Ready(ctx, WAVE) and sit == "lane" and me.manaPct > L.Est(ctx, "sw", 0.6) and ctx.danger < 0.9 then
		local v = L.Foes(ctx, Cast.Range(ctx, WAVE))[1]
		if v ~= nil then return L.O(WAVE, "target", "shockwave harass", 0.5, { target = v.unit, walk = false }) end
	end
	if Cast.Ready(ctx, WAVE) and (sit == "push" or sit == "farm") and #foes == 0 and me.manaPct > 0.5 then
		local cs = Cast.Units(ctx, "enemy_creeps", 900)
		if #cs >= 4 then return L.O(WAVE, "target", "shockwave wave", 0.35, { target = cs[1], walk = false }) end
	end
	return nil
end
return H
