-- Shadow Demon (heroes_c). Position: 4 / 5.
--
-- Disruption (hero 675, 20-26 s cd): banishes a hero for 2.75 s (untargetable, nothing reaches him) and makes two
--   illusions of him for SD's side. Strong use: the save of a team-mate about to die or caught in a stun chain, the
--   channel interrupt (Black Hole, Death Ward), taking the enemy diver out of a fight for 2.75 s, the setup (poison
--   stacked on the spot he comes back). Weak use: on an enemy who was already dying (it saves him), or too late on
--   the team-mate (dead in the cast point).
-- Disseminate (unit 700-925, 675 radius, 6 s): damage the target takes is dealt again (16-40%) to his allies in 675.
--   Strong use: on the enemy everybody is hitting while his team stands around him, or on our front-liner while they
--   hit him with their team close; weak use: on a lone hero.
-- Shadow Poison (point 1500, a 200-wide line at 1200/s, 2.5 s cd, 40 mana): stacks on every enemy it touches for
--   10 s; Release blows them up: 24-60 x 2^(stacks-1) up to 5 stacks, +60 per stack after. Strong use: lane harass
--   from far, stacking 4-5 on a hero before the release, the release as the stacks kill or before they expire; on
--   waves. Weak use: released at one or two stacks, or let them expire.
-- Demonic Purge (ultimate, unit 800, pierces BKB): a strong dispel of the target's buffs, a slow that starts at 100%
--   and 300-550 damage when it ends. Strong use: on the runner, the core in the fight, a hero under a dispellable
--   save; weak use: on a support at the end of the fight.
-- Demonic Cleanse (shard, ally 800): dispels a team-mate's debuffs. On a stunned / rooted / silenced ally.
-- Menace (innate passive).
-- Combos: Disruption -> poison x3 on the spot -> Purge / Release as he reappears.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_shadow_demon"

local DISRUPT, DISSEM, POISON, RELEASE, CLEANSE, PURGE = "shadow_demon_disruption", "shadow_demon_disseminate",
	"shadow_demon_shadow_poison", "shadow_demon_shadow_poison_release", "shadow_demon_demonic_cleanse", "shadow_demon_demonic_purge"
H.spells = { [DISRUPT] = { manual = true }, [DISSEM] = { manual = true }, [POISON] = { manual = true }, [RELEASE] = { manual = true },
	[CLEANSE] = { manual = true }, [PURGE] = { manual = true } }
H.items = { item_force_staff = { mode = "save" }, item_glimmer_cape = { mode = "save" } }

-- poison stacks the bot has put on each enemy hero (what a player reads off the stack counter)
local function stacks(ctx, pid)
	local m = L.Mem(ctx)
	m.poison = m.poison or {}
	local s = m.poison[pid]
	if s == nil then return 0, nil end
	if GameTime() - s.at > 10 then m.poison[pid] = nil return 0, nil end
	return s.n, s.at
end
-- a poison the core really cast (ctx.mem.lastCast) adds a stack on the heroes its line was aimed through
local function countCast(ctx)
	local m = L.Mem(ctx)
	local cast, at = L.CastSince(ctx, POISON, (m.poisonCounted or -1) + 0.001)
	if not cast or m.poisonPlan == nil then return end
	m.poisonCounted = at
	m.poison = m.poison or {}
	for _, pid in ipairs(m.poisonPlan) do
		local n = stacks(ctx, pid)
		m.poison[pid] = { n = n + 1, at = at + 0.8 }        -- it lands after the flight
	end
	m.poisonPlan = nil
