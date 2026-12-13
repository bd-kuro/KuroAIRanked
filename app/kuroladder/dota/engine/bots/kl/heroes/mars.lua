-- Mars (heroes_b). Positions: 3, 2.
--
-- Spear of Mars (point, a line of 900-1200, 125 wide, cast point 0.25): the first hero hit is carried along; if the
--   spear then meets a tree, a building, a cliff or the Arena wall the hero is pinned and stunned 1.3-2.2 s.
--   Strong use: a hero standing in front of trees / a tower / inside his Arena, so it pins; the channel stop. Weak use:
--   thrown into open ground (no stun, the hero is just pushed away), or at a hero behind his creeps.
-- God's Rebuke (point, 140 degree cone 500-575, cast point 0.2): an attack with a 160-280% crit (more on heroes) and a
--   knockback + slow. Strong use: heroes in front of him in a fight, lane trades, waves and camps; weak use: at one
--   creep.
-- Bulwark (frontal block / redirect): left to the game (no active logic here).
-- Arena of Blood (ult, point 400, 550 radius, 5.5 s): walls nobody crosses, spears from the wall. Strong use: on 2+
--   heroes or on the kill with his team there, then Spear into the wall; weak use: on one hero with nobody to help, or
--   to trap his own team-mates with them on a lost fight.
-- Dauntless (innate): regen per enemy hero near.
-- Combos: Arena -> Spear into the wall -> Rebuke; Spear into a tree line -> Rebuke.
-- Roles: pos 3 initiates with Arena + Spear and holds the lane with Rebuke; pos 2 the same with blink.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_mars"

local SPEAR, REBUKE, BULWARK, ARENA = "mars_spear", "mars_gods_rebuke", "mars_bulwark", "mars_arena_of_blood"
H.spells = { [SPEAR] = { manual = true }, [REBUKE] = { manual = true }, [BULWARK] = { manual = true }, [ARENA] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function spearLen(ctx)
	local r = Cast.Val(ctx, SPEAR, "spear_range")
	return r > 0 and r or 900
end
local function arenaR(ctx)
	local r = Cast.Val(ctx, ARENA, "radius")
	return r > 0 and r or 550
end

-- The Arena he cast (where and until when), from his own last cast
local function arena(ctx)
	local hm = L.Mem(ctx)
	if hm.arena ~= nil and GameTime() < hm.arena.till then return hm.arena end
	return nil
end
H.Arena = arena

-- Does a spear at v pin it? Something solid (a tree, a tower, the Arena wall) on the line behind v within what is left
-- of the spear's reach. Returns true and what pins it.
function H.SpearPins(ctx, v)
	local me = ctx.me.loc
	local dx, dy, d = U.dir(me, v.loc)
	if d < 1 then return false end
	local left = spearLen(ctx) - d + 100
	if left <= 0 then return false end
	local w = Cast.Val(ctx, SPEAR, "spear_width")
	if w <= 0 then w = 125 end
	local function behind(p, pad)
		local ax, ay = p.x - v.loc.x, p.y - v.loc.y
		local along = ax * dx + ay * dy
		local off = math.abs(ax * dy - ay * dx)
		return along > 0 and along <= left and off <= w + (pad or 0)
	end
	local ar = arena(ctx)
	if ar ~= nil and U.dist(v.loc, ar.loc) < arenaR(ctx) then return true, "arena" end
	for _, tw in ipairs({ ctx.towers and ctx.towers.enemy, ctx.towers and ctx.towers.ally }) do
		if tw ~= nil and U.valid(tw) and behind(tw:GetLocation(), 100) then return true, "tower" end
	end
	local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, math.min(1600, d + left))
	if ok and type(trees) == "table" then
		for _, id in ipairs(trees) do
			local p = GetTreeLocation(id)
			if p ~= nil and behind(p, 40) then return true, "tree" end
		end
	end
	return false
end

