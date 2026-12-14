-- Legion Commander (heroes1). Position: 3 (and 1).
--
-- Overwhelming Odds (no target, 600 around her, damage + brief slow): waves and camps (her farm), damage at the
--   start of a fight, the lane last hits on a group.
-- Press the Attack (ally unit 700, strong dispel, move speed, regen 5 s): the save of a stunned / silenced / rooted
--   team-mate, herself before a Duel or when held, regen after a trade.
-- Moment of Courage (passive). Outfight Them (innate, passive).
-- Duel (unit 200, both attack each other 4-5 s, the target cannot cast, no items for either; the winner gets damage):
--   the pick she can win: her damage over the duel beats the target's effective hp (with team-mates hitting it),
--   and its damage on her does not. Press the Attack first, Blade Mail / BKB around it; with a blink: blink -> Duel.
--   A strong LC reads the duel (a target she cannot kill is left alone); a weak one duels whoever is closest.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_legion_commander"

local ODDS, PRESS, DUEL = "legion_commander_overwhelming_odds", "legion_commander_press_the_attack", "legion_commander_duel"
H.spells = { [ODDS] = { manual = true }, [PRESS] = { manual = true }, [DUEL] = { manual = true }, legion_commander_intimidate = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 1 }, item_blade_mail = { mode = "duel" } }

-- would she win a Duel on v? (her hits + team-mates' vs its effective hp; its hits vs hers)
function H.DuelWin(ctx, v)
	local dur = Cast.Val(ctx, DUEL, "duration")
	if dur <= 0 then dur = 4 end
	local mine = L.Dps(ctx, v) * dur
	for _, a in ipairs(L.Allies(ctx, 900, v.loc)) do mine = mine + 60 * dur * math.max(0.5, (a.level or 1) / 10) end
	local theirs = ((v.dmg or 60) / math.max(0.4, v.aps or 1.5)) * dur * 0.8
	return L.Est(ctx, "duel" .. v.pid, mine) >= L.Hp(v) and theirs < ctx.me.hp * 0.9
end

local function held(u)
	if u == nil then return false end
	local s1, a = pcall(u.IsStunned, u)
	local s2, b = pcall(u.IsSilenced, u)
	local s3, c = pcall(u.IsRooted, u)
	local s4, d = pcall(u.IsHexed, u)
	return (s1 and a) or (s2 and b) or (s3 and c) or (s4 and d)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1400)

	-- queued: Duel right after the blink
	if hm.duelOn ~= nil and t < (hm.duelTill or 0) then
		local v = L.Fresh(ctx, hm.duelOn)                 -- kept from the blink frame: re-read live (point 9)
		if v == nil then
			hm.duelOn = nil
		elseif Cast.Ready(ctx, DUEL) and Cast.InRange(ctx, DUEL, v, 60) then
			hm.duelOn = nil
			return L.O(DUEL, "target", "duel after blink", 0.95, { target = v.unit, instant = true })
		end
	end

	-- Press the Attack: a held team-mate (strong dispel), or herself when held / hurt after a trade
	if Cast.Ready(ctx, PRESS) then
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, PRESS) + 100)) do
			if held(a.unit) and #L.Foes(ctx, 800, a.loc) > 0 then return L.O(PRESS, "target", "press save", 0.9, { target = a.unit }) end
		end
		if (me.silenced or me.rooted) and #foes > 0 then return L.O(PRESS, "target", "press self", 0.88, { target = ctx.bot, instant = true }) end
	end

	-- Duel: the pick she wins
	if Cast.Ready(ctx, DUEL) and (sit == "fight" or sit == "lane") and #foes > 0 then
		local best
		for _, v in ipairs(L.Foes(ctx, 1300)) do
			if not v.unit:IsInvulnerable() and (H.DuelWin(ctx, v) or L.Sloppy(ctx, "duelany", 0.7, 6)) then
				if best == nil or L.Hp(v) < L.Hp(best) then best = v end
			end
		end
		if best ~= nil then
			local d = L.Dist(ctx, best)
			-- Press the Attack on herself first (a strong LC's habit)
			if Cast.Ready(ctx, PRESS) and d < 1300 and L.Knows(ctx, "pressfirst", 0.45) and not hm.pressedAt then
				hm.pressedAt = t
				return L.O(PRESS, "target", "press before duel", 0.85, { target = ctx.bot })
			end
			if hm.pressedAt and t - hm.pressedAt > 6 then hm.pressedAt = nil end
			if Cast.InRange(ctx, DUEL, best, 40) then
				hm.pressedAt = nil
				return L.O(DUEL, "target", "duel", 0.92, { target = best.unit })
			end
			local blink = L.Blink(ctx)
			if blink ~= nil and d < 1200 + 150 then
				hm.duelOn, hm.duelTill = best, t + 1.0
				return L.O(blink, "point", "blink duel", 0.9, { loc = U.toward(best.loc, me.loc, 80), instant = true, clamp = true })
			end
			if sit == "fight" and d < 500 then return L.O(DUEL, "target", "duel walk", 0.8, { target = best.unit }) end
		end
	end

	-- Overwhelming Odds
	if Cast.Ready(ctx, ODDS) then
		local r = Cast.Radius(ctx, ODDS) - 50
		local heroes = #L.Foes(ctx, r)
		local creeps = L.CountAt(ctx.creeps.enemy, me.loc, r) + L.CountAt(ctx.creeps.neutral or {}, me.loc, r)
		if sit == "fight" and heroes >= 1 and (F.shouldFight or F.targetWhy == "kill") then return L.O(ODDS, "self", "odds fight", 0.6) end
		if (sit == "farm" or sit == "push") and heroes == 0 and creeps >= 3 and me.manaPct > 0.35 then return L.O(ODDS, "self", "odds farm " .. creeps, 0.4) end
		if sit == "lane" and heroes >= 1 and creeps >= 3 and me.manaPct > L.Est(ctx, "om", 0.6) then return L.O(ODDS, "self", "odds lane", 0.5) end
	end
	return nil
end
return H
