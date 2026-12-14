-- KuroLadder engine: position 3, the offlaner. Pressure in lane when the lane is won, survival and experience when it
-- is not (behind the wave, inside experience range, last hits second), aggro draws to pull a wave frozen at their
-- tower, a pull of our own camp when it is frozen and the bot is zoned, the Wisdom Shrine on our side every 7:00, the
-- Lotus Pool by our offlane tower when hurt; after the lane it makes space (pushes the lane away from our carry and
-- shows itself), initiates fights from the front, takes the Tormentor with the team and enemy outposts on the way.
--
-- Rules (each has a test in tests/lua/roles_core_tests.lua): P3-LANE P3-SOAK P3-AGGRO P3-PULL P3-SHRINE P3-LOTUS
-- P3-SPACE P3-FIGHT P3-INIT P3-TORMENTOR P3-OUTPOST
local U = require(GetScriptDirectory() .. "/kl/util")
local CC = require(GetScriptDirectory() .. "/kl/roles/cores")
local PL = require(GetScriptDirectory() .. "/kl/roles/prolane")
local LT = require(GetScriptDirectory() .. "/kl/roles/late")
local R = {}
R.pos = 3
local max, min = math.max, math.min

local function laneEnd(ctx)
	local S = U.skill()
	if S and S.LaneEnd then
		local ok, v = pcall(S.LaneEnd, ctx.bot)
		if ok and type(v) == "number" then return v end
	end
	return U.knob("rc_lane_end3", 600)
end
function R.InLane(ctx) return (ctx.t or DotaTime()) < laneEnd(ctx) end

-- the lane read now: "win" "even" "lose", from the bot's own fight read with the lane's heroes in it
local function laneState(ctx)
	local F = ctx.fight
	local foes = 0
	for _, v in ipairs(ctx.foes or {}) do if v.live then foes = foes + 1 end end
	if foes == 0 or F == nil then return "even", 0.5 end
	local odds = F.odds or 0.5
	if odds > U.knob("rc_p3_win", 0.58) then return "win", odds end
	-- (review 13) the offlaner faces two of theirs nearly all lane (their carry and support), and against two it always
	-- reads under 0.4: "lost" is judged against what an offlane facing two normally reads (rc_p3_lose_1v2), not against
	-- an even lane
	local lose = U.knob("rc_p3_lose", 0.4)
	if foes >= 2 then lose = U.knob("rc_p3_lose_1v2", 0.25) end
	if odds < lose then return "lose", odds end
	return "even", odds
end
R.LaneState = laneState

-- P3-LANE: won lane: trade and stand between their carry and the wave; even: trade when free; lost (or hurt):
-- P3-SOAK: experience before last hits: behind the wave by rc_p3_soak (inside the 1500 experience range), last hits
-- only when they are safe, no harass.
function R.Lane(ctx)
	local me = ctx.me
	local st = laneState(ctx)
	local plan
	if st == "win" then
		plan = { posture = "zone", lastHit = 1.0, deny = 0.8, harass = 0.6, equilibrium = "hold", standOff = -60 }
	elseif st == "lose" or (me.hpPct or 1) < 0.4 then
		-- (review 14) soaking still takes every last hit in reach: lastHit 1, and no further back than it can walk in
		plan = { posture = "safe", lastHit = 1, deny = 0.4, harass = 0.05, equilibrium = "hold", standOff = min(U.knob("rc_p3_soak", 450), CC.MaxStandOff(ctx)) }
		if st == "lose" then CC.note(ctx, "soak", "pos3 lane lost: soaking experience", 20) end
	else
		plan = { posture = "trade", lastHit = 0.9, deny = 0.8, harass = 0.4, equilibrium = "hold", standOff = 0 }
	end
	plan.harass = plan.harass * (0.6 + 0.8 * (ctx.P.aggr or 0.5))
	-- (prolane) PL-RECOVER, PL-SPIKE
	return PL.OffLane(ctx, plan, st)
end

