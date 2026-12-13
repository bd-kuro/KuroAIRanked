-- Arc Warden (heroes_b). Positions: 2, 1.
--
-- Flux (unit 625-850, cast point 0.3): 6 s of damage and a 20-35% slow, but only while no other unit of the target's
--   side stands within 225 of it. Strong use: a hero walking alone (rotating, a support out of the lane, the runner);
--   weak use: on a hero inside his creep wave or next to a team-mate, where it does nothing.
-- Magnetic Field (point 900, 300): for 4-7 s allies inside dodge every attack from outside and attack faster. Strong use:
--   a fight against right-clickers with his team in it, a tower push; weak use: thrown on himself against casters.
-- Spark Wraith (point 2000, 375; wakes after 1.5 s, lives 16 s): the first enemy to come in gets 100-310 and a ministun.
--   Strong use: on a held or standing hero, on the path of a runner, in lane on the hero's last-hit spot, farming camps
--   from range; weak use: on a moving hero's current place (he is gone after 1.5 s).
-- Tempest Double (ult, 700): a copy for 18-24 s. The engine does not drive minions: the copy gets no orders and attacks
--   what comes near it by itself (GUESS on how much it does), so it is cast where that is worth it: a tower push or a
--   fight on top of them.
-- Runic Infusion (innate): runes give him stats.
-- Combos: Flux the lone hero -> Spark Wraith on him once he is slowed -> Magnetic Field over the team in the fight.
-- Roles: pos 2 harasses with Wraiths and Flux and pushes towers with Field + Double; pos 1 farms with Wraiths on camps.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_arc_warden"

local FLUX, FIELD, WRAITH, DOUBLE = "arc_warden_flux", "arc_warden_magnetic_field", "arc_warden_spark_wraith", "arc_warden_tempest_double"
H.spells = { [FLUX] = { manual = true }, [FIELD] = { manual = true }, [WRAITH] = { manual = true }, [DOUBLE] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_manta = { mode = "dodge" } }

-- Is v alone for Flux (no unit of its side in 225)? What a player sees: its creeps and team-mates around it.
function H.Alone(ctx, v)
	local r = Cast.Val(ctx, FLUX, "search_radius")
	if r <= 0 then r = 225 end
	for _, w in ipairs(L.Foes(ctx, r + 50, v.loc)) do if w ~= v and U.dist(w.loc, v.loc) <= r then return false end end
	if L.CountAt(ctx.creeps.enemy, v.loc, r) > 0 then return false end
	return true
end

-- where to drop a Wraith for v: a held / standing hero where he is; a moving one ahead on his path (1.5 s wake-up)
local function wraithSpot(ctx, v)
	if L.Disabled(v) or L.Rooted(v) then return v.loc end
	if L.Knows(ctx, "wraithlead", 0.35) then
		local p = Cast.Lead(ctx, v, 0, 1.7)
		if p ~= nil then return p end
	end
	return v.loc
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 2000)

	-- 1. Flux the lone hero (the target, the runner, a support walking alone)
	if Cast.Ready(ctx, FLUX) and (sit == "fight" or sit == "gank" or sit == "lane" or sit == "retreat") then
		local range = Cast.Range(ctx, FLUX)
		local v = F.target
		if sit == "retreat" or v == nil or not v.live then v = foes[1] end
		if v ~= nil and v.live and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= range + 50 then
			local alone = H.Alone(ctx, v) or L.Sloppy(ctx, "fluxwave", 0.8, 6)
			local want = (sit == "fight" or sit == "gank") and F.shouldFight
			if sit == "lane" then want = me.manaPct > L.Est(ctx, "fluxlane", 0.5) end
			if sit == "retreat" then want = me.lastHitByHero < 2 end
			if alone and want then return L.O(FLUX, "target", "flux", 0.75, { target = v, walk = sit ~= "lane" }) end
		end
	end

	-- 2. Magnetic Field over the team against right-clickers
	if Cast.Ready(ctx, FIELD) and sit == "fight" and F.shouldFight then
		local hitters = 0
		for _, v in ipairs(L.Foes(ctx, 900)) do
			local hd = L.HeroData[v.name or ""]
			if hd ~= nil and hd.attr ~= "int" then hitters = hitters + 1 end
		end
		if hitters >= 1 and (me.lastHitByHero < 1.5 or #L.Allies(ctx, 300) >= 1) then
			local pts = { ctx.bot }
			for _, a in ipairs(L.Allies(ctx, 900)) do pts[#pts + 1] = a.unit end
			local loc = Cast.BestAoE(ctx, pts, 250, Cast.Range(ctx, FIELD)) or me.loc
			return L.O(FIELD, "point", "magnetic field", 0.7, { loc = loc })
		end
	end

	-- 3. Spark Wraith on heroes: held / standing / on the runner's path; lane harass on the hero
	if Cast.Ready(ctx, WRAITH) and #foes > 0 then
		local range = Cast.Range(ctx, WRAITH)
		for _, v in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(v) then
				local good = L.Disabled(v) or L.Rooted(v) or L.Steady(v) > 0.9
				if (sit == "fight" or sit == "gank" or sit == "retreat") or (sit == "lane" and me.manaPct > L.Est(ctx, "wraithlane", 0.4)) then
					if good or (sit ~= "lane") then return L.O(WRAITH, "point", "spark wraith", 0.65, { loc = wraithSpot(ctx, v) }) end
				end
			end
		end
	end

	-- 4. Tempest Double: on top of a fight, or a tower push
	if Cast.Ready(ctx, DOUBLE) then
		local tw = ctx.towers and ctx.towers.enemy
		local pushing = (sit == "push") and tw ~= nil and U.valid(tw) and U.dist(me.loc, tw:GetLocation()) < 900
		local fighting = sit == "fight" and F.shouldFight and #L.Foes(ctx, 700) >= 1
		if (pushing or fighting) and L.Knows(ctx, "double", 0.25) then
			return L.O(DOUBLE, "point", pushing and "double push" or "double fight", 0.6, { loc = U.toward(me.loc, (pushing and tw:GetLocation()) or foes[1].loc, 150) })
		end
	end

	-- 5. farm: Wraiths on camps / waves
	if (sit == "farm" or sit == "push") and #L.Foes(ctx, 1300) == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, WRAITH) or ctx.me.manaPct < 0.4 or #L.Foes(ctx, 1300) > 0 then return nil end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
	if #units < 2 then return nil end
	local loc, n = Cast.BestAoE(ctx, units, 300, Cast.Range(ctx, WRAITH))
	if loc ~= nil and n >= 2 then return L.O(WRAITH, "point", "wraith farm " .. n, 0.3, { loc = loc }) end
	return nil
end

-- Lane: a long-range mid who harasses with right-clicks.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
