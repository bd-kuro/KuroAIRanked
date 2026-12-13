-- Batrider (heroes_b). Positions: 3, 4, 2.
--
-- Sticky Napalm (point 600, 375, 4 s cd, cheap): stacking slow / turn slow; every hit and spell on a stacked unit
--   burns more. Strong use: stacks on the lane hero before a trade, on the fight target before Flamebreak, on waves
--   and camps; weak use: spammed with nobody to hit afterwards.
-- Flamebreak (point 1300, 400, cast point 0.2): knockback, 0.5 s stun, burn. Strong use: a channel stop, a chaser
--   knocked away, two heroes in the circle; weak use: knocking the target away from his own team-mates' reach.
-- Firefly (no target, 15 s): flying and a burning trail. Strong use: the escape over trees and cliffs, the drag after
--   Lasso, farming camps; weak use: popped standing still.
-- Flaming Lasso (ult, unit 200): drags the target behind him for 2.25-3.25 s. Strong use: blink onto their core /
--   the isolated hero, Lasso, then fly back into his team (or under his tower); weak use: lasso the nearest tank, or
--   drag the target toward its own team.
-- Smoldering Resin (innate). Combos: Napalm x2 -> blink -> Lasso -> Firefly -> drag to the team -> Flamebreak.
-- Roles: pos 3 / 4 play blink-Lasso pickoffs; pos 2 harasses with Napalm and ganks.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_batrider"

local NAPALM, BREAK, FIREFLY, LASSO = "batrider_sticky_napalm", "batrider_flamebreak", "batrider_firefly", "batrider_flaming_lasso"
H.spells = { [NAPALM] = { manual = true }, [BREAK] = { manual = true }, [FIREFLY] = { manual = true }, [LASSO] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 }, item_force_staff = { mode = "escape" } }

