-- KuroLadder engine: position 1, the carry. Safe lane with the support (last hits first, denies, the lane held near
-- our tower, an aggro draw when the wave slips toward theirs), leaving a lost lane for the jungle, then farming
-- lanes and camps in efficient loops (stacks the supports made, ancients when the kit allows, the enemy jungle when
-- the team has made space), fighting when the fight is worth more than the farm (an item about to finish keeps a
-- carry farming unless the fight is decisive), split pushing a far lane when the enemies show elsewhere, and in the
-- late game playing from the back and keeping buyback gold.
--
-- Rules (each has a test in tests/lua/roles_core_tests.lua): P1-LANE P1-FREEZE P1-AGGRO P1-GIVEUP P1-PUSHOUT
-- P1-LANESTACK P1-FARM P1-ANCIENT P1-SPACE P1-ITEM P1-FIGHT P1-SPLIT P1-LATE P1-BUYBACK
local U = require(GetScriptDirectory() .. "/kl/util")
local CC = require(GetScriptDirectory() .. "/kl/roles/cores")
local PL = require(GetScriptDirectory() .. "/kl/roles/prolane")
local LT = require(GetScriptDirectory() .. "/kl/roles/late")
local R = {}
R.pos = 1
local max, min = math.max, math.min

local function laneEnd(ctx)
	local S = U.skill()
	if S and S.LaneEnd then
		local ok, v = pcall(S.LaneEnd, ctx.bot)
		if ok and type(v) == "number" then return v end
	end
	return U.knob("rc_lane_end1", 600)
end
R.LaneEnd = laneEnd

function R.InLane(ctx)
	local r = CC.mem(ctx)
	return (ctx.t or DotaTime()) < laneEnd(ctx) and r.leftLane == nil
end

-- ------------------------------------------------------------------------------------------------ lane
-- P1-LANE: last hits first, every deny the support leaves, trades only when the matchup gives free hits.
-- P1-FREEZE: in a lane it reads as lost (or against a kill lane) the wave is kept by our tower; when both of
-- their laners are gone it pushes for tower damage.
function R.Lane(ctx)
	local me = ctx.me
	local r = CC.mem(ctx)
	local plan = { posture = "farm", lastHit = 1.0, deny = 0.9, harass = 0.15, equilibrium = "hold", standOff = 0 }
	-- trade only when it is free: a ranged carry against melee laners
	local melee, n = 0, 0
	for _, v in ipairs(ctx.foes or {}) do
		if v.live then n = n + 1 if v.melee then melee = melee + 1 end end
	end
	if not me.melee and n > 0 and melee == n then plan.harass = 0.35 end
	plan.harass = plan.harass * (0.6 + 0.8 * (ctx.P.aggr or 0.5))
	local L = r.lane
	local pressure = L.pressure or 0
	if pressure > U.knob("rc_freeze_pressure", 25) and CC.FrontAmount(ctx, ctx.lane or CC.SafeLane(ctx.team)) < U.knob("rc_freeze_front", 0.5) then
		plan.equilibrium = "freeze"
		plan.posture = "farm"
		plan.harass = 0
		plan.standOff = 120
		CC.note(ctx, "freeze", "freeze: lane pressure " .. math.floor(pressure) .. "s", 20)
	end
	if r.pushOut then plan.equilibrium = "push" plan.posture = "trade" end
	if (me.hpPct or 1) < 0.4 then plan.posture, plan.harass, plan.standOff = "safe", 0, max(plan.standOff, 200) end
	-- (prolane) PL-WEAK, PL-LVL6, PL-SPIKE
	return PL.CarryLane(ctx, plan)
end