-- the enemy tower in this lane is close to where the waves meet: the lane is frozen on their side
local function frozenAtTheirs(ctx)
	local tw = ctx.towers and ctx.towers.enemy
	if tw == nil or not U.valid(tw) then return false end
	local tl = tw:GetLocation()
	for _, c in ipairs(ctx.creeps.enemy or {}) do
		if U.valid(c) and U.dist(c:GetLocation(), tl) < U.knob("rc_frozen_dist", 1250) then return true end
	end
	local front = CC.Front(ctx, ctx.lane or CC.OffLane(ctx.team))
	return front ~= nil and U.dist(front, tl) < U.knob("rc_frozen_dist", 1250)
end
R.Frozen = frozenAtTheirs

-- P3-PULL: our camp nearest the lane, pulled into our wave when the lane is frozen at their tower and the bot is
-- zoned (the 7.42 rule: pulled creeps walk up to 25% slower, so the pull stays a reset, not a stall).
local function pullIntent(ctx)
	local t = ctx.t
	local s = CC.sec(t)
	if s < U.knob("rc_pull_from", 12) or s > U.knob("rc_pull_to", 18) then return nil end
	if laneState(ctx) == "win" then return nil end
	if not frozenAtTheirs(ctx) then return nil end
	local front = CC.Front(ctx, ctx.lane or CC.OffLane(ctx.team))
	if front == nil then return nil end
	local best, bd
	for _, c in ipairs(CC.Camps()) do
		if c.team == ctx.team and c.tier ~= "ancient" then
			local d = U.dist(c.loc, front)
			local alive = CC.CampState(ctx, c)
			if alive and d < U.knob("rc_pull_camp", 2600) and (bd == nil or d < bd) then best, bd = c, d end
		end
	end
	if best == nil then return nil end
	if not CC.notices(ctx, "pull3", 0.05, 0.85, 50) then return nil end
	return { kind = "pull", loc = best.loc, score = 0.58, src = "role", ttl = 6, data = { camp = best, to = front },
		act = CC.Exec("pull", R.PullFallback), why = "pos3 pull " .. best.tier .. ": lane frozen at their tower" }
end
-- without a core pull executor: walk to the camp, hit a neutral, walk to the wave
function R.PullFallback(ctx, intent)
	local d = intent.data
	local now = GameTime()
	if d.hitAt == nil then
		if U.dist(ctx.me.loc, intent.loc) > 500 then return ctx.act.safeMove(intent.loc) end
		for _, u in ipairs(ctx.creeps.neutral or {}) do
			if U.valid(u) and U.dist(u:GetLocation(), intent.loc) < 600 then
				if ctx.act.attack(u, { kind = "pull" }) then
					if ctx.acted == "attack" then d.hitAt = now end
					return true
				end
				return false
			end
		end
		return ctx.act.safeMove(intent.loc)
	end
	if d.to ~= nil and now - d.hitAt < 6 then return ctx.act.move(d.to) end
	return false
end

-- P3-SHRINE: our Wisdom Shrine (offlane-side jungle, between tier 1 and 2) when it fills, every 7:00.
local function shrineIntent(ctx)
	local t = ctx.t
	local at = CC.NextShrine(t, U.knob("rc_shrine_grace", 20))
	local o, d = CC.NearestObject(ctx, "shrine", ctx.me.loc, ctx.team)
	if o == nil then return nil end
	local travel = d / max(250, ctx.me.ms or 300)
	if t < at - travel - U.knob("rc_shrine_lead", 3) or t > at + U.knob("rc_shrine_grace", 20) then return nil end
	if d > U.knob("rc_shrine_dist", 4500) then return nil end
	if not CC.notices(ctx, "shrine" .. at, 0.2, 0.95, 60) then return nil end
	if CC.Risk(ctx, o.loc, 1200) > U.knob("rc_shrine_risk", 0.9) or (ctx.me.hpPct or 1) < 0.3 then return nil end
	return { kind = "custom", loc = o.loc, score = 0.6, src = "role", ttl = 4, modeKind = "roam", act = CC.GoHold(150),
		why = string.format("pos3 wisdom shrine %d:%02d", math.floor(at / 60), at % 60) }
end