-- the hero to lasso: their most valuable hero in reach, better if few of his team-mates are near him
function H.LassoTarget(ctx, list)
	if L.Sloppy(ctx, "lassonear", 0.8, 8) then return list[1] end
	local best, bv
	for _, v in ipairs(list) do
		local val = (v.dmg or 50) / math.max(0.3, v.aps or 1.6) + (v.level or 1) * 4
		val = val / (1 + 0.5 * (#L.Foes(ctx, 900, v.loc) - 1))
		if bv == nil or val > bv then best, bv = v, val end
	end
	return best
end

-- where to drag: his team-mates, else his tower / base (ctx.safe)
local function dragTo(ctx)
	local allies = L.Allies(ctx, 2500)
	if allies[1] ~= nil then return allies[1].loc end
	return ctx.safe or ctx.base
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1600)
	local hm = L.Mem(ctx)
	local t = GameTime()

	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == LASSO and (hm.lassoAt == nil or lc.at > hm.lassoAt) then hm.lassoAt = lc.at end
	-- 0. just lassoed: Firefly for the drag (no cast point, he keeps moving)
	if hm.lassoAt ~= nil and t - hm.lassoAt < 3 and Cast.Ready(ctx, FIREFLY) then
		return L.O(FIREFLY, "self", "firefly drag", 0.8, { instant = true })
	end

	-- 1. Flamebreak: channels, the chaser
	if Cast.Ready(ctx, BREAK) and #foes > 0 then
		local range = Cast.Range(ctx, BREAK)
		for _, v in ipairs(L.Foes(ctx, range + 200)) do
			if L.Channeling(v) and not L.Immune(v) then return L.O(BREAK, "point", "flamebreak channel", 0.92, { loc = v.loc }) end
		end
		if sit == "retreat" and me.lastHitByHero < 2 then
			local v = foes[1]
			if v ~= nil and L.Dist(ctx, v) < 700 then
				-- land it a little past him so the knockback throws him away from Bat
				return L.O(BREAK, "point", "flamebreak chaser", 0.86, { loc = U.toward(me.loc, v.loc, L.Dist(ctx, v) - 120) })
			end
		end
	end
	-- 2. Firefly out
	if sit == "retreat" and Cast.Ready(ctx, FIREFLY) and #L.Foes(ctx, 900) > 0 and (me.lastHitByHero < 3 or ctx.danger > 0.6) then
		return L.O(FIREFLY, "self", "firefly out", 0.88, { instant = true })
	end

	if sit == "fight" or sit == "gank" then
		-- 3. Lasso (blink first) on their core / the isolated hero
		if Cast.Ready(ctx, LASSO) and (F.shouldFight or F.odds > 0.5) then
			local range = Cast.Range(ctx, LASSO)
			local blink = L.Blink(ctx)
			local reach = range + 150 + (blink and 1150 or 0)
			local cands = L.Foes(ctx, reach)
			local v = (#cands > 0) and H.LassoTarget(ctx, cands) or nil
			if v ~= nil and U.seen(v.unit) then
				local d = L.Dist(ctx, v)
				if d <= range + 150 then return L.O(LASSO, "target", "lasso", 0.9, { target = v }) end
				if blink ~= nil then return L.O(blink, "point", "blink lasso", 0.9, { loc = U.toward(me.loc, v.loc, math.min(1150, d - 80)), instant = true }) end
			end
		end
		-- 4. Napalm stacks on the target, Flamebreak on two
		if Cast.Ready(ctx, BREAK) and F.shouldFight then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, BREAK) + 300), 340, Cast.Range(ctx, BREAK))
			if loc ~= nil and n >= 2 then return L.O(BREAK, "point", "flamebreak " .. n, 0.78, { loc = loc }) end
		end
		if Cast.Ready(ctx, NAPALM) and F.target ~= nil and F.target.live and F.target.loc ~= nil and L.Dist(ctx, F.target) <= Cast.Range(ctx, NAPALM) + 150 then
			local loc = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, NAPALM) + 300), 330, Cast.Range(ctx, NAPALM)) or F.target.loc
			return L.O(NAPALM, "point", "napalm", 0.6, { loc = loc })
		end
	end

	-- 5. lane: Napalm the hero (cheap) with the wave
	if sit == "lane" and Cast.Ready(ctx, NAPALM) and me.manaPct > L.Est(ctx, "napalmlane", 0.4) then
		local v = L.Foes(ctx, Cast.Range(ctx, NAPALM) + 200)[1]
		if v ~= nil then return L.O(NAPALM, "point", "napalm harass", 0.45, { loc = v.loc, walk = false, clamp = true }) end
	end

	-- 6. farm: Napalm the camp / wave
	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, NAPALM) or ctx.me.manaPct < 0.35 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	local loc, n = Cast.BestAoE(ctx, units, 330, Cast.Range(ctx, NAPALM))
	if loc ~= nil and n >= 3 then return L.O(NAPALM, "point", "napalm farm " .. n, 0.3, { loc = loc }) end
	return nil
end

-- After a Lasso: drag the target toward his team (a hold-still-and-walk intent). A weak Batrider forgets where to go
-- and just walks back the way he came.
function H.Propose(ctx, out)
	local hm = L.Mem(ctx)
	local lc = ctx.mem.lastCast
	if lc ~= nil and lc.name == LASSO and (hm.lassoAt == nil or lc.at > hm.lassoAt) then hm.lassoAt = lc.at end
	if hm.lassoAt == nil or GameTime() - hm.lassoAt > Cast.Val(ctx, LASSO, "duration") then return end
	local to = dragTo(ctx)
	if to == nil then return end
	if not L.Knows(ctx, "lassodrag", 0.35) then to = ctx.safe or to end
	out[#out + 1] = { kind = "custom", score = 0.92, src = "hero", ttl = 0.4, urgent = true, why = "lasso drag", modeKind = "attack",
		act = function(c, it) return c.act.move(to, "lasso drag") end }
end
return H