end
-- Release damage on v at n stacks (magic)
function H.ReleaseDmg(ctx, v, n)
	if n <= 0 then return 0 end
	local base = Cast.Val(ctx, POISON, "stack_damage")
	if base <= 0 then base = 24 end
	local cap = Cast.Val(ctx, POISON, "max_multiply_stacks")
	if cap <= 0 then cap = 5 end
	local bonus = Cast.Val(ctx, POISON, "bonus_stack_damage")
	if bonus <= 0 then bonus = 60 end
	local dmg = base * 2 ^ (math.min(n, cap) - 1) + math.max(0, n - cap) * bonus
	return Cast.Resist(v, dmg, "magical")
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local t = GameTime()
	local foes = L.Foes(ctx, 1600)
	local go = (sit == "fight" or sit == "gank" or sit == "defend") and (F.shouldFight or F.targetWhy == "kill" or sit == "defend")
	local v = F.target
	if v ~= nil and (not v.live or v.unit == nil) then v = nil end
	countCast(ctx)

	-- 1. Disruption: the channel interrupt, the save of a team-mate about to die
	if Cast.Ready(ctx, DISRUPT) then
		local range = Cast.Range(ctx, DISRUPT)
		for _, w in ipairs(L.Foes(ctx, range + 100)) do
			if L.Channeling(w) then return L.O(DISRUPT, "target", "disrupt channel", 0.93, { target = w.unit }) end
		end
		if sit == "fight" or sit == "retreat" or sit == "defend" or sit == "lane" then
			local a = Fight.Save(ctx)
			if a ~= nil and a.unit ~= nil and L.Dist(ctx, a) <= range + 80 and L.Knows(ctx, "disruptsave", 0.2) then
				return L.O(DISRUPT, "target", "disrupt save", 0.94, { target = a.unit, walk = false })
			end
		end
		-- the enemy diver on a team-mate or on him, when the fight is not ours
		if (sit == "fight" or sit == "retreat") and not F.shouldFight and #foes > 0 then
			local near = foes[1]
			if L.Dist(ctx, near) < 450 and me.lastHitByHero < 1.5 and not L.Immune(near) then
				return L.O(DISRUPT, "target", "disrupt diver", 0.85, { target = near.unit })
			end
		end
		-- weak: banishes the enemy who was about to die (it saves him)
		if go and v ~= nil and L.HpPct(v) < 0.2 and L.Sloppy(ctx, "disruptkill", 0.5, 8) and L.Dist(ctx, v) <= range then
			return L.O(DISRUPT, "target", "disrupt dying enemy", 0.6, { target = v.unit })
		end
	end

	-- 2. Demonic Cleanse (shard): a held team-mate
	if Cast.Ready(ctx, CLEANSE) and (sit == "fight" or sit == "retreat" or sit == "defend") then
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, CLEANSE) + 50)) do
			local u = a.unit
			local okS, st = pcall(u.IsStunned, u)
			local okR, rt = pcall(u.IsRooted, u)
			local okH, hx = pcall(u.IsHexed, u)
			if (okS and st) or (okR and rt) or (okH and hx) then return L.O(CLEANSE, "target", "cleanse", 0.88, { target = u }) end
		end
	end

	-- 3. Release: when the stacks kill, when they are about to run out, or at five in a fight
	if Cast.Ready(ctx, RELEASE) then
		local n5 = 4
		if L.Sloppy(ctx, "releaseearly", 0.6, 8) then n5 = 1 end
		for _, w in ipairs(L.Foes(ctx, 2500)) do
			local n, at = stacks(ctx, w.pid)
			if n > 0 and t >= at then
				local dmg = H.ReleaseDmg(ctx, w, n)
				if L.Kills(ctx, "release" .. w.pid, dmg, w, 0.2) then return L.O(RELEASE, "self", "release kill " .. n, 0.9) end
				if (n >= n5 and (go or sit == "lane")) or t - at > 8.5 then
					L.Mem(ctx).poison = {}
					return L.O(RELEASE, "self", "release " .. n, 0.7)
				end
			end
		end
	end

	-- 4. Demonic Purge: the runner, the fight target
	if Cast.Ready(ctx, PURGE) and go and v ~= nil then
		if L.Dist(ctx, v) <= Cast.Range(ctx, PURGE) + 100 and L.HpPct(v) > 0.15 then
			return L.O(PURGE, "target", "purge", 0.8, { target = v.unit })
		end
	end

	-- 5. Disseminate: the enemy with his team around him, or our front-liner under hits with them close
	if Cast.Ready(ctx, DISSEM) and go then
		local r = Cast.Val(ctx, DISSEM, "radius")
		if r <= 0 then r = 675 end
		if v ~= nil and #L.Foes(ctx, r, v.loc) >= 2 and L.Dist(ctx, v) <= Cast.Range(ctx, DISSEM) + 50 then
			return L.O(DISSEM, "target", "disseminate", 0.65, { target = v.unit })
		end
		for _, a in ipairs(L.Allies(ctx, Cast.Range(ctx, DISSEM))) do
			if #L.Foes(ctx, r, a.loc) >= 2 and a.unit:WasRecentlyDamagedByAnyHero(1.0) then
				return L.O(DISSEM, "target", "disseminate ally", 0.62, { target = a.unit })
			end
		end
	end

	-- 6. Shadow Poison: stacks on the fight target / lane harass / waves
	if Cast.Ready(ctx, POISON) then
		local range = Cast.Range(ctx, POISON)
		local w = Cast.Val(ctx, POISON, "radius")
		if w <= 0 then w = 200 end
		local heroes = L.Foes(ctx, range)
		local harass = sit == "lane" and me.manaPct > 0.4 and ctx.danger < 0.9
		if (go or harass or sit == "retreat") and #heroes > 0 then
			local loc, n = Cast.BestLine(ctx, heroes, w, range)
			local aimAt = (v ~= nil and L.Dist(ctx, v) <= range) and v or heroes[1]
			if n < 2 or loc == nil then loc = aimAt.loc end
			local hit = {}
			for _, h in ipairs(heroes) do
				local d = L.SegDist(me.loc, U.toward(me.loc, loc, range), h.loc)
				if d <= w + 24 then hit[#hit + 1] = h end
			end
			local plan = {}
			for i = 1, #hit do plan[i] = hit[i].pid end
			L.Mem(ctx).poisonPlan = plan
			return L.O(POISON, "point", "poison " .. #hit, go and 0.6 or 0.45, { loc = loc, target = aimAt, aim = n < 2 and "lead" or nil,
				walk = not harass })
		end
		if (sit == "farm" or sit == "push") and #foes == 0 and me.manaPct > 0.6 then
			local cr = L.CreepsAt(ctx, me.loc, 1000)
			local loc, n = Cast.BestLine(ctx, cr, w, 1000)
			if loc ~= nil and n >= 4 then return L.O(POISON, "point", "poison wave", 0.3, { loc = loc }) end
		end
	end
	return nil
end
return H
