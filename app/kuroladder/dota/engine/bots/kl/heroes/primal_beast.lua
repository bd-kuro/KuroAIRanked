-- Primal Beast (heroes_a). Positions: 3, 2.
--
-- Onslaught (point: charges up to 1.7 s in place, then runs up to 2000 at 1200/s; heroes hit are knocked aside,
--   stunned 0.7-1.6 s and take 75-360): the initiation and the escape. Released early (Onslaught Release) for a
--   shorter run. Strong use: charged for the distance to the target (released on time) into two heroes or the
--   isolated one, away from them to get out; weak use: released at the wrong time (short of them or far past), or
--   charged into five.
-- Trample (no target, 5.5 s: damage around each step): on while he runs through them in a fight, and on camps / waves.
-- Uproar (no target, needs stacks from damage taken: a 900 roar that slows and pushes, armor on him): released in a
--   fight once he has stacks; a weak Beast releases it with one stack.
-- Rock Throw (shard, point 550-1800: lands later, stuns 1.4 s): the long-range stun on a clump or a held hero.
-- Pulverize (ult, channel 2.3 s, unit 200: picks the hero up and slams him 3 times, splash 575 around): on the focus
--   after the Onslaught stun, on the hero who would run. Weak use: while three others hit him (the channel is broken
--   or he dies in it).
-- Colossal (innate): more health, bigger, slow resistance.
-- Combos: Onslaught -> Trample -> Pulverize; Uproar when stacked.
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local A = require(GetScriptDirectory() .. "/kl/heroes/lib/hlib_heroes_a")
local H = {}
H.name = "npc_dota_hero_primal_beast"

local ONS, TRAMPLE, UPROAR, ROCK, RELEASE, PULV = "primal_beast_onslaught", "primal_beast_trample", "primal_beast_uproar",
	"primal_beast_rock_throw", "primal_beast_onslaught_release", "primal_beast_pulverize"
H.spells = { [ONS] = { manual = true }, [TRAMPLE] = { manual = true }, [UPROAR] = { manual = true }, [ROCK] = { manual = true },
	[RELEASE] = { manual = true }, [PULV] = { manual = true } }
H.items = { blink = { mode = "init" }, bkb = { minHeroes = 2 } }

-- seconds of charge for a run of `dist` (GUESS: distance grows linearly with the charge up to max_distance at
-- max_charge_time; the files give both ends but not the curve)
function H.ChargeFor(ctx, dist)
	local maxD = Cast.Val(ctx, ONS, "max_distance")
	if maxD <= 0 then maxD = 2000 end
	local maxT = Cast.Val(ctx, ONS, "max_charge_time")
	if maxT <= 0 then maxT = 1.7 end
	return U.clamp(dist / maxD, 0.12, 1) * maxT
end
-- Uproar stacks (GUESS: modifier name), nil when the client does not say
local function uproarStacks(ctx)
	local bot = ctx.bot
	local ok, idx = pcall(bot.GetModifierByName, bot, "modifier_primal_beast_uproar")
	if not ok or type(idx) ~= "number" or idx < 0 then return nil end
	local ok2, n = pcall(bot.GetModifierStackCount, bot, idx)
	if ok2 and type(n) == "number" then return n end
	return nil
end

local function startCharge(ctx, loc, why, prio)
	local m = L.Mem(ctx)
	local d = U.dist(ctx.me.loc, loc) + 100
	local need = H.ChargeFor(ctx, d)
	-- the release time as this bot judges it (a held error that shrinks with rating)
	need = L.Est(ctx, "onsrelease", need)
	local t = GameTime()
	local o = L.O(ONS, "point", why, prio, { loc = loc })
	m.ons = { created = t, need = need, till = t + 1.5, order = o }
	return o
end

-- the charge in progress: started when the core issued the cast (ctx.mem.lastCast); nil when none
local function charging(ctx)
	local m = L.Mem(ctx)
	local o = m.ons
	if o == nil then return nil end
	local lc = ctx.mem.lastCast
	if o.at == nil and lc ~= nil and lc.name == ONS and lc.at >= o.created then o.at = lc.at end   -- kept: later casts replace lastCast
	if o.at ~= nil then
		if GameTime() - o.at > 2.4 then m.ons = nil return nil end
		return o.at
	end
	if GameTime() > o.till then m.ons = nil end
	return nil
end
H.Charging = charging

