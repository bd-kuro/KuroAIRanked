-- Slark (heroes2). Position: 1 (and 2).
--
-- Dark Pact (no target, 9-6 s cd): 1.5 s after the cast it pulses 10 times over 1 s in 325 around him, 75-300 magic
--   damage in total, each pulse a basic dispel on Slark (30% of the damage to himself). Strong use: cast so the pulse
--   lands where the enemy will be (cast, then Pounce: the pulse goes off as he lands), pre-cast when a root, a leash
--   or a slow is on him or about to be, and on camps / waves to farm. Weak use: cast with nobody near when it goes
--   off, too late after a root (the 1.5 s wait was the escape), cast while stunned is impossible anyway.
-- Pounce (no target, 12-24 s cd): leaps 700 forward (where he faces) at about 933/s and leashes the first enemy hero
--   it touches (120 radius) for 2.5-3.25 s inside 400. Strong use: facing the target's next spot (lead), after the
--   Pact; out of a fight facing away from them (also over cliffs). Weak use: pounces at a juking hero, at the wrong
--   angle (misses), or into their team.
-- Saltwater Shiv (attack modifier, unit 150): steals health restoration, regen and move speed for 12 s. Strong use:
--   every hit on a hero in a trade or a fight, never on creeps; weak bots forget it (no autocast in the API).
-- Shadow Dance (no target, ultimate): 4-4.5 s in which he cannot be seen by enemies (AoE still hits), +60-120 regen
--   and speed. Strong use: when focused and about to die or held in a spot he must fight out of, to reset with the
--   regen, sometimes to walk in unseen. Weak use: on full hp at the start, or too late (dead with the ultimate up).
-- Depth Shroud (shard, ally point 400, 225 radius, 2 s of the same cloud): the save of a team-mate about to die.
-- Essence Shift (innate passive): stat steal on hits.
-- Combos: Pact -> (0.5 s) Pounce onto the target -> Shiv hits; Pact while leashed / rooted; Dance to heal off a fight.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_slark"

local PACT, POUNCE, SHIV, DANCE, SHROUD = "slark_dark_pact", "slark_pounce", "slark_saltwater_shiv", "slark_shadow_dance",
	"slark_depth_shroud"
H.spells = { [PACT] = { manual = true }, [POUNCE] = { manual = true }, [SHIV] = { manual = true }, [DANCE] = { manual = true },
	[SHROUD] = { manual = true } }
H.items = { bkb = { minHeroes = 2 }, item_silver_edge = { mode = "init" } }

local function pactR(ctx)
	local r = Cast.Val(ctx, PACT, "radius")
	return r > 0 and r or 325
end
local function pactDelay(ctx)
	local d = Cast.Val(ctx, PACT, "delay")
	return d > 0 and d or 1.5
end
local function pounceDist(ctx)
	local d = Cast.Val(ctx, POUNCE, "pounce_distance")
	return d > 0 and d or 700
end
local function pounceSpeed(ctx)
	local s = Cast.Val(ctx, POUNCE, "pounce_speed")
	return s > 0 and s or 933
end

-- Would a Pounce now hit v? (facing the place v will be when he gets there; the degrees allowed grow for a sloppy bot)
function H.PounceHits(ctx, v)
	if v == nil or v.unit == nil then return false end
	local d = L.Dist(ctx, v)
	local reach = pounceDist(ctx)
	if d > reach + 60 or d < 100 then return false end
	local at = Cast.Lead(ctx, v, pounceSpeed(ctx), 0) or v.loc
	if U.dist(ctx.me.loc, at) > reach + 40 then return false end
	local tol = 12
	if L.Sloppy(ctx, "pounceangle", 0.7, 5) then tol = 40 end
	if L.Steady(v) < 0.35 and not L.Disabled(v) and not L.Sloppy(ctx, "pouncejuke", 0.6, 5) then return false end
	return U.angleTo(ctx.bot, at) <= tol
end

-- the bot is held in a way a Pact pulse removes (root, leash / slow modifiers it can see on itself)
local function heldByDebuff(ctx)
	if ctx.me.rooted then return true end
	local bot = ctx.bot
	for _, m in ipairs({ "modifier_slark_pounce_leash", "modifier_rod_of_atos_debuff", "modifier_item_diffusal_blade_slow" }) do
		local ok, v = pcall(bot.HasModifier, bot, m)
		if ok and v then return true end
	end
	return false
end

-- the Pact is pending: pulses still to come
local function pactPending(ctx)
	local m = L.Mem(ctx)
	return m.pactAt ~= nil and GameTime() - m.pactAt < pactDelay(ctx) + 1.0
end