-- a hero standing between him and v on the spear line takes it instead
local function spearClear(ctx, v)
	local n = L.Blockers(ctx.me.loc, v.loc, 70, L.Foes(ctx, 1500), v)
	return n == 0
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local foes = L.Foes(ctx, 1500)
	local hm = L.Mem(ctx)

	-- 1. Arena of Blood: two+ heroes, or the kill with his team close
	if Cast.Ready(ctx, ARENA) and (sit == "fight" or sit == "gank") and F.shouldFight then
		local r = arenaR(ctx)
		local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, Cast.Range(ctx, ARENA) + r), r - 120, Cast.Range(ctx, ARENA))
		local helpers = #L.Allies(ctx, 1000)
		local want = (n >= 2) or (n >= 1 and (helpers >= 1 or L.Sloppy(ctx, "arenasolo", 0.6, 8)) and F.target ~= nil and L.HpPct(F.target) < 0.6)
		if loc ~= nil and want then
			hm.arenaCast = { loc = loc, at = GameTime() }
			return L.O(ARENA, "point", "arena " .. n, 0.88, { loc = loc })
		end
	end
	if hm.arenaCast ~= nil and ctx.mem.lastCast ~= nil and ctx.mem.lastCast.name == ARENA and ctx.mem.lastCast.at >= hm.arenaCast.at - 0.1 then
		hm.arena = { loc = hm.arenaCast.loc, till = ctx.mem.lastCast.at + 0.3 + Cast.Val(ctx, ARENA, "duration") }
		hm.arenaCast = nil
	end

	-- 2. Spear: channels, pins; a weak Mars throws it into the open
	if Cast.Ready(ctx, SPEAR) and #foes > 0 then
		local reach = spearLen(ctx) - 50
		for _, v in ipairs(L.Foes(ctx, reach)) do
			if L.Channeling(v) and not L.Immune(v) and spearClear(ctx, v) then
				return L.O(SPEAR, "point", "spear channel", 0.9, { loc = v.loc })
			end
		end
		if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) or sit == "retreat" then
			local list = (sit == "retreat") and L.Foes(ctx, 700) or { F.target }
			for _, v in ipairs(list) do
				if v ~= nil and v.live and v.unit ~= nil and not L.Immune(v) and L.Dist(ctx, v) <= reach and spearClear(ctx, v) then
					local pins, what = H.SpearPins(ctx, v)
					local kill = L.Kills(ctx, "spearkill" .. v.pid, Cast.Damage(ctx, SPEAR, v), v, 0.6)
					if pins or kill or (sit ~= "retreat" and L.Sloppy(ctx, "spearopen", 0.8, 6)) then
						return L.O(SPEAR, "point", "spear " .. (what or (kill and "kill") or "open"), 0.84,
							{ target = v, aim = "lead", loc = v.loc })
					end
				end
			end
		end
	end

	-- 3. God's Rebuke: heroes in the cone
	if Cast.Ready(ctx, REBUKE) and #foes > 0 then
		local r = Cast.Val(ctx, REBUKE, "radius")
		if r <= 0 then r = 500 end
		local inR = L.Foes(ctx, r - 40)
		if #inR > 0 and ((sit == "fight" or sit == "gank") and F.shouldFight or sit == "retreat"
			or (sit == "lane" and me.manaPct > L.Est(ctx, "rebukelane", 0.55))) then
			return L.O(REBUKE, "point", "rebuke " .. #inR, 0.75, { loc = inR[1].loc, walk = false })
		end
	end

	-- 4. farm: Rebuke the wave / camp
	if (sit == "farm" or sit == "push") and #foes == 0 then return H.Farm(ctx, nil) end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, REBUKE) or ctx.me.manaPct < 0.45 or #L.Foes(ctx, 1300) > 0 then return nil end
	local r = Cast.Val(ctx, REBUKE, "radius")
	if r <= 0 then r = 500 end
	local units = {}
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) < r - 50 then units[#units + 1] = c end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) < r - 50 then units[#units + 1] = c end end
	if #units >= 3 and L.Knows(ctx, "rebukefarm", 0.3) then
		local loc = Cast.BestAoE(ctx, units, 250, r) or units[1]:GetLocation()
		return L.O(REBUKE, "point", "rebuke farm " .. #units, 0.35, { loc = loc })
	end
	return nil
end

-- Lane: a melee offlaner who trades with Rebuke.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.4)
	return plan
end
return H
