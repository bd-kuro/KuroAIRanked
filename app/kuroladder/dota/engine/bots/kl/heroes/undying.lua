-- Undying (heroes2). Position: 5 / 4.
--
-- Decay (point 650, 325 radius, 4-13 s cd): 20-140 damage and steals 4 strength from each hero hit for 35 s. Strong
--   use: on the enemy laner (plus their creeps) every time it is up in lane, on the clump in fights; weak use: on creeps
--   only, or missed on a moving hero.
-- Soul Rip (unit 750, either team, 6-15 s cd): 14-50 damage or heal per unit (heroes, creeps, zombies, not his tombstone)
--   within 1300, up to 10. Strong use: the heal on a hurt team-mate in a fight full of units, the finish on a hero;
--   weak use: on a full team-mate, with nothing around (tiny).
-- Tombstone (point 500, 80 s cd): a tombstone raising zombies at every enemy hero within 1200 that slow and hit. Strong
--   use: in the middle of the fight on their side of it (where their heroes must stay), to defend a tower; weak use:
--   behind himself where the zombies never reach anybody, or where one hit kills it.
-- Flesh Golem (ultimate, no target, 140 s cd): strength, damage amplification aura for attacks, zombies on hit, slows.
--   Strong use: as the fight starts with heroes in reach; weak use: out of reach of anything.
-- Ceaseless Dirge (innate passive). Bite (shard) stays with the generic rules.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_undying"

local DECAY, RIP, TOMB, GOLEM = "undying_decay", "undying_soul_rip", "undying_tombstone", "undying_flesh_golem"
H.spells = { [DECAY] = { manual = true }, [RIP] = { manual = true }, [TOMB] = { manual = true }, [GOLEM] = { manual = true } }
H.items = { blink = { mode = "init" }, item_force_staff = { mode = "save" } }

-- units Soul Rip counts around the bot (both teams' heroes and creeps), capped
function H.RipUnits(ctx)
	local r = Cast.Val(ctx, RIP, "radius")
	if r <= 0 then r = 1300 end
	local n = #L.Foes(ctx, r) + #L.Allies(ctx, r) + L.CountAt(ctx.creeps.enemy, ctx.me.loc, r) + L.CountAt(ctx.creeps.ally, ctx.me.loc, r)
		+ L.CountAt(ctx.creeps.neutral or {}, ctx.me.loc, r)
	local cap = Cast.Val(ctx, RIP, "max_units")
	if cap <= 0 then cap = 10 end
	return math.min(cap, n)
end
local function ripAmount(ctx) return Cast.Val(ctx, RIP, "damage_per_unit") * H.RipUnits(ctx) end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1400)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (v.unit == nil or not v.live) then v = nil end

	-- 1. Soul Rip: the finish, the heal on a hurt team-mate (or himself), a weak Undying heals full allies
	if Cast.Ready(ctx, RIP) then
		local amt = ripAmount(ctx)
		local range = Cast.Range(ctx, RIP) + 100
		for _, w in ipairs(L.Foes(ctx, range)) do
			if not L.Immune(w) and L.Kills(ctx, "rip" .. w.pid, Cast.Resist(w, amt, "magical"), w, 0.3) then
				return L.O(RIP, "target", "rip kill", 0.86, { target = w.unit })
			end
		end
		if #foes > 0 then
			local best, bm
			for _, a in ipairs(L.Allies(ctx, range)) do
				local missing = (a.maxHp or 1000) * (1 - (a.hpPct or 1))
				if (missing >= amt * 0.8 or L.Sloppy(ctx, "ripfull", 0.5, 6)) and (bm == nil or missing > bm) then best, bm = a, missing end
			end
			if best ~= nil then return L.O(RIP, "target", "rip heal", 0.78, { target = best.unit }) end
			if me.maxHp * (1 - me.hpPct) >= amt * 0.8 and me.lastHitByHero < 3 then return L.O(RIP, "target", "rip self", 0.7, { target = ctx.bot }) end
		end
	end
	if #foes == 0 then return nil end

	-- 2. Tombstone: in the fight on their side, where their heroes are (a weak one drops it behind himself)
	if Cast.Ready(ctx, TOMB) and go then
		local heroes = L.Foes(ctx, 1200)
		if #heroes >= 1 then
			local range = Cast.Range(ctx, TOMB)
			local c = Cast.BestAoE(ctx, heroes, 600, 1600) or heroes[1].loc
			local spot = U.toward(me.loc, c, math.min(range, U.dist(me.loc, c)))
			if L.Sloppy(ctx, "tombback", 0.6, 10) and ctx.safe ~= nil then spot = U.toward(me.loc, ctx.safe, 300) end
			return L.O(TOMB, "point", "tombstone " .. #heroes, 0.75, { loc = spot, walk = false })
		end
	end

	-- 3. Flesh Golem as the fight starts with heroes in reach
	if Cast.Ready(ctx, GOLEM) and go and #L.Foes(ctx, 500) > 0 then return L.O(GOLEM, "self", "flesh golem", 0.7, { instant = true }) end

	-- 4. Decay: the clump in a fight, the laner (more with its creeps around it)
	if Cast.Ready(ctx, DECAY) then
		local range = Cast.Range(ctx, DECAY)
		local r = Cast.Radius(ctx, DECAY)
		if r <= 0 then r = 325 end
		local heroes = L.Foes(ctx, range + r)
		local loc, n = Cast.BestAoE(ctx, heroes, r - 40, range)
		if loc ~= nil then
			if go then return L.O(DECAY, "point", "decay " .. n, 0.65, { loc = loc }) end
			if sit == "lane" and me.manaPct > L.Est(ctx, "decaymana", 0.35) and ctx.danger < 0.9 then
				return L.O(DECAY, "point", "decay lane", 0.55, { loc = loc, walk = false })
			end
		end
	end
	return nil
end
return H