function H.Farm(ctx, group)
	if not Cast.Ready(ctx, PACT) or ctx.me.manaPct < 0.35 or #L.Foes(ctx, 1200) > 0 then return nil end
	local n = L.CountAt(group and group.units or ctx.creeps.neutral or {}, ctx.me.loc, pactR(ctx) - 60)
	if n >= 3 then
		L.Mem(ctx).pactAt = GameTime()
		return L.O(PACT, "self", "pact farm " .. n, 0.4)
	end
	return nil
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local t = GameTime()
	local foes = L.Foes(ctx, 1400)
	local r = pactR(ctx)

	-- 0. Pact off a root / leash: a strong Slark casts at once, a weak one is late (reaction is the core's) or forgets
	if Cast.Ready(ctx, PACT) and heldByDebuff(ctx) and #foes > 0 and not pactPending(ctx) and L.Knows(ctx, "pactdispel", 0.2) then
		hm.pactAt = t
		return L.O(PACT, "self", "pact dispel", 0.92, { instant = true })
	end

	-- 1. Shadow Dance: about to die under hits (the bot is focused); weak: at full hp at the start
	if Cast.Ready(ctx, DANCE) and #foes > 0 and (sit == "fight" or sit == "retreat") then
		local threat = F.threatToMe or 0
		local life = me.hp / math.max(1, threat)
		local hit = me.lastHitByHero < 1.5
		if hit and (life < L.Est(ctx, "dancelife", 3.0) or me.hpPct < L.Est(ctx, "dancehp", 0.3)) then
			return L.O(DANCE, "self", "dance save", 0.93, { instant = true })
		end
		if sit == "fight" and L.Sloppy(ctx, "danceearly", 0.5, 8) and me.hpPct > 0.8 then
			return L.O(DANCE, "self", "dance early", 0.6)
		end
	end

	-- 2. Depth Shroud (shard) on a team-mate about to die
	if Cast.Ready(ctx, SHROUD) and (sit == "fight" or sit == "retreat" or sit == "defend") then
		local a = Fight.Save(ctx)
		if a ~= nil and a.unit ~= nil and a.unit ~= ctx.bot and L.Dist(ctx, a) < Cast.Range(ctx, SHROUD) + 100 then
			return L.O(SHROUD, "point", "shroud save", 0.9, { loc = a.loc, walk = false })
		end
	end

	if sit == "retreat" then
		local near = foes[1]
		-- Pounce away: only when facing safety already (the retreat walk turns him)
		if near ~= nil and Cast.Ready(ctx, POUNCE) and L.Dist(ctx, near) < 900 and ctx.safe ~= nil then
			if U.angleTo(ctx.bot, ctx.safe) <= 20 then return L.O(POUNCE, "self", "pounce out", 0.86, { instant = true }) end
		end
		-- a Pact on the chaser who is on him (the pulse on the way out)
		if near ~= nil and Cast.Ready(ctx, PACT) and L.Dist(ctx, near) < r and not pactPending(ctx) then
			hm.pactAt = t
			return L.O(PACT, "self", "pact chaser", 0.7)
		end
		return nil
	end

	if sit == "fight" or sit == "lane" or sit == "gank" then
		local v = F.target
		local go = sit == "fight" and (F.shouldFight or F.targetWhy == "kill")
		if v ~= nil and v.unit ~= nil and v.live then
			local d = L.Dist(ctx, v)
			-- 3. the Pact -> Pounce sequence: Pact first when about to pounce (it lands with him); a weak Slark pounces
			--    first and pacts late
			if go and Cast.Ready(ctx, POUNCE) and d > me.range + 100 and d < pounceDist(ctx) + 60 then
				local landT = d / pounceSpeed(ctx)
				if Cast.Ready(ctx, PACT) and not pactPending(ctx) and L.Knows(ctx, "pactpounce", 0.35) then
					hm.pactAt = t
					hm.pounceAt = t + math.max(0.05, pactDelay(ctx) - landT - 0.2)
					return L.O(PACT, "self", "pact before pounce", 0.85, { instant = true })
				end
				local wait = hm.pounceAt ~= nil and t < hm.pounceAt and pactPending(ctx)
				if not wait and H.PounceHits(ctx, v) then
					hm.pounceAt = nil
					return L.O(POUNCE, "self", "pounce", 0.84, { instant = true })
				end
			end
			-- 4. Pact on him: the pulse lands while they are in range (in melee now, or leashed / disabled)
			if go and Cast.Ready(ctx, PACT) and not pactPending(ctx) and d <= r - 60 then
				hm.pactAt = t
				return L.O(PACT, "self", "pact fight", 0.75)
			end
			-- 5. Shiv on the hero he hits (trades and fights); a weak Slark forgets it
			if Cast.Ready(ctx, SHIV) and not L.Immune(v) and d <= me.range + me.hull + 80 then
				if (go or (sit == "lane" and me.manaPct > 0.4 and ctx.danger < 0.8)) and not L.Sloppy(ctx, "shivforget", 0.6, 6) then
					return L.O(SHIV, "target", "shiv", 0.6, { target = v.unit, attack = true, walk = false })
				end
			end
		end
		-- 6. lane: Pact on a hero in its radius beside a wave it also clears (mana to spare)
		if sit == "lane" and Cast.Ready(ctx, PACT) and me.manaPct > L.Est(ctx, "pl", 0.6) and not pactPending(ctx) then
			local near = L.Foes(ctx, r - 80)
			if #near > 0 and L.CountAt(ctx.creeps.enemy, me.loc, r) >= 2 then
				hm.pactAt = t
				return L.O(PACT, "self", "pact lane", 0.5)
			end
		end
	end

	if sit == "farm" or sit == "push" then
		local o = H.Farm(ctx, { units = (sit == "farm" and #(ctx.creeps.neutral or {}) > 0) and ctx.creeps.neutral or ctx.creeps.enemy })
		if o ~= nil then return o end
	end
	return nil
end

-- Lane: a melee carry who trades only with Shiv and Pact up; standing in the wave for Essence Shift hits.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, 0.35)
	return plan
end

return H