-- while charging: release on time (the bot holds still: H.Propose keeps a custom intent that only releases)
local function releaseOrder(ctx)
	local m = L.Mem(ctx)
	local at = charging(ctx)
	if at == nil then return nil end
	if GameTime() - at >= m.ons.need and Cast.Ready(ctx, RELEASE) then
		m.ons = nil
		return L.O(RELEASE, "self", "onslaught release", 0.95, { instant = true })
	end
	return nil
end
H.ReleaseOrder = releaseOrder

function H.Propose(ctx, out)
	if charging(ctx) ~= nil then
		out[#out + 1] = { kind = "custom", score = 0.93, src = "hero", ttl = 0.3, urgent = true, why = "onslaught charging", modeKind = "attack",
			act = function(c, it)
				local r = releaseOrder(c)
				if r ~= nil then Cast.Issue(c, r) end
				return true
			end }
	end
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local m = L.Mem(ctx)
	if charging(ctx) ~= nil then return releaseOrder(ctx) end
	if m.ons ~= nil and Cast.Ready(ctx, ONS) then return m.ons.order end      -- still being issued (reaction / turn)
	local foes = L.Foes(ctx, 1600)
	local go = A.Go(ctx, sit)
	local v = A.Target(ctx)

	-- 1. Onslaught out of a lost spot (away from them, toward safety)
	if sit == "retreat" and Cast.Ready(ctx, ONS) and #L.Foes(ctx, 800) > 0 and ctx.safe ~= nil and #L.Foes(ctx, 350) == 0 then
		return startCharge(ctx, U.toward(me.loc, ctx.safe, 1400), "onslaught out", 0.86)
	end
	if #foes == 0 then return nil end

	-- 2. Pulverize: the held / focus hero in reach, when not too many are on him
	if Cast.Ready(ctx, PULV) and go and v ~= nil and not L.Immune(v) and L.Dist(ctx, v) < Cast.Range(ctx, PULV) + 120 then
		local onMe = #L.Foes(ctx, 700) - 1
		local safe = onMe <= 1 or A.Held(v) or L.Sloppy(ctx, "pulvcrowd", 0.6, 6)
		if safe then return L.O(PULV, "target", "pulverize", 0.86, { target = v.unit }) end
	end

	-- 3. Onslaught in: onto two in a line, or the target his team can follow
	if Cast.Ready(ctx, ONS) and go and v ~= nil and not L.Immune(v) then
		local d = L.Dist(ctx, v)
		local theirs = #L.Foes(ctx, 800, v.loc)
		local ok = d > 300 and d < 1800 and (theirs <= 2 or #L.Allies(ctx, 1200) >= 2 or L.Sloppy(ctx, "onsfive", 0.6, 8))
		if ok then return startCharge(ctx, L.Toward(ctx, v.loc, d), "onslaught in", 0.84) end
	end

	-- 4. Uproar with stacks in a fight
	if Cast.Ready(ctx, UPROAR) and (go or sit == "retreat") and #A.Hittable(ctx, 850) > 0 then
		local n = uproarStacks(ctx)
		local need = 3
		if L.Sloppy(ctx, "uproarone", 0.6, 6) then need = 1 end
		if n == nil or n >= need then return L.O(UPROAR, "self", "uproar", 0.7) end
	end

	-- 5. Trample: in the middle of them
	if Cast.Ready(ctx, TRAMPLE) and (go or sit == "retreat") and #A.Hittable(ctx, 450) > 0 then return L.O(TRAMPLE, "self", "trample", 0.65) end

	-- 6. Rock Throw (shard): a held hero or a clump at range
	if Cast.Ready(ctx, ROCK) and go then
		local minR = Cast.Val(ctx, ROCK, "min_range")
		if minR <= 0 then minR = 550 end
		for _, w in ipairs(A.Hittable(ctx, Cast.Range(ctx, ROCK))) do
			local d = L.Dist(ctx, w)
			if d > minR and (A.Held(w) or L.Steady(w) > 0.85) then return L.O(ROCK, "point", "rock throw", 0.7, { target = w, aim = "lead" }) end
		end
	end
	return nil
end

-- camps and waves: Trample on three
function H.Farm(ctx, group)
	if not Cast.Ready(ctx, TRAMPLE) or ctx.me.manaPct < 0.4 then return nil end
	if L.CountAt(group.units or {}, ctx.me.loc, 350) >= 3 and L.Knows(ctx, "tramplefarm", 0.3) then return L.O(TRAMPLE, "self", "trample farm", 0.35) end
	return nil
end
return H