-- P3-LOTUS: the Lotus Pool by our offlane tower when hurt or out of mana and a lotus should be there.
local function lotusIntent(ctx)
	local r = CC.mem(ctx)
	local t = ctx.t
	local me = ctx.me
	if (me.hpPct or 1) > U.knob("rc_lotus_hp", 0.6) and (me.manaPct or 1) > U.knob("rc_lotus_mana", 0.35) then return nil end
	local made = CC.LotusCount(t)
	if made < 1 then return nil end
	if r.lotusAt ~= nil and t - r.lotusAt < CC.T.lotusEvery then return nil end
	local o, d = CC.NearestObject(ctx, "lotus", me.loc, ctx.team)
	if o == nil or d > U.knob("rc_lotus_dist", 2200) then return nil end
	if CC.Risk(ctx, o.loc, 1200) > U.knob("rc_lotus_risk", 0.7) then return nil end
	if not CC.notices(ctx, "lotus", 0.1, 0.9, 30) then return nil end
	local hold = CC.GoHold(250)
	return { kind = "custom", loc = o.loc, score = 0.52, src = "role", ttl = 4, modeKind = "roam",
		act = function(c2, it)
			if U.dist(c2.me.loc, it.loc) <= 300 then
				it.data = it.data or {}
				it.data.inAt = it.data.inAt or GameTime()
				if GameTime() - it.data.inAt > 2.5 then CC.mem(c2).lotusAt = c2.t return false end
			end
			return hold(c2, it)
		end,
		why = string.format("pos3 lotus pool: hp %.0f%% mana %.0f%%", (me.hpPct or 1) * 100, (me.manaPct or 1) * 100) }
end

-- ------------------------------------------------------------------------------------------------ after the lane
-- P3-SPACE: push the lane away from our carry and be seen there; not into the fog when most of them are missing.
local function spaceIntent(ctx)
	-- (late.lua) no space push while the team groups ahead; behind, only lanes on our half
	local noSplit, nsWhy = LT.NoSplit(ctx)
	if noSplit and nsWhy == "grouping" then return nil end
	local W = ctx.W
	local carry
	if W and W.allies then
		for _, a in pairs(W.allies) do if a.alive and a.pos == 1 and a.loc then carry = a end end
	end
	local missing = CC.Missing(ctx)
	local best, bestS
	for _, lane in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local f = CC.Front(ctx, lane)
		if f ~= nil then
			local depth = CC.FrontAmount(ctx, lane)
			local away = carry and U.dist(f, carry.loc) or 4000
			local s = away / 4000 - CC.Risk(ctx, f, 1800) - math.abs(depth - 0.5) - U.dist(f, ctx.me.loc) / 8000
			local deepest = (noSplit and nsWhy == "behind") and U.knob("kl_lt_behind_wave", 0.5) or 0.75
			if depth < deepest and (bestS == nil or s > bestS) then best, bestS = lane, s end
		end
	end
	if best == nil then return nil end
	local f = CC.Front(ctx, best)
	if missing >= 3 and CC.FrontAmount(ctx, best) > 0.5 and CC.notices(ctx, "spacemiss", 0.25, 0.95, 10) then return nil end
	local score = 0.53 + (CC.HasItem(ctx, "item_blade_mail") and 0.02 or 0) + (carry and 0.03 or 0)
	return { kind = "push", lane = best, loc = f, score = score, src = "role", ttl = 4,
		why = string.format("pos3 space: push %s, away from our carry", ({ [LANE_TOP] = "top", [LANE_MID] = "mid", [LANE_BOT] = "bot" })[best] or "?") }
end

