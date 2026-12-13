-- Disruptor (heroes_a). Positions: 5, 4.
--
-- Thunder Strike (unit 800, 4 strikes 2 s apart, 30-120 in 260 each, tiny slow, vision): the lane's harass (it also
--   hits the hero's creeps and shows him in the trees), wave help, the damage on the fight target, and a finish that
--   keeps ticking on a runner. Strong use: on the hero standing among his creeps, on the runner; weak use: on a creep,
--   or at the start of a lane with no mana left for the fight that follows.
-- Glimpse (hero, 600-1800 range): sends the target back to where it stood 4 s ago (damage by distance). Strong use:
--   the hero that just blinked / charged / ran far (back into the team, or back out of his own initiation), the TP
--   escape, and the set-up for Kinetic Field + Static Storm on the spot it lands. Weak use: on a hero who has been
--   standing still (it goes nowhere), or as a nuke.
-- Kinetic Field (point 900, 350 radius, forms after 1 s, 2.6-4.4 s): the trap. Strong use: centred on a held / glimpsed
--   / slowed target (it cannot walk out in the formation second), or on two heroes so Static Storm lands on both.
--   Weak use: on a free-moving hero (he steps out before it forms).
-- Static Storm (ult, point 800, 550 radius, 6 s silence and damage that grows): the teamfight ult. Strong use: on two
--   or more heroes, on a fielded / held target, or on the casters who would stop his team; weak use: on one hero in the
--   open who walks out.
-- Kinetic Fence (shard, vector): not cast (the order API has no vector order).
-- Combos: Glimpse -> Field on the return spot -> Storm; Field around a held target -> Storm.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_disruptor"

local STRIKE, GLIMPSE, FIELD, FENCE, STORM = "disruptor_thunder_strike", "disruptor_glimpse", "disruptor_kinetic_field",
	"disruptor_kinetic_fence", "disruptor_static_storm"
H.spells = { [STRIKE] = { manual = true }, [GLIMPSE] = { manual = true }, [FIELD] = { manual = true }, [FENCE] = { manual = true },
	[STORM] = { manual = true } }
H.items = { item_glimmer_cape = { mode = "save" }, item_force_staff = { mode = "save" } }

local function fieldR(ctx) local r = Cast.Val(ctx, FIELD, "radius") return r > 0 and r or 350 end
local function stormR(ctx) local r = Cast.Val(ctx, STORM, "radius") return r > 0 and r or 550 end

-- where Glimpse sends v back to, and how far that is (0 when the bot did not see it 4 s ago)
function H.GlimpseSpot(ctx, v)
	local back = Cast.Val(ctx, GLIMPSE, "backtrack_time")
	if back <= 0 then back = 4 end
	local p = A.PosAgo(ctx, v.pid, back)
	if p == nil then return nil, 0 end
	return p, U.dist(p, v.loc)
end

-- a just-cast Glimpse / Field queues the follow-up on that spot
local function followUp(ctx, sit)
	local m = L.Mem(ctx)
	local q = m.q
	if q == nil then return nil end
	local t = GameTime()
	if t > q.till then m.q = nil return nil end
	if t < q.at then return nil end
	if q.kind == "field" and Cast.Ready(ctx, FIELD) and U.dist(ctx.me.loc, q.loc) < Cast.Range(ctx, FIELD) + 200 then
		m.q = Cast.Ready(ctx, STORM) and { kind = "storm", loc = q.loc, at = t + 0.6, till = t + 3 } or nil
		return L.O(FIELD, "point", "field on glimpse spot", 0.9, { loc = q.loc, instant = true })
	end
	if q.kind == "storm" and Cast.Ready(ctx, STORM) and U.dist(ctx.me.loc, q.loc) < Cast.Range(ctx, STORM) + 200 then
		m.q = nil
		return L.O(STORM, "point", "storm in field", 0.9, { loc = q.loc, instant = true })
	end
	return nil
end

