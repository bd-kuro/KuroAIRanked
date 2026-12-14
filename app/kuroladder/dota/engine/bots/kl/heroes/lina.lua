-- Lina (heroes_a). Positions: 2, 1, 4.
--
-- Dragon Slave (unit/line 1075, wave 275 -> 200 wide, 65-245): the lane's poke that also takes two or three last
--   hits, the wave clear, the second nuke in the burst, a line through two heroes. Strong use: through the hero and his
--   creeps (last hits + damage); weak use: on one creep, or the burst spent on a hero who is not dying.
-- Light Strike Array (point 700, lands 0.5 s after a 0.45 s cast, 250 radius, stun 1.2-2.4): the stun. Strong use: on
--   a held target (chained after a team-mate's stun), on a hero walking a straight line (led), on a channel, onto two;
--   weak use: on the hero's current spot while he moves (it misses).
-- Fiery Soul (passive): casting stacks attack and move speed; a core Lina right-clicks between casts.
-- Flame Cloak (scepter, no target): flying, magic resistance and spell amp; in a fight before the burst.
-- Laguna Blade (ult, unit 750, 360-690 after 0.25 s): the finish. Strong use: when the burst / team hits that land
--   with it kill (counts regen and the delay); weak use: on a full-hp hero at the start, or as a last hit on a
--   hero who was dying anyway to the creeps.
-- Combos: LSA -> Dragon Slave -> Laguna on a held target.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_lina"

local SLAVE, LSA, SOUL, CLOAK, LAGUNA = "lina_dragon_slave", "lina_light_strike_array", "lina_fiery_soul", "lina_flame_cloak", "lina_laguna_blade"
H.spells = { [SLAVE] = { manual = true }, [LSA] = { manual = true }, [CLOAK] = { manual = true }, [LAGUNA] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, blink = { mode = "init" } }

local function slaveLen(ctx) local d = Cast.Val(ctx, SLAVE, "dragon_slave_distance") return d > 0 and d or 1075 end
-- heroes and creeps a Dragon Slave aimed at loc would cross, and creeps it kills
function H.SlaveHits(ctx, loc)
	local len = slaveLen(ctx)
	local endp = U.toward(ctx.me.loc, loc, len)
	local dmg = Cast.Val(ctx, SLAVE, "dragon_slave_damage")
	local heroes, creeps, kills = 0, 0, 0
	for _, f in ipairs(A.Hittable(ctx, len + 100)) do
		if L.SegDist(ctx.me.loc, endp, f.loc) <= 230 then heroes = heroes + 1 end
	end
	for _, c in ipairs(ctx.creeps.enemy) do
		if U.valid(c) and L.SegDist(ctx.me.loc, endp, c:GetLocation()) <= 230 then
			creeps = creeps + 1
			if c:GetHealth() <= Cast.Resist(c, dmg, "magical") then kills = kills + 1 end
		end
	end
	return heroes, creeps, kills
end

-- seconds the target stays held as far as the bot can tell (stunned / rooted now: count ~0.6 s left)
local function held(v) return A.Held(v) end

local function lsaOrder(ctx, v, why, prio)
	-- led by cast point + delay; a strong Lina only throws it at a hero who cannot step out
	return L.O(LSA, "point", why, prio, { target = v, aim = "lead" })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)

	if #foes > 0 then
		-- 1. LSA on a channel
		if Cast.Ready(ctx, LSA) then
			for _, w in ipairs(L.Foes(ctx, Cast.Range(ctx, LSA) + 150)) do
				if L.Channeling(w) and not L.Immune(w) then return L.O(LSA, "point", "lsa channel", 0.9, { loc = w.loc }) end
			end
		end
		-- 2. Laguna: the finish (its own damage plus what else is ready, regen and the delay counted)
		if Cast.Ready(ctx, LAGUNA) and (sit ~= "lane" or (F.killChance or 0) > 0.3) then
			local range = Cast.Range(ctx, LAGUNA) + 150
			local dmg = Cast.Val(ctx, LAGUNA, "damage")
			for _, w in ipairs(L.Foes(ctx, range)) do
				if not L.Immune(w) then
					local with = Cast.Resist(w, dmg, "magical")
					local extra = 0
					if Cast.Ready(ctx, SLAVE) then extra = extra + Cast.Damage(ctx, SLAVE, w) end
					local kills = L.Kills(ctx, "lag" .. w.pid, with, w, 0.6)
					local early = L.Sloppy(ctx, "lagunaearly", 0.5, 6) and go and w == v
					if kills or early then return L.O(LAGUNA, "target", kills and "laguna kill" or "laguna early", 0.92, { target = w.unit }) end
					-- with the Dragon Slave first (the bot casts the slave now, Laguna next frame)
					if extra > 0 and L.Kills(ctx, "lag2" .. w.pid, with + extra, w, 1.2) and L.Knows(ctx, "slavelag", 0.25) then
						return L.O(SLAVE, "target", "slave before laguna", 0.9, { target = w.unit })
					end
				end
			end
		end
		-- 3. LSA: a held target, a steady walker, two heroes
		if Cast.Ready(ctx, LSA) and (go or sit == "retreat" or sit == "lane") then
			local range = Cast.Range(ctx, LSA) + 150
			local r = Cast.Val(ctx, LSA, "light_strike_array_aoe")
			if r <= 0 then r = 250 end
			local loc, n = A.Clump(ctx, r - 50, Cast.Range(ctx, LSA))
			if loc ~= nil and n >= 2 and go then return L.O(LSA, "point", "lsa two", 0.84, { loc = loc }) end
			local w = v
			if sit == "retreat" then w = L.Foes(ctx, 600)[1] end
			if w ~= nil and not L.Immune(w) and L.Dist(ctx, w) < range then
				local steady = L.Steady(w) > 0.85
				local ok = held(w) or steady or L.Sloppy(ctx, "lsamoving", 0.7, 5)
				if sit == "lane" then ok = ok and ((F.killChance or 0) > 0.35 or held(w)) end
				if ok then return lsaOrder(ctx, w, held(w) and "lsa held" or "lsa", 0.82) end
			end
		end
		-- 4. Flame Cloak before the burst
		if Cast.Ready(ctx, CLOAK) and go and #L.Foes(ctx, 900) > 0 then return L.O(CLOAK, "self", "flame cloak", 0.7) end
		-- 5. Dragon Slave: kill, fight line, lane poke that also takes creeps
		if Cast.Ready(ctx, SLAVE) then
			local range = Cast.Range(ctx, SLAVE) + 50
			for _, w in ipairs(A.Hittable(ctx, range)) do
				if L.Kills(ctx, "ds" .. w.pid, Cast.Damage(ctx, SLAVE, w), w, 0.6) then return L.O(SLAVE, "target", "slave kill", 0.85, { target = w.unit }) end
			end
			if (go or sit == "retreat") and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < range then
				return L.O(SLAVE, "target", "slave fight", 0.66, { target = v.unit })
			end
			if sit == "lane" and ctx.danger < 0.85 then
				local best, bv
				for _, w in ipairs(A.Hittable(ctx, range)) do
					local h, c, k = H.SlaveHits(ctx, w.loc)
					local val = h + k * 0.6 + c * 0.1
					if bv == nil or val > bv then best, bv = w, val end
				end
				if best ~= nil then
					local _, _, k = H.SlaveHits(ctx, best.loc)
					local keep = L.Est(ctx, "dsmana", k >= 2 and 0.35 or 0.6)
					if L.Sloppy(ctx, "dsspam", 0.6, 6) then keep = 0.1 end
					if me.manaPct > keep then return L.O(SLAVE, "target", "slave poke " .. k, 0.5, { target = best.unit, walk = false }) end
				end
			end
		end
	end
	return nil
end

-- a last hit the right-click will not get: only when the Dragon Slave takes two or more (one creep is not worth it)
function H.LastHit(ctx, creep, hp)
	if not Cast.Ready(ctx, SLAVE) or ctx.me.manaPct < 0.45 then return nil end
	local _, _, k = H.SlaveHits(ctx, creep:GetLocation())
	if k >= 2 and L.Knows(ctx, "dslh", 0.3) then return L.O(SLAVE, "point", "slave last hits " .. k, 0.5, { loc = creep:GetLocation(), walk = false }) end
	return nil
end
-- a wave / camp: a Dragon Slave through three or more with mana to spare
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, SLAVE) or ctx.me.manaPct < 0.55 then return nil end
	local loc, n = Cast.BestLine(ctx, group.units or {}, 220, slaveLen(ctx))
	if loc ~= nil and n >= 3 and L.Knows(ctx, "dsfarm", 0.3) then return L.O(SLAVE, "point", "slave farm " .. n, 0.35, { loc = loc, walk = false }) end
	return nil
end
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