-- P3-FIGHT / P3-INIT: the offlaner goes to every fight it can reach in time and turns them (bench 58-64% fight
-- participation, highest of the cores at tier 1).
local function fightRule(ctx, out)
	local spot = CC.TeamFight(ctx)
	if spot == nil then return false end
	local gain, with, eta = CC.JoinValue(ctx, spot)
	gain = gain + CC.err(ctx, "join", 0.12, 8)
	local need = U.knob("rc_p3_join_gain", 0.08) - 0.05 * ((ctx.P.aggr or 0.5) - 0.5) * 2
	if eta > U.knob("rc_join_eta3", 18) or with < U.knob("rc_join_odds3", 0.45) or gain < need then return false end
	local score = U.clamp(0.6 + gain * 1.2 + (with - 0.5) * 0.3, 0.6, 0.88)
	local why = string.format("pos3 join fight: +%.2f odds (%.2f), eta %.0fs", gain, with, eta)
	if spot.dist > U.knob("kl_tp_min", 3500) and CC.TPReady(ctx) then
		out[#out + 1] = { kind = "tp", loc = U.toward(spot.loc, ctx.base or spot.loc, 700), score = score, src = "role", ttl = 4, why = why .. " (tp)" }
	else
		out[#out + 1] = { kind = "fight", loc = spot.loc, score = score, src = "role", ttl = 3, why = why, data = { join = true } }
	end
	return true
end

-- P3-TORMENTOR: with the team near it (or alone when strong), no enemy known near, from 15:00.
local function tormentorIntent(ctx)
	local t = ctx.t
	if t < CC.T.tormentorFirst then return nil end
	local o, d = CC.NearestObject(ctx, "tormentor", ctx.me.loc)
	if o == nil or d > U.knob("rc_torm_dist", 3500) then return nil end
	if o.unit ~= nil and not U.valid(o.unit) then return nil end
	if o.seenAt ~= nil and GameTime() - o.seenAt > 90 and o.unit == nil then return nil end
	local allies = 0
	if ctx.W and ctx.W.allies then
		for _, a in pairs(ctx.W.allies) do
			if a.alive and a.unit ~= ctx.bot and a.loc and U.dist(a.loc, o.loc) < 2000 then allies = allies + 1 end
		end
	end
	local strong = (ctx.me.level or 1) >= U.knob("rc_torm_solo_lvl", 20) and (ctx.me.hpPct or 1) > 0.8
	if allies < U.knob("rc_torm_allies", 2) and not strong then return nil end
	if CC.Risk(ctx, o.loc, 2500) > U.knob("rc_torm_risk", 0.5) then return nil end
	if not CC.notices(ctx, "torm", 0.1, 0.9, 30) then return nil end
	return { kind = "custom", loc = o.loc, target = o.unit, score = 0.55, src = "role", ttl = 4, modeKind = "roam",
		act = function(c2, it)
			local u = it.target
			if u ~= nil and U.seen(u) and U.dist(c2.me.loc, u:GetLocation()) < 900 then return c2.act.attack(u, { kind = "farm" }) end
			return c2.act.safeMove(it.loc)
		end,
		why = string.format("pos3 tormentor with %d allies", allies) }
end

-- P3-OUTPOST: an enemy-held outpost close to where it already is, when nobody of theirs is known near (unverified
-- in the API: capture is a right-click on the outpost).
local function outpostIntent(ctx)
	local o, d = CC.NearestObject(ctx, "outpost", ctx.me.loc)
	if o == nil or o.team == ctx.team or o.unit == nil or not U.valid(o.unit) then return nil end
	if d > U.knob("rc_outpost_dist", 1800) then return nil end
	if CC.Risk(ctx, o.loc, 1600) > U.knob("rc_outpost_risk", 0.4) then return nil end
	return { kind = "custom", loc = o.loc, target = o.unit, score = 0.42, src = "role", ttl = 4, modeKind = "roam",
		act = function(c2, it) return c2.act.attack(it.target, { kind = "farm" }) end, why = "pos3 take their outpost" }
end

function R.FarmRoute(ctx)
	local t = ctx.t or DotaTime()
	local lanes = { CC.OffLane(ctx.team) }
	if t > U.knob("rc_alllanes_from", 840) then lanes = { CC.OffLane(ctx.team), LANE_MID } end
	return CC.Route(ctx, LT.RouteOpts(ctx, { lanes = lanes, deep = false, ancients = true }))
end

-- (prolane PL-WAVEFIRST) the role's proposals pass the wave-first filter
local propose
function R.Propose(ctx, out)
	local n0 = #out
	propose(ctx, out)
	PL.WaveFilter(ctx, out, n0)
	LT.FarmClock(ctx)
end
function propose(ctx, out)
	if U.every(ctx.mem, "rc_seecamps", 0.5) then CC.SeeCamps(ctx) CC.SeeWaves(ctx) end
	CC.Spike(ctx)
	local t = ctx.t
	local inLane = R.InLane(ctx)
	if inLane then
		CC.LaneRead(ctx)
		local L = CC.mem(ctx).lane
		-- P3-AGGRO: the wave meets at their tower: draw it out
		if frozenAtTheirs(ctx) and (L.aggroAt == nil or GameTime() - L.aggroAt > 8) and CC.notices(ctx, "aggro3", 0.03, 0.75, 8) then
			local it = CC.AggroDraw(ctx, "pos3 aggro draw: wave at their tower")
			if it ~= nil then L.aggroAt = GameTime() out[#out + 1] = it end
		end
		local p = pullIntent(ctx)
		if p ~= nil then out[#out + 1] = p end
		-- (prolane) PL-RECOVER: the state is kept on decision ticks too (the lane executor is not running during a
		-- trip; review 13: the plan outlived level 6), then the recovery pull, then the push after 6 or a gank
		PL.OffState(ctx, laneState(ctx))
		PL.OffPropose(ctx, out)
	end
	PL.Itemize(ctx)
	local s = shrineIntent(ctx)
	if s ~= nil then out[#out + 1] = s end
	local l = lotusIntent(ctx)
	if l ~= nil then out[#out + 1] = l end
	if not inLane then
		fightRule(ctx, out)
		local tm = tormentorIntent(ctx)
		if tm ~= nil then out[#out + 1] = tm end
		local op = outpostIntent(ctx)
		if op ~= nil then out[#out + 1] = op end
		local sp = spaceIntent(ctx)
		if sp ~= nil then out[#out + 1] = sp end
		local route = R.FarmRoute(ctx)
		local step = route[1]
		if step ~= nil and CC.FoesNear(ctx, U.knob("rc_farm_foe", 1100)) == 0 then
			out[#out + 1] = { kind = "farm", loc = step.loc, lane = step.lane, score = CC.FoesNear(ctx, 1500) > 0 and 0.38 or 0.48, src = "role", ttl = 2.5, data = { route = route, camp = step.camp },
				why = string.format("pos3 farm %s %.0fg/s", step.kind, step.rate or 0) }
		end
	end
end

function R.Weights(ctx)
	local w = { lane = 1, farm = 1, fight = 1.08, push = 1.05, defend = 1.05, rune = 0.6, gank = 0.9, roshan = 1, base = U.knob("rc_base_w3", 1) }
	if R.InLane(ctx) and laneState(ctx) == "lose" then w.fight = 0.8 end
	return w
end

-- the hero can start a fight: blink, or a stun / root / taunt with an area on its bar
function R.CanInit(ctx)
	if CC.HasItem(ctx, "item_blink") or CC.HasItem(ctx, "item_overwhelming_blink") or CC.HasItem(ctx, "item_swift_blink") or CC.HasItem(ctx, "item_arcane_blink") then return true end
	local hd = CC.HeroData()[ctx.name]
	local AD = CC.AbilityData()
	if hd and hd.abilities then
		for _, ab in ipairs(hd.abilities) do
			local row = AD[ab]
			if row and row.tags then
				local init, aoe, lock = false, false, false
				for _, tg in ipairs(row.tags) do
					if tg == "init" then init = true elseif tg == "aoe" then aoe = true elseif tg == "stun" or tg == "taunt" or tg == "root" then lock = true end
				end
				if init or (aoe and lock) then return true end
			end
		end
	end
	return false
end

-- P3-INIT: from the front; starts the fight when it has the tools, else follows the initiator and soaks.
function R.Stance(ctx, F)
	return { line = "front", first = R.CanInit(ctx) and "init" or "follow" }
end

function R.Buyback(ctx, respawnIn, cost) return CC.Buyback(ctx, respawnIn, cost) end

return CC.Guard(R)
