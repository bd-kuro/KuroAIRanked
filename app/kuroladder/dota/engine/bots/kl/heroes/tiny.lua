-- Tiny (heroes_b). Positions: 2 (tempo mid), 1, 3, 4 (blink-Avalanche-Toss roamer).
--
-- Avalanche (point 600, 325-370 radius, cast point 0): 5 ticks over 1.5 s, each a short stun and magic damage.
--   Strong use: the opener of every kill (it holds the target so Toss lands), a channel interrupt, lane harass when it
--   also clears part of the wave, farming a wave / camp from a distance. Weak use: spammed on creeps for no reason in
--   lane with the mana for the kill gone, thrown at a running hero's back where it lands behind him.
-- Toss (unit 800-1100, cast point 0; team "custom": ally or enemy target): grabs the NEAREST unit within 300 of Tiny
--   (ally or enemy) and throws it at the target, 1.1 s flight, damage + stun in 275 where it lands.
--   Strong use: right after Avalanche so it lands on a held target; an enemy next to Tiny thrown onto his own team-mates
--   / tower (the pull into the team); a creep next to Tiny thrown onto a runner. Weak use: Tiny stands next to an
--   ally hero and tosses that ally into the enemy team, or tosses an enemy hero away from his own kill.
-- Tree Grab (tree 275): +damage, +range, splash for a number of attacks. Tree Throw (the held tree, unit 1000): the
--   attack thrown at range with splash. Strong use: grab before a fight / wave and keep a tree up; throw it to finish
--   a runner or when the charges are almost gone. Weak use: never grabs a tree, or throws it at full charges.
-- Grow (passive ult), Insurmountable (innate passive). Tree Volley (scepter channel): 2+ heroes in 400, from safety.
-- Combos: (blink) -> Avalanche -> Toss (target first in Avalanche, landing inside the 1.5 s); a tossed enemy onto a
--   tower / team-mates; Tree Throw on the runner after the stuns.
-- Roles: pos 2/1 farm waves with Avalanche + tree splash and play for kills off levels; pos 4 lives for the blink combo.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_tiny"

