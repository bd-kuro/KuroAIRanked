-- Venomancer (heroes2). Position: 4 / 5 (and 3).
--
-- Venomous Gale (point 800, a 125-wide line at 1200/s, 18-21 s cd): 25-100 damage, then ticks and a 35-50% slow
--   for 15 s. Strong use: through two heroes, on a runner (the slow wins chases), led on a moving target; weak use: a
--   lane harass that leaves no Gale for the gank, thrown at a juking hero.
-- Snakebite (unit 600-750, 7.42, values read from the files): a nuke with damage over 6 s. Strong use: harass and the
--   finish. (Latent Poison, the facet version, is handled the same way: the stun at the end on the fight target.)
-- Plague Ward (point 850, 5 s cd, cheap): a ward that shoots for 40 s. Strong use: in lane on the enemy hero / to
--   deny and last-hit, in fights next to the heroes, to push and farm; weak use: never placed.
-- Poison Sting (innate passive).
-- Noxious Plague (ultimate, unit 900): 150-250 damage, then a debuff that slows enemies within 700 of the target and
--   spreads. Strong use: on the hero in the middle of their team (the aura slows them all); weak use: on a lone hero
--   at the edge.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_venomancer"

local GALE, BITE, WARD, PLAGUE, LATENT = "venomancer_venomous_gale", "venomancer_snakebite", "venomancer_plague_ward",
	"venomancer_noxious_plague", "venomancer_latent_poison"
H.spells = { [GALE] = { manual = true }, [BITE] = { manual = true }, [WARD] = { manual = true }, [PLAGUE] = { manual = true },
	[LATENT] = { manual = true } }
H.items = { item_force_staff = { mode = "save" }, item_glimmer_cape = { mode = "save" } }

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Noxious Plague on the hero with the most of his team around him
	if Cast.Ready(ctx, PLAGUE) and go and #foes > 0 then
		local r = Cast.Val(ctx, PLAGUE, "debuff_radius")
		if r <= 0 then r = 700 end
		local best, bn
		for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, PLAGUE) + 150)) do
			if not L.Immune(w) then
				local n = #L.Foes(ctx, r, w.loc)
				if bn == nil or n > bn then best, bn = w, n end
			end
		end
		if best ~= nil and (bn >= 2 or L.Kills(ctx, "np" .. best.pid, Cast.Damage(ctx, PLAGUE, best) + L.Dps(ctx, best) * 2, best, 1)
			or L.Sloppy(ctx, "plagueone", 0.6, 10)) then
			return L.O(PLAGUE, "target", "plague " .. bn, 0.85, { target = best.unit })
		end
	end

	-- 2. Gale: through two, the runner, the kill; harass only with mana for another
	if Cast.Ready(ctx, GALE) and #foes > 0 then
		local range = Cast.Range(ctx, GALE)
		local w = Cast.Val(ctx, GALE, "radius")
		if w <= 0 then w = 125 end
		local endp, n = Cast.BestLine(ctx, L.Foes(ctx, range + 100), w, range)
		if endp ~= nil and n >= 2 and (go or sit == "lane") then return L.O(GALE, "point", "gale " .. n, 0.75, { loc = endp }) end
		if v ~= nil and L.Dist(ctx, v) < range + 50 and not L.Immune(v) then
			local steady = L.Steady(v) > 0.5 or L.Disabled(v) or L.Sloppy(ctx, "galejuke", 0.6, 5)
			if steady and (go or sit == "retreat") then return L.O(GALE, "point", "gale", 0.7, { target = v.unit, aim = "lead" }) end
			if steady and sit == "lane" and me.manaPct > L.Est(ctx, "galemana", 0.65) then return L.O(GALE, "point", "gale harass", 0.45, { target = v.unit, aim = "lead", walk = false }) end
		end
	end

	-- 3. Snakebite / Latent Poison: the finish, the fight target, lane harass
	for _, name in ipairs({ BITE, LATENT }) do
		if Cast.Ready(ctx, name) and #foes > 0 then
			local range = Cast.Range(ctx, name) + 100
			for _, w in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(w) and L.Kills(ctx, "bite" .. w.pid, Cast.Damage(ctx, name, w), w, 2) then
					return L.O(name, "target", "bite kill", 0.8, { target = w.unit })
				end
			end
			if v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
				if go then return L.O(name, "target", "bite", 0.65, { target = v.unit }) end
				if sit == "lane" and me.manaPct > L.Est(ctx, "bitemana", 0.5) then return L.O(name, "target", "bite harass", 0.45, { target = v.unit, walk = false }) end
			end
		end
	end

	-- 4. Plague Wards: next to the heroes in fights / lane, on the tower or the wave when pushing (cheap, always up)
	if Cast.Ready(ctx, WARD) and (me.manaPct > 0.25 or go) then
		local range = Cast.Range(ctx, WARD)
		if (go or sit == "lane" or sit == "retreat") and #foes > 0 then
			local tgt = v or foes[1]
			if L.Dist(ctx, tgt) < range + 500 and not L.Sloppy(ctx, "wardforget", 0.7, 6) then
				local spot = U.toward(me.loc, tgt.loc, math.min(range - 20, math.max(0, L.Dist(ctx, tgt) - 350)))
				if sit == "retreat" then spot = U.toward(me.loc, tgt.loc, 150) end
				return L.O(WARD, "point", "ward " .. sit, 0.5, { loc = spot, walk = false })
			end
		end
		if (sit == "push" or sit == "farm") and #foes == 0 and me.manaPct > 0.4 then
			local c = ctx.creeps.enemy[1] or (ctx.creeps.neutral or {})[1]
			if c ~= nil and U.valid(c) and U.dist(me.loc, c:GetLocation()) < range + 300 then
				return L.O(WARD, "point", "ward push", 0.3, { loc = U.toward(me.loc, c:GetLocation(), math.min(range - 20, U.dist(me.loc, c:GetLocation()) - 200)), walk = false })
			end
		end
	end
	return nil
end
return H