function H.Think(ctx, sit)
	A.Track(ctx)
	local me, F = ctx.me, ctx.fight
	local m = L.Mem(ctx)
	local o = followUp(ctx, sit)
	if o ~= nil then return o end
	local foes = L.Foes(ctx, 1900)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)
	local t = GameTime()

	-- 1. Glimpse: the hero that moved far in the last 4 s (a blink / charge in, a run out), or a runner at low hp
	if Cast.Ready(ctx, GLIMPSE) and #foes > 0 and sit ~= "lane" then
		local range = Cast.Range(ctx, GLIMPSE) + 100
		local best, bd, bspot
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) then
				local spot, d = H.GlimpseSpot(ctx, w)
				-- a weak Disruptor glimpses whoever is in front of him; it goes nowhere
				if L.Sloppy(ctx, "glimpsestill", 0.6, 8) and go then d = math.max(d, 700) spot = spot or w.loc end
				local useful = d >= L.Est(ctx, "glimpsed", 650)
				if useful and spot ~= nil then
					-- back into us (a runner / an escape) or back out of his own dive
					local home = U.dist(spot, me.loc) < U.dist(w.loc, me.loc)
					local dive = #L.Allies(ctx, 700, w.loc) > 0 or L.Dist(ctx, w) < 500
					if (home and (go or sit == "retreat" or L.HpPct(w) < 0.5)) or (dive and (sit == "fight" or sit == "retreat")) then
						if bd == nil or d > bd then best, bd, bspot = w, d, spot end
					end
				end
			end
		end
		if best ~= nil then
			-- the trap on the return spot when he can follow it up
			if Cast.Ready(ctx, FIELD) and U.dist(me.loc, bspot) < Cast.Range(ctx, FIELD) + 300 and L.Knows(ctx, "glimpsefield", 0.35) then
				m.q = { kind = "field", loc = bspot, at = t + 0.5, till = t + 3.5 }
			end
			return L.O(GLIMPSE, "target", "glimpse back " .. math.floor(bd), 0.86, { target = best.unit })
		end
	end

	-- 2. Static Storm: two or more, or a held / fielded target in a fight
	if Cast.Ready(ctx, STORM) and (go or sit == "retreat" or sit == "defend") and #foes > 0 then
		local r = stormR(ctx)
		local loc, n, list = A.Clump(ctx, r - 60, Cast.Range(ctx, STORM))
		local need = 2
		if L.Sloppy(ctx, "stormone", 0.6, 8) then need = 1 end
		if loc ~= nil and n >= need then return L.O(STORM, "point", "storm " .. n, 0.84, { loc = loc }) end
		if v ~= nil and not L.Immune(v) and A.Held(v) and L.Dist(ctx, v) < Cast.Range(ctx, STORM) + 150 and (F.killChance or 0) > 0.3 then
			return L.O(STORM, "point", "storm held", 0.8, { loc = v.loc })
		end
	end

	-- 3. Kinetic Field: around a held / slowed target (or two heroes) in a fight; a weak one fields a free hero
	if Cast.Ready(ctx, FIELD) and (go or sit == "retreat") and #foes > 0 then
		local r = fieldR(ctx)
		local loc, n = A.Clump(ctx, r - 80, Cast.Range(ctx, FIELD))
		if loc ~= nil and n >= 2 and (Cast.Ready(ctx, STORM) or #L.Allies(ctx, 900) > 0) then
			if Cast.Ready(ctx, STORM) then m.q = { kind = "storm", loc = loc, at = t + 0.6, till = t + 3 } end
			return L.O(FIELD, "point", "field two", 0.82, { loc = loc })
		end
		if v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < Cast.Range(ctx, FIELD) + 150 then
			local slow = v.ms ~= nil and v.ms < 220
			if A.Held(v) or slow or L.Sloppy(ctx, "fieldfree", 0.7, 6) then
				if Cast.Ready(ctx, STORM) and L.Knows(ctx, "fieldstorm", 0.3) then m.q = { kind = "storm", loc = v.loc, at = t + 0.6, till = t + 3 } end
				return L.O(FIELD, "point", A.Held(v) and "field held" or "field", 0.78, { loc = v.loc })
			end
		end
		-- the escape: a wall between him and the chaser
		if sit == "retreat" then
			local c = L.Foes(ctx, 500)[1]
			if c ~= nil and not L.Immune(c) and A.Held(c) then return L.O(FIELD, "point", "field chaser", 0.85, { loc = c.loc }) end
		end
	end

	-- 4. Thunder Strike: the fight target, the runner, lane harass among his creeps, a kill
	if Cast.Ready(ctx, STRIKE) and #foes > 0 then
		local range = Cast.Range(ctx, STRIKE) + 80
		local dmg = Cast.Val(ctx, STRIKE, "strike_damage") * (Cast.Val(ctx, STRIKE, "strikes") > 0 and Cast.Val(ctx, STRIKE, "strikes") or 4)
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) and L.Kills(ctx, "ts" .. w.pid, Cast.Resist(w, dmg, "magical"), w, 4) and (sit ~= "lane" or L.HpPct(w) < 0.35) then
				return L.O(STRIKE, "target", "strike kill", 0.8, { target = w.unit })
			end
		end
		if go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
			return L.O(STRIKE, "target", "strike focus", 0.65, { target = v.unit })
		end
		if sit == "lane" and ctx.danger < 0.85 then
			local best, bn
			for _, w in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(w) then
					local n = L.CountAt(ctx.creeps.enemy, w.loc, 260)
					if bn == nil or n > bn then best, bn = w, n end
				end
			end
			local keep = L.Est(ctx, "tsmana", 0.5)
			if L.Sloppy(ctx, "tsspam", 0.6, 6) then keep = 0.15 end
			if best ~= nil and me.manaPct > keep then
				return L.O(STRIKE, "target", "strike harass " .. bn, 0.5, { target = best.unit, walk = false })
			end
		end
	end
	return nil
end

-- the wave in a push with mana to spare: Thunder Strike on the creep with most around it
function H.Farm(ctx, group)
	if ctx.sit ~= "push" or not Cast.Ready(ctx, STRIKE) or ctx.me.manaPct < 0.75 then return nil end
	local best, bn
	for _, c in ipairs(group.units or {}) do
		if U.valid(c) then
			local n = L.CountAt(group.units, c:GetLocation(), 260)
			if bn == nil or n > bn then best, bn = c, n end
		end
	end
	if best ~= nil and bn >= 4 and L.Knows(ctx, "tspush", 0.35) then return L.O(STRIKE, "target", "strike wave", 0.3, { target = best, walk = false }) end
	return nil
end

function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.3)
	return plan
end
return H