local AVA, TOSS, GRAB, THROW, VOLLEY = "tiny_avalanche", "tiny_toss", "tiny_tree_grab", "tiny_toss_tree", "tiny_tree_channel"
H.spells = { [AVA] = { manual = true }, [TOSS] = { manual = true }, [GRAB] = { manual = true }, [THROW] = { manual = true },
	[VOLLEY] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

local function avaR(ctx)
	local r = Cast.Val(ctx, AVA, "radius")
	return r > 0 and r or 325
end
local function grabR(ctx)
	local r = Cast.Val(ctx, TOSS, "grab_radius")
	return r > 0 and r or 300
end

-- Who Toss would grab: the nearest unit (any team, heroes and creeps, not Tiny) within the grab radius. Returns
-- the unit (handle), whether it is an enemy, whether it is a hero.
function H.TossGrab(ctx)
	local me = ctx.me.loc
	local best, bd, enemy, hero
	local function look(u, isEnemy, isHero)
		if u == nil or u == ctx.bot then return end
		local p = L.Loc(u)
		if p == nil then return end
		local d = U.dist(me, p)
		if d <= grabR(ctx) and (bd == nil or d < bd) then best, bd, enemy, hero = u, d, isEnemy, isHero end
	end
	for _, v in ipairs(ctx.foes) do if v.live and v.unit ~= nil then look(v.unit, true, true) end end
	for _, a in ipairs(ctx.allies) do if a.alive and a.unit ~= nil then look(a.unit, false, true) end end
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then look(c, true, false) end end
	for _, c in ipairs(ctx.creeps.ally) do if U.valid(c) then look(c, false, false) end end
	for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then look(c, true, false) end end
	return best, enemy, hero
end

-- Toss order onto `v` (an E record), or nil when what would be thrown is wrong for it.
local function tossOnto(ctx, v, why)
	local g, gEnemy, gHero = H.TossGrab(ctx)
	if g == nil then return nil end
	if g == v.unit then return nil end                      -- that one is handled by the pull
	-- an ally hero next to Tiny would fly into them: a strong Tiny never does it, a weak one does
	if gHero and not gEnemy and not L.Sloppy(ctx, "tossally", 0.7, 6) then return nil end
	return L.O(TOSS, "target", why, 0.82, { target = v.unit })
end

-- The pull: an enemy hero is the nearest unit to Tiny; throw it onto our side (an ally hero, else an ally creep, near
-- our base) when that is where it dies.
local function tossPull(ctx, v)
	local g = H.TossGrab(ctx)
	if g == nil or g ~= v.unit then return nil end
	if not L.Knows(ctx, "tosspull", 0.45) then return nil end
	local range = Cast.Range(ctx, TOSS)
	local best, bs
	for _, a in ipairs(L.Allies(ctx, range)) do
		local s = U.dist(a.loc, v.loc) + 400
		if bs == nil or s > bs then best, bs = a.unit, s end
	end
	if best == nil then
		for _, c in ipairs(ctx.creeps.ally) do
			if U.valid(c) and U.dist(ctx.me.loc, c:GetLocation()) <= range then
				local s = U.dist(c:GetLocation(), v.loc) - U.dist(c:GetLocation(), ctx.base or ctx.me.loc) * 0.3
				if bs == nil or s > bs then best, bs = c, s end
			end
		end
	end
	if best == nil or (bs or 0) < 450 then return nil end
	return L.O(TOSS, "target", "toss into team", 0.84, { target = best })
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1400)
	local r = avaR(ctx)

	-- 0. the queued follow-up: Toss lands inside the Avalanche
	if hm.next == TOSS and t < (hm.nextTill or 0) and t >= (hm.nextAt or 0) then
		hm.next = nil
		local v = L.Fresh(ctx, hm.nextOn)             -- re-read by pid (rule 9)
		if v ~= nil and v.live and v.alive ~= false and U.seen(v.unit) and v.loc ~= nil and Cast.Ready(ctx, TOSS) then
			local o = tossPull(ctx, v) or tossOnto(ctx, v, "toss after avalanche")
			if o ~= nil then o.instant = true return o end
		end
	end

	-- 1. channels: Avalanche (instant cast) or Toss onto it
	for _, v in ipairs(foes) do
		if L.Channeling(v) and not L.Immune(v) then
			if Cast.Ready(ctx, AVA) and L.Dist(ctx, v) <= Cast.Range(ctx, AVA) + r * 0.5 then
				return L.O(AVA, "point", "avalanche channel", 0.92, { loc = v.loc })
			end
			if Cast.Ready(ctx, TOSS) and L.Dist(ctx, v) <= Cast.Range(ctx, TOSS) then
				local o = tossOnto(ctx, v, "toss channel")
				if o ~= nil then return o end
			end
		end
	end

	-- 2. the kill / fight: Avalanche then Toss; blink first when out of reach
	if sit == "fight" or sit == "gank" or (sit == "lane" and F.shouldFight) then
		local v = F.target
		if v ~= nil and v.live and v.unit ~= nil and v.loc ~= nil and not L.Immune(v) then
			local d = L.Dist(ctx, v)
			local burst = L.SpellDmg(ctx, { AVA, TOSS }, v) + L.Dps(ctx, v) * 2
			local want = F.shouldFight or L.Kills(ctx, "tinykill" .. v.pid, burst, v, 1.5)
			if want and Cast.Ready(ctx, AVA) then
				if d <= Cast.Range(ctx, AVA) + r * 0.4 then
					if Cast.Ready(ctx, TOSS) then hm.next, hm.nextOn, hm.nextAt, hm.nextTill = TOSS, v, t + 0.25 + ctx.P.comboGap, t + 1.4 end
					return L.O(AVA, "point", "avalanche", 0.85, { target = v, aim = "lead", loc = v.loc })
				end
				local blink = L.Blink(ctx)
				if blink ~= nil and d <= 1150 + Cast.Range(ctx, AVA) * 0.5 and d > Cast.Range(ctx, AVA) and Cast.Ready(ctx, TOSS) then
					return L.O(blink, "point", "blink avalanche", 0.88, { loc = U.toward(me.loc, v.loc, math.min(1150, d - 150)), instant = true })
				end
			end
			-- Avalanche is down: Toss alone on a held target, or the pull
			if want and Cast.Ready(ctx, TOSS) and not Cast.Ready(ctx, AVA) and d <= Cast.Range(ctx, TOSS) then
				local o = tossPull(ctx, v)
				if o == nil and (L.Disabled(v) or L.Kills(ctx, "tosskill" .. v.pid, Cast.Damage(ctx, TOSS, v), v, 1.1)) then
					o = tossOnto(ctx, v, "toss")
				end
				if o ~= nil then return o end
			end
			-- Tree Throw: the runner out of reach, or the finish
			if Cast.Ready(ctx, THROW) and d > me.range + 150 and d <= Cast.Range(ctx, THROW)
				and (L.Kills(ctx, "throw" .. v.pid, L.Dps(ctx, v) * me.aps * 1.5, v, 1) or (v.ms or 300) >= (me.ms or 300)) then
				return L.O(THROW, "target", "tree throw runner", 0.7, { target = v.unit })
			end
		end
		-- Tree Volley (scepter channel) on a clump from a distance
		if Cast.Ready(ctx, VOLLEY) and F.shouldFight then
			local loc, n = Cast.BestAoE(ctx, L.Foes(ctx, 1500), 380, Cast.Range(ctx, VOLLEY))
			if loc ~= nil and n >= 2 and #L.Foes(ctx, 450) == 0 then return L.O(VOLLEY, "point", "tree volley " .. n, 0.7, { loc = loc }) end
		end
	end

	-- 3. out: Avalanche on the chaser, Toss the chaser away
	if sit == "retreat" and #foes > 0 then
		local v = foes[1]
		if Cast.Ready(ctx, AVA) and L.Dist(ctx, v) <= Cast.Range(ctx, AVA) and me.lastHitByHero < 2 and not L.Immune(v) then
			return L.O(AVA, "point", "avalanche chaser", 0.86, { loc = v.loc })
		end
	end

	-- 4. lane: Avalanche the hero when it also catches creeps and mana stays for the kill; tree up
	if sit == "lane" then
		if Cast.Ready(ctx, AVA) and me.manaPct > L.Est(ctx, "avalane", 0.6) then
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, AVA) + 100)) do
				local creeps = L.CountAt(ctx.creeps.enemy, v.loc, r)
				if (creeps >= 2 or L.Sloppy(ctx, "avaspam", 0.6, 6)) and not L.Immune(v) then
					return L.O(AVA, "point", "avalanche harass", 0.5, { loc = v.loc, walk = false })
				end
			end
		end
	end

	-- 5. Tree Grab whenever there is work for the tree
	if Cast.Ready(ctx, GRAB) and not Cast.Ready(ctx, THROW) and (sit == "lane" or sit == "farm" or sit == "push" or sit == "fight")
		and L.Knows(ctx, "treegrab", 0.25) then
		local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, sit == "fight" and 300 or 600)
		if ok and type(trees) == "table" and trees[1] ~= nil then
			return L.O(GRAB, "tree", "tree grab", 0.4, { tree = trees[1], walk = sit ~= "fight" })
		end
	end

	-- 6. farm: Avalanche the wave / camp
	if (sit == "farm" or sit == "push") and Cast.Ready(ctx, AVA) and #foes == 0 and me.manaPct > 0.45 then
		local units = {}
		for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
		for _, c in ipairs(ctx.creeps.neutral or {}) do if U.valid(c) then units[#units + 1] = c end end
		local loc, n = Cast.BestAoE(ctx, units, r - 30, Cast.Range(ctx, AVA))
		if loc ~= nil and n >= 3 then return L.O(AVA, "point", "avalanche farm " .. n, 0.35, { loc = loc }) end
	end
	return nil
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, AVA) or ctx.me.manaPct < 0.45 or #L.Foes(ctx, 1300) > 0 then return nil end
	local loc, n = Cast.BestAoE(ctx, group and group.units or {}, avaR(ctx) - 30, Cast.Range(ctx, AVA))
	if loc ~= nil and n >= 3 then return L.O(AVA, "point", "avalanche farm " .. n, 0.35, { loc = loc }) end
	return nil
end

-- Lane: a strength hero with a slow attack; harass only with the tree up.
function H.Lane(ctx, plan)
	if Cast.Ready(ctx, THROW) then plan.harass = math.max(plan.harass or 0, 0.4) end
	return plan
end
return H
