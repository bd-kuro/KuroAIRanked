-- Centaur Warrunner (heroes_c). Position: 3 (also 4).
--
-- Hoof Stomp (no target, 325 around, 0.5 s wind-up, 12-18 s cd): 70-280 damage and a 1.6-2.2 s stun. Strong use: with
--   a blink onto two or more, when the target cannot walk out in the wind-up (close, slowed, held), the channel
--   interrupt, the peel off a team-mate; weak use: at the edge of the radius (they walk out in the 0.5 s), or on one
--   hero in lane for harass.
-- Double Edge (unit 175, 3.5 s cd, no mana): 120-330 + 60-135% of his strength to the target and 220 around it, and
--   the same to himself. Strong use: the nuke in fights and the finish, lane trades while his hp is high, camps;
--   weak use: at low hp (it kills him), or in lane when he is losing the trade.
-- Retaliate (passive): damage back to attackers.
-- Mount / Work Horse (shard / scepter, ally): carries a team-mate; not cast here (GUESS on its use, left out).
-- Stampede (ultimate, 90-100 s cd): his team runs at max speed through units for 3.5-4.5 s and slows (100%) the
--   enemies they run through. Strong use: the team engages from far (the catch), the team escapes a lost fight / a
--   gank on a team-mate; weak use: alone, or after the fight is over.
-- Horsepower (innate passive).
-- Combos: blink -> Stomp -> Double Edge; Stampede -> run in -> Stomp.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_centaur"

local STOMP, EDGE, RET, WORK, MOUNT, STAMP = "centaur_hoof_stomp", "centaur_double_edge", "centaur_return", "centaur_work_horse",
	"centaur_mount", "centaur_stampede"
H.spells = { [STOMP] = { manual = true }, [EDGE] = { manual = true }, [WORK] = { manual = true }, [MOUNT] = { manual = true },
	[STAMP] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function stompR(ctx)
	local r = Cast.Val(ctx, STOMP, "radius")
	return r > 0 and r or 325
end
-- does the hero stay inside the stomp through the wind-up? (distance he can walk in it vs the edge)
local function staysIn(ctx, v, r)
	if L.Disabled(v) or L.Rooted(v) then return L.Dist(ctx, v) <= r end
	local wind = Cast.Val(ctx, STOMP, "windup_time")
	if wind <= 0 then wind = 0.5 end
	local walk = (v.ms or 300) * wind
	return L.Dist(ctx, v) + walk * 0.6 <= r
end
local function edgeSelf(ctx)
	local base = Cast.Val(ctx, EDGE, "edge_damage")
	local pct = Cast.Val(ctx, EDGE, "strength_damage")
	local ok, str = pcall(ctx.bot.GetAttributeValue, ctx.bot, ATTRIBUTE_STRENGTH or 0)
	str = (ok and type(str) == "number") and str or 30
	return Cast.Resist(ctx.bot, base + str * pct / 100, "magical")
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	local r = stompR(ctx)

	-- 0. the stomp after a blink
	if hm.stompTill ~= nil and t < hm.stompTill and Cast.Ready(ctx, STOMP) and #L.Foes(ctx, r - 20) > 0 then
		hm.stompTill = nil
		return L.O(STOMP, "self", "stomp after blink", 0.93, { instant = true })
	end

	-- 1. Stomp: channels, the heroes who stay in through the wind-up, the peel
	if Cast.Ready(ctx, STOMP) and #foes > 0 then
		local inR = L.Foes(ctx, r)
		for _, w in ipairs(inR) do if L.Channeling(w) then return L.O(STOMP, "self", "stomp channel", 0.93) end end
		local held = 0
		local sloppy = L.Sloppy(ctx, "stompedge", 0.7, 5)
		for _, w in ipairs(inR) do if not L.Immune(w) and (staysIn(ctx, w, r) or sloppy) then held = held + 1 end end
		if held > 0 and (go or sit == "retreat") then return L.O(STOMP, "self", "stomp " .. held, 0.86) end
		local a = Fight.Save(ctx)
		if held > 0 and a ~= nil and a.loc ~= nil and U.dist(a.loc, me.loc) < 700 then return L.O(STOMP, "self", "stomp peel", 0.88) end
		if held > 0 and sit == "lane" and L.Sloppy(ctx, "stomplane", 0.5, 10) then return L.O(STOMP, "self", "stomp harass", 0.45) end
		-- blink onto the clump
		local blink = L.Blink(ctx)
		if blink ~= nil and go then
			local heroes = L.Foes(ctx, 1150 + r)
			local loc, n = Cast.BestAoE(ctx, heroes, r - 80, 1150)
			local want = (#heroes >= 2 and L.Knows(ctx, "stomp2", 0.45)) and 2 or 1
			if loc ~= nil and n >= want and U.dist(me.loc, loc) > r then
				hm.stompTill = t + 1.0
				return L.O(blink, "point", "blink stomp " .. n, 0.9, { loc = loc, instant = true })
			end
		end
	end

	-- 2. Stampede: the team catches them from far, or runs from a lost fight
	if Cast.Ready(ctx, STAMP) then
		local team = L.Allies(ctx, 1500)
		if go and #team >= 1 and v ~= nil and L.Dist(ctx, v) > 600 and L.Dist(ctx, v) < 2200 then
			return L.O(STAMP, "self", "stampede in", 0.82)
		end
		if (sit == "retreat" or (sit == "fight" and F.shouldLeave)) and #foes > 0 then
			local saveA = Fight.Save(ctx)
			if (#team >= 1 and (saveA ~= nil or F.shouldLeave)) or me.hpPct < 0.3 then return L.O(STAMP, "self", "stampede out", 0.85) end
		end
		if go and #team == 0 and L.Sloppy(ctx, "stampalone", 0.5, 10) then return L.O(STAMP, "self", "stampede alone", 0.5) end
	end

	-- 3. Double Edge: fights and the finish, lane trades at high hp, camps
	if Cast.Ready(ctx, EDGE) then
		local selfDmg = edgeSelf(ctx)
		local safe = me.hp > selfDmg * L.Est(ctx, "edgeself", 2.2) or L.Sloppy(ctx, "edgelow", 0.6, 6)
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, EDGE) + 250)) do
			if L.Kills(ctx, "edgekill" .. w.pid, Cast.Damage(ctx, EDGE, w), w, 0.4) and me.hp > selfDmg + 50 then
				return L.O(EDGE, "target", "edge kill", 0.9, { target = w.unit })
			end
		end
		if safe and go and v ~= nil and L.Dist(ctx, v) < 500 then return L.O(EDGE, "target", "edge", 0.7, { target = v.unit }) end
		if safe and sit == "lane" and v ~= nil and me.hpPct > 0.6 and F.odds > 0.45 and L.Dist(ctx, v) < 300 then
			return L.O(EDGE, "target", "edge harass", 0.5, { target = v.unit, walk = false })
		end
		if safe and sit == "farm" and #foes == 0 and me.hpPct > 0.6 then
			local cr = L.CreepsAt(ctx, me.loc, 300)
			if #cr >= 2 then return L.O(EDGE, "target", "edge farm", 0.35, { target = cr[1] }) end
		end
	end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end
return H
