-- Void Spirit (heroes_a). Positions: 2, 3.
--
-- Aether Remnant (vector, 850: a remnant that watches a 450 line and pulls the first hero who walks into it toward
--   itself, stun 1-1.6 s and 90-240): the catch. Strong use: placed so the hero is already in the watch line (it fires
--   at once) or on the path he must run; weak use: in open ground away from his path. Cast here with a point order
--   (GUESS: the game takes the direction from Void to the point when no vector is given; knob kl_void_remnant_point).
-- Dissimilate (no target, 1.1 s in the void, then reappears at a portal for 105-345 in 275): the disjoint and the
--   AoE. Strong use: as a stun / nuke flies at him, and onto a hero next to him; weak use: as an opener on nobody.
-- Resonant Pulse (no target, 500 ring: 60-210 and a shield that grows per hero hit): the shield he fights inside;
--   used when heroes are in the ring, or as he takes a burst. Farm: three creeps.
-- Astral Step (ult, point 800-1000, charges: dashes through, hits on his way and pops 1.25 s later for 130-330 with a
--   slow): the gap-close, the chase, the escape, a line through two. Strong use: through heroes, toward his team on the
--   way out; weak use: into their team, or every charge at once with nothing to follow.
-- Combos: Astral Step through -> Aether Remnant behind -> Pulse -> Dissimilate.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_void_spirit"

local REMNANT, DISSIM, PULSE, STEP = "void_spirit_aether_remnant", "void_spirit_dissimilate", "void_spirit_resonant_pulse", "void_spirit_astral_step"
H.spells = { [REMNANT] = { manual = true }, [DISSIM] = { manual = true }, [PULSE] = { manual = true }, [STEP] = { manual = true } }
H.items = { bkb = { minHeroes = 2 } }

local function stepMax(ctx) local d = Cast.Val(ctx, STEP, "max_travel_distance") return d > 0 and d or 800 end
local function pulseR(ctx) local r = Cast.Val(ctx, PULSE, "radius") return r > 0 and r or 500 end
-- where to put the remnant so v already stands in its watch line (Void -> point direction, v ahead of the point)
function H.RemnantSpot(ctx, v)
	local d = L.Dist(ctx, v)
	local back = math.min(220, math.max(60, d - 150))
	return U.toward(v.loc, ctx.me.loc, back)
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)

	-- 1. the escape: Astral Step toward safety
	if sit == "retreat" and Cast.Ready(ctx, STEP) and #L.Foes(ctx, 900) > 0 and ctx.safe ~= nil then
		return L.O(STEP, "point", "astral out", 0.9, { loc = U.toward(me.loc, ctx.safe, stepMax(ctx)), clamp = true })
	end
	if #foes == 0 then return nil end

	-- 2. Remnant: the catch on the target (channel, runner, fight target); a weak Void drops it where nobody walks
	if Cast.Ready(ctx, REMNANT) and U.knob("kl_void_remnant_point", 1) == 1 and (go or sit == "retreat" or sit == "lane") then
		local range = Cast.Range(ctx, REMNANT)
		local w = v
		if sit == "retreat" then w = L.Foes(ctx, 700)[1] end
		for _, x in ipairs(L.Foes(ctx, range + 300)) do if L.Channeling(x) and not L.Immune(x) then w = x end end
		if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < range + 250 then
			local ok = sit ~= "lane" or (F.killChance or 0) > 0.4
			if ok then
				local spot = H.RemnantSpot(ctx, w)
				if L.Sloppy(ctx, "remnantopen", 0.6, 6) then spot = U.toward(me.loc, w.loc, math.max(100, L.Dist(ctx, w) - 500)) end
				return L.O(REMNANT, "point", "aether remnant", 0.82, { loc = spot, clamp = true })
			end
		end
	end

	-- 3. Astral Step: through two, onto the fight target out of reach, the finish
	if Cast.Ready(ctx, STEP) and (go or sit == "lane") then
		local len = stepMax(ctx)
		local dmg = Cast.Val(ctx, STEP, "pop_damage")
		for _, w in ipairs(A.Hittable(ctx, len)) do
			if L.Kills(ctx, "step" .. w.pid, Cast.Resist(w, dmg, "magical") + L.HitDmg(ctx, w.unit), w, 1.3) and (sit ~= "lane" or (F.killChance or 0) > 0.3) then
				return L.O(STEP, "point", "astral kill", 0.86, { loc = U.toward(me.loc, w.loc, math.min(len, L.Dist(ctx, w) + 250)), clamp = true })
			end
		end
		if go and v ~= nil and not L.Immune(v) then
			local d = L.Dist(ctx, v)
			-- into their team: a weak Void steps into three; a strong one only where his team follows or two are lined
			local theirs = #L.Foes(ctx, 700, v.loc)
			local safeLand = theirs <= 2 or #L.Allies(ctx, 900, v.loc) > 0 or L.Sloppy(ctx, "stepin", 0.6, 6)
			if d > me.range + 150 and d < len + 100 and safeLand then
				return L.O(STEP, "point", "astral in", 0.78, { loc = U.toward(me.loc, v.loc, math.min(len, d + 250)), clamp = true })
			end
		end
	end

	-- 4. Resonant Pulse: heroes in the ring, or a burst on him
	if Cast.Ready(ctx, PULSE) then
		local n = #A.Hittable(ctx, pulseR(ctx) - 30)
		if n >= 1 and (go or sit == "retreat" or me.lastHitByHero < 0.8) then return L.O(PULSE, "self", "pulse " .. n, 0.72) end
		if n >= 1 and sit == "lane" and me.manaPct > L.Est(ctx, "pulsemana", 0.6) and ctx.danger < 0.8 then return L.O(PULSE, "self", "pulse lane", 0.5) end
	end

	-- 5. Dissimilate on a hero next to him (the damage), in a fight
	if Cast.Ready(ctx, DISSIM) and go then
		local r = Cast.Val(ctx, DISSIM, "damage_radius")
		if r <= 0 then r = 275 end
		local n = #A.Hittable(ctx, r - 25)
		if n >= 1 or L.Sloppy(ctx, "dissimopen", 0.5, 6) then return L.O(DISSIM, "self", "dissimilate " .. n, 0.65) end
	end
	return nil
end

-- Dissimilate (into the void) as a disable or big nuke flies at him; Astral Step out of a line
function H.Dodge(ctx, th)
	if th.eta < 0.05 or not L.ThreatBad(th, 300) then return nil end
	if not L.Knows(ctx, "dissimdodge", 0.35) then return nil end
	if Cast.Ready(ctx, DISSIM) and not ctx.me.rooted then return L.O(DISSIM, "self", "dissimilate dodge", 0.95) end
	if th.kind == "linear" and Cast.Ready(ctx, STEP) and th.dir ~= nil then
		local side = (th.off or 0) >= 0 and 1 or -1
		local to = Vector(ctx.me.loc.x + th.dir[2] * side * 400, ctx.me.loc.y - th.dir[1] * side * 400, 0)
		return L.O(STEP, "point", "astral dodge", 0.93, { loc = to, clamp = true })
	end
	return nil
end
-- three creeps in the ring: Pulse (the shield is a bonus)
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, PULSE) or ctx.me.manaPct < 0.5 then return nil end
	local n = L.CountAt(group.units or {}, ctx.me.loc, pulseR(ctx) - 50)
	if n >= 3 and L.Knows(ctx, "pulsefarm", 0.3) then return L.O(PULSE, "self", "pulse farm " .. n, 0.35) end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