local function laneRules(ctx, out)
	local r = CC.mem(ctx)
	local t = ctx.t
	local L = CC.LaneRead(ctx)
	-- P1-GIVEUP: lost lane (two minutes of losing reads and deaths or a last-hit count far under pace): the jungle
	if t > U.knob("rc_giveup_from", 200) and r.leftLane == nil then
		local pace = CC.LhPace(ctx)
		local lost = (L.pressure or 0) > U.knob("rc_giveup_pressure", 45) and ((L.deaths or 0) >= 2 or (L.lh or 0) < pace * 0.55)
		if lost and CC.notices(ctx, "lanelost", 0.2, 0.95, 30) and CC.CanFarm(ctx, "medium") then
			r.leftLane, r.leftWhy = t, string.format("lane lost: %ds pressure, %d deaths, lh %d/%d", math.floor(L.pressure or 0), L.deaths or 0, L.lh or 0, math.floor(pace))
			CC.note(ctx, "giveup", r.leftWhy, 1)
			return false
		end
	end
	-- P1-PUSHOUT: both enemies of the lane dead or far away: shove for tower damage
	r.pushOut = nil
	local lane = ctx.lane or CC.SafeLane(ctx.team)
	local front = CC.Front(ctx, lane)
	if front ~= nil and t > 120 then
		local near = CC.MaybeNear(ctx, front, 2200)
		local threat = 0
		for i = 1, #near do threat = threat + near[i][2] end
		if threat < 0.25 and #(ctx.creeps.enemy or {}) > 0 and (ctx.me.hpPct or 1) > 0.5 then
			r.pushOut = true
			out[#out + 1] = { kind = "push", lane = lane, score = 0.56, src = "role", ttl = 2, why = "pos1 lane empty: push" }
		end
	end
	-- P1-AGGRO: the wave drifts toward their tower: draw their creeps back (good players only, and only safely)
	if (L.aggroAt == nil or GameTime() - L.aggroAt > 8) and CC.FrontAmount(ctx, lane) > U.knob("rc_p1_drift", 0.56) and not r.pushOut then
		if CC.notices(ctx, "aggro1", 0.02, 0.7, 8) then
			local it = CC.AggroDraw(ctx, "pos1 aggro draw: wave drifting")
			if it ~= nil then L.aggroAt = GameTime() out[#out + 1] = it end
		end
	end
	-- P1-LANESTACK: from 5:00, between waves (no enemy creeps here), a stacked camp of ours nearby
	if t > U.knob("rc_lanestack_from", 300) and #(ctx.creeps.enemy or {}) == 0 then
		for _, c in ipairs(CC.Camps()) do
			if c.team == ctx.team and U.dist(c.loc, ctx.me.loc) < U.knob("rc_lanestack_dist", 1800) then
				local alive, stacks = CC.CampState(ctx, c)
				if alive and stacks >= 2 and CC.CanFarm(ctx, c.tier, stacks) and CC.notices(ctx, "lanestack", 0.15, 0.95, 20) then
					out[#out + 1] = { kind = "farm", loc = c.loc, score = 0.56, src = "role", ttl = 3, data = { camp = c, route = { { kind = "camp", loc = c.loc, camp = c } } },
						why = "pos1 stacked " .. c.tier .. " x" .. stacks .. " between waves" }
					break
				end
			end
		end
	end
	return true
end

-- ------------------------------------------------------------------------------------------------ after the lane
-- P1-FARM / P1-ANCIENT / P1-SPACE: the farm loop; the enemy jungle only with space; ancients when the kit clears them.
function R.FarmRoute(ctx)
	local t = ctx.t or DotaTime()
	local space, far = CC.Space(ctx, ctx.me.loc, 5000, 12)
	local deep = t > U.knob("rc_deep_from", 900) and far >= U.knob("rc_deep_space", 3) and CC.notices(ctx, "space", 0.1, 0.9, 15)
	local lanes = { CC.SafeLane(ctx.team) }
	if t > U.knob("rc_alllanes_from", 840) then lanes = { CC.SafeLane(ctx.team), LANE_MID, CC.OffLane(ctx.team) } end
	return CC.Route(ctx, LT.RouteOpts(ctx, { lanes = lanes, deep = deep, ancients = true, maxWaveDepth = deep and 0.7 or 0.6 }))
end

local function farmIntent(ctx, out, extra)
	local route = R.FarmRoute(ctx)
	local step = route[1]
	if step == nil then return end
	local name, cost, missing = CC.NextItem(ctx)
	local score = U.knob("rc_farm_score", 0.5) + (extra or 0)
	-- an enemy hero close: the core's fight / retreat read decides, not the farm loop
	if CC.FoesNear(ctx, U.knob("rc_farm_foe", 1100)) > 0 then return end
	if CC.FoesNear(ctx, 1500) > 0 then score = score - 0.1 end
	-- P1-ITEM: an item about to finish keeps the carry on the farm
	if name ~= nil and missing > 0 and missing < U.knob("rc_item_close", 700) then score = score + 0.06 end
	local why = string.format("pos1 farm %s%s %.0fg/s", step.kind, step.camp and (" " .. step.camp.tier .. ((step.stacks or 1) > 1 and (" x" .. step.stacks) or "")) or "", (step.rate or 0))
	out[#out + 1] = { kind = "farm", loc = step.loc, lane = step.lane, score = score, src = "role", ttl = 2.5,
		data = { route = route, camp = step.camp }, why = why }
end

-- P1-FIGHT: join when the fight is worth it: what this bot adds to our odds, whether the odds with it are good,
-- whether it gets there in time. Close to an item it only joins a decisive fight.
local function fightRule(ctx, out)
	local spot = CC.TeamFight(ctx)
	if spot == nil then return false end
	local gain, with, eta = CC.JoinValue(ctx, spot)
	gain = gain + CC.err(ctx, "join", 0.12, 8)
	local t = ctx.t
	local need = U.knob("rc_p1_join_gain", 0.2) + 0.08 * ((ctx.P.greed or 0.5) - 0.5) * 2
	local _, _, missing = CC.NextItem(ctx)
	if missing > 0 and missing < U.knob("rc_item_close", 700) and t < 40 * 60 then need = need + 0.1 end
	if t > 35 * 60 then need = need - 0.05 end                       -- P1-LATE: late the carry plays with the team
	if eta > U.knob("rc_join_eta", 14) or with < U.knob("rc_join_odds", 0.48) or gain < need then return false end
	local score = U.clamp(0.56 + gain * 1.2 + (with - 0.5) * 0.3, 0.56, 0.86)
	local why = string.format("pos1 join fight: +%.2f odds (%.2f), eta %.0fs", gain, with, eta)
	if spot.dist > U.knob("kl_tp_min", 3500) and CC.TPReady(ctx) then
		out[#out + 1] = { kind = "tp", loc = U.toward(spot.loc, ctx.base or spot.loc, 700), score = score, src = "role", ttl = 4, why = why .. " (tp)" }
	else
		out[#out + 1] = { kind = "fight", loc = spot.loc, score = score, src = "role", ttl = 3, why = why, data = { join = true } }
	end
	return true
end

-- P1-SPLIT: late, nobody fighting, enemies shown away from a lane: push that lane with a way out.
local function splitRule(ctx, out)
	local t = ctx.t
	local _, _, _, done = CC.NextItem(ctx)
	if t < U.knob("rc_split_from", 1500) and done < 2 then return false end
	if LT.NoSplit(ctx) then return false end          -- (late.lua) grouping when ahead, defending when behind
	local plan = ctx.W and ctx.W.plan
	if plan ~= nil and plan.members ~= nil and plan.members[ctx.pid] then return false end
	local missing = CC.Missing(ctx)
	local best, bestS
	for _, lane in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local f = CC.Front(ctx, lane)
		if f ~= nil then
			local depth = CC.FrontAmount(ctx, lane)
			local space = select(2, CC.Space(ctx, f, 5000, 10))
			local risk = CC.Risk(ctx, f, 2000)
			local s = space - risk * 2 - math.abs(depth - 0.55) * 2
			if depth < 0.85 and (bestS == nil or s > bestS) then best, bestS = lane, s end
		end
	end
	if best == nil or bestS < U.knob("rc_split_space", 2.5) then return false end
	if not CC.TPReady(ctx) and not CC.HasItem(ctx, "item_manta") and not CC.HasItem(ctx, "item_blink") then return false end
	-- three unseen enemies and the lane past the river: a good player does not stay; a weak one often does
	local f = CC.Front(ctx, best)
	if missing >= 3 and CC.FrontAmount(ctx, best) > 0.55 and CC.notices(ctx, "splitmiss", 0.25, 0.97, 10) then return false end
	out[#out + 1] = { kind = "push", lane = best, loc = f, score = 0.55, src = "role", ttl = 4,
		why = string.format("pos1 split push: %d enemies seen away, %d missing", math.floor(bestS + 0.5), missing) }
	return true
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
	local r = CC.mem(ctx)
	if U.every(ctx.mem, "rc_seecamps", 0.5) then CC.SeeCamps(ctx) CC.SeeWaves(ctx) end
	PL.Itemize(ctx)
	if R.InLane(ctx) then
		CC.LaneRead(ctx)
		-- (prolane) PL-BIGBLOCK, PL-CARRYPULL, PL-RUNE6
		PL.CarryPropose(ctx, out)
		if laneRules(ctx, out) then return end
	end
	fightRule(ctx, out)
	splitRule(ctx, out)
	farmIntent(ctx, out, r.leftLane and (ctx.t < laneEnd(ctx)) and 0.06 or 0)
	CC.Spike(ctx)
end

-- Multipliers on the core's own intents. A carry does not take lane all-ins, defends with the team, stays off runes.
function R.Weights(ctx)
	local t = ctx.t or DotaTime()
	local since = CC.Spike(ctx)
	local w = { lane = 1, farm = 1, fight = 1, push = 1, defend = 1, rune = 0.5, gank = 0.6, roshan = 1, base = U.knob("rc_base_w1", 1) }
	if R.InLane(ctx) then
		w.fight = 0.85
		-- (prolane PL-WEAK) no fights in a weak lane until the spike; PL-RUNE6: the rune at 6 is worth the walk
		if PL.mem(ctx).weak then w.fight = U.knob("kl_pl_weak_fight", 0.6) end
		if PL.on("rune6") and (ctx.me.level or 1) >= 6 then w.rune = 1 end
	end
	if since ~= nil and since < U.knob("rc_spike_window", 150) then w.fight, w.push = 1.05, 1.1 end
	if t > 35 * 60 then w.farm, w.fight = 0.95, 1.05 end
	return w
end

-- P1-LATE: from the back of the fight, hitting what is in reach; melee carries one step behind the front line.
function R.Stance(ctx, F)
	return { line = ctx.me.melee and "mid" or "back", first = "damage" }
end

-- P1-BUYBACK: asked by the team brain (T.Buyback) when the bot is dead. respawnIn and cost from the API.
function R.Buyback(ctx, respawnIn, cost) return CC.Buyback(ctx, respawnIn, cost) end
function R.BuybackReserve(ctx, cost) return CC.BuybackReserve(ctx, cost) end

return CC.Guard(R)
