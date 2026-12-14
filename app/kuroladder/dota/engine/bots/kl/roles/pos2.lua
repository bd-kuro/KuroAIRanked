-- KuroLadder engine: position 2, mid. Wins the lane (trades when the matchup allows, every last hit and deny),
-- controls runes (water runes at 2:00 and 4:00, a power rune every two minutes from 6:00, the wave pushed in before
-- leaving so nothing is lost), turns power spikes and runes into rotations and ganks on side lanes, keeps the
-- tempo after a kill (the nearest tower), then farms mid and the camps near it between fights and joins fights
-- more readily than the carry.
--
-- Rules (each has a test in tests/lua/roles_core_tests.lua): P2-LANE P2-LOST P2-RUNE P2-RUNESWITCH P2-PUSHFIRST
-- P2-BOTTLE P2-GANK P2-SPIKE P2-TEMPO P2-FARM P2-FIGHT
local U = require(GetScriptDirectory() .. "/kl/util")
local CC = require(GetScriptDirectory() .. "/kl/roles/cores")
local PL = require(GetScriptDirectory() .. "/kl/roles/prolane")
local LT = require(GetScriptDirectory() .. "/kl/roles/late")
local R = {}
R.pos = 2
local max, min = math.max, math.min

local function laneEnd(ctx)
	local S = U.skill()
	if S and S.LaneEnd then
		local ok, v = pcall(S.LaneEnd, ctx.bot)
		if ok and type(v) == "number" then return v end
	end
	return U.knob("rc_lane_end2", 600)
end
function R.InLane(ctx) return (ctx.t or DotaTime()) < laneEnd(ctx) end

-- ------------------------------------------------------------------------------------------------ lane
-- P2-LANE: mid trades whenever the trade is not a losing one; a ranged mid against a melee one trades hardest.
-- P2-LOST: a lane read as lost turns to safe last hits, behind the wave, until help or the next item.
-- P2-PUSHFIRST: in the seconds before it leaves for a rune or a gank, it shoves the wave into their tower.
function R.Lane(ctx)
	local me = ctx.me
	local r = CC.mem(ctx)
	local plan = { posture = "trade", lastHit = 1.0, deny = 1.0, harass = 0.42, equilibrium = "hold", standOff = 0 }
	local v
	for _, f in ipairs(ctx.foes or {}) do if f.live then v = f break end end
	if v ~= nil then
		if not me.melee and v.melee then plan.harass = 0.6
		elseif me.melee and not v.melee then plan.harass = 0.25 end
		if (v.range or 150) > (me.range or 150) + 100 then plan.harass = plan.harass * 0.8 end
	end
	plan.harass = plan.harass * (0.6 + 0.8 * (ctx.P.aggr or 0.5))
	local L = r.lane
	-- (review 14: OD stood back 96 s on this.) Lost only when it is really lost: the held pressure and, now, a read well
	-- under even with their mid in sight; and never further back than a last hit in reach
	local odds = (v ~= nil and ctx.fight and ctx.fight.odds) or nil
	if (L.pressure or 0) > U.knob("rc_p2_lost", 30) and odds ~= nil and odds < U.knob("rc_p2_lost_odds", 0.3) then
		plan.posture, plan.harass, plan.standOff = "safe", 0.05, min(150, CC.MaxStandOff(ctx))
		CC.note(ctx, "midlost", "mid lane lost: safe last hits", 20)
	end
	if r.pushUntil ~= nil and GameTime() < r.pushUntil then plan.equilibrium = "push" end
	if (me.hpPct or 1) < 0.35 then plan.posture, plan.harass, plan.standOff = "safe", 0, max(plan.standOff, min(200, CC.MaxStandOff(ctx))) end
	-- (prolane) PL-SIEGE, PL-SPIKE
	return PL.MidLane(ctx, plan)
end

-- ------------------------------------------------------------------------------------------------ runes
local function spots()
	local out = {}
	local f = CC.api("GetRuneSpawnLocation")
	if f == nil then return out end
	for _, id in ipairs({ CC.api("RUNE_POWERUP_1") or 0, CC.api("RUNE_POWERUP_2") or 1 }) do
		local ok, loc = pcall(f, id)
		if ok and loc ~= nil then out[#out + 1] = { id = id, loc = loc } end
	end
	return out
end
R.Spots = spots

local function runeStatus(id)
	local f = CC.api("GetRuneStatus")
	if f == nil then return nil end
	local ok, st = pcall(f, id)
	if ok then return st end
	return nil
end

-- P2-RUNE: go for the next water / power rune: leave so it arrives as it spawns (a weaker player leaves late or
-- forgets), only when the spot is not a death trap and the bot is healthy enough to contest it.
-- P2-RUNESWITCH: the nearer spot was seen empty: the other one, if it can still be first there.
-- P2-BOTTLE: with a bottle that is not full, water runes and power runes are worth more.
function R.RuneIntent(ctx)
	local r = CC.mem(ctx)
	local t = ctx.t
	local kind, at = CC.NextRune(t, U.knob("rc_rune_grace", 12))
	if kind == "bounty" then return nil end
	local list = spots()
	if #list == 0 then return nil end
	local ms = max(250, ctx.me.ms or 300)
	r.runeEmpty = r.runeEmpty or {}
	local best, bd
	for _, s in ipairs(list) do
		local d = U.dist(ctx.me.loc, s.loc)
		if r.runeEmpty[s.id] ~= at and (bd == nil or d < bd) then best, bd = s, d end
	end
	if best == nil or (r.runeDone ~= nil and r.runeDone == at) then return nil end
	-- seen empty after it should be there: switch (P2-RUNESWITCH)
	if t > at + 1 and bd < 350 and runeStatus(best.id) == (CC.api("RUNE_STATUS_MISSING") or 2) then
		r.runeEmpty[best.id] = at
		CC.note(ctx, "runeempty", "rune spot empty, checking the other", 4)
		return R.RuneIntent(ctx)
	end
	local travel = bd / ms
	local lead = U.knob("rc_rune_lead", 2.5) + CC.err(ctx, "runelead", 4, 30) + (1 - CC.skill(ctx)) * 4
	if t < at - travel - lead then
		-- P2-PUSHFIRST: shove the wave in the last seconds before leaving
		if t > at - travel - lead - U.knob("rc_push_before", 12) and CC.notices(ctx, "pushfirst", 0.1, 0.9, 30) then
			r.pushUntil = GameTime() + 3
		end
		return nil
	end
	if t > at + U.knob("rc_rune_late", 15) then return nil end
	if not CC.notices(ctx, "rune" .. at, 0.25, 0.97, 60) then return nil end
	if (ctx.me.hpPct or 1) < U.knob("rc_rune_hp", 0.35) then return nil end
	-- (prolane PL-AFTER, runegate) a power rune only with health, mana and the key spell to fight for it
	if not PL.RuneOk(ctx, kind) then return nil end
	local risk = CC.Risk(ctx, best.loc, 1200)
	if risk > U.knob("rc_rune_risk", 0.95) then return nil end
	local bottle = CC.HasItem(ctx, "item_bottle")
	local score = kind == "power" and 0.64 or 0.55
	if bottle then score = score + 0.06 end
	if kind == "water" and ((ctx.me.hpPct or 1) < 0.7 or (ctx.me.manaPct or 1) < 0.6) then score = score + 0.05 end
	return { kind = "rune", loc = best.loc, score = score, src = "role", ttl = 3, data = { rune = best.id, at = at, runeKind = kind },
		act = CC.Exec("rune", R.RuneFallback),
		why = string.format("pos2 %s rune %d:%02d%s", kind, math.floor(at / 60), at % 60, bottle and " (bottle)" or "") }
end

-- Without a core rune executor (roles may not pick up): be at the spot when it spawns, then go back to work
-- instead of standing there.
local hold = CC.GoHold(60)
function R.RuneFallback(ctx, intent)
	local d = intent.data
	if d ~= nil and ctx.t > (d.at or 0) + U.knob("rc_rune_wait", 1.5) and U.dist(ctx.me.loc, intent.loc) < 200 then
		CC.mem(ctx).runeDone = d.at
		return false
	end
	return hold(ctx, intent)
end

-- ------------------------------------------------------------------------------------------------ ganks
-- where their towers stand (buildings are always on the map), refreshed every 5 s
function R.EnemyTowers(ctx)
	local r = CC.mem(ctx)
	if r.towers ~= nil and U.every(ctx.mem, "rc_towers", 5) == false then return r.towers end
	local out = {}
	local fl, kind = CC.api("GetUnitList"), CC.api("UNIT_LIST_ENEMY_BUILDINGS")
	local list = (fl ~= nil and kind ~= nil) and select(2, pcall(fl, kind)) or nil
	if type(list) == "table" then
		for _, b in ipairs(list) do
			if U.valid(b) and CC.call(b, "IsTower") == true then out[#out + 1] = b:GetLocation() end
		end
	end
	r.towers = out
	return out
end

-- Chance to kill v where it stands with what reaches it: this bot's burst and hits plus allies near v, against its
-- effective health; less with an escape item seen, less under its tower; the bot's read error on top.
function R.GankChance(ctx, v)
	local Fight = CC.Fight()
	if Fight == nil or Fight.Power == nil or v == nil or v.loc == nil then return 0 end
	local okM, mine = pcall(Fight.Power, ctx, ctx)
	if not okM or type(mine) ~= "table" then return 0 end
	local dmg = (mine.burst or 0) + (mine.dps or 0) * (1.5 + (mine.lock or 0))
	local lock = mine.lock or 0
	local with = {}
	if ctx.W and ctx.W.allies then
		for pid, a in pairs(ctx.W.allies) do
			if a.alive and a.unit ~= ctx.bot and a.loc and U.dist(a.loc, v.loc) < U.knob("rc_gank_ally", 1300) then
				local okA, p = pcall(Fight.Power, ctx, a)
				if okA and type(p) == "table" then
					dmg = dmg + (p.burst or 0) * 0.8 + (p.dps or 0) * (1 + (p.lock or 0))
					lock = lock + (p.lock or 0)
					with[#with + 1] = pid
				end
			end
		end
	end
	local okV, vp = pcall(Fight.Power, ctx, v)
	if not okV or type(vp) ~= "table" then return 0 end
	local ehp = max(1, vp.ehp or 1000)
	local c = U.sigmoid((dmg - ehp) / max(1, 0.3 * ehp) * 2)
	if v.items and (v.items.item_blink or v.items.item_force_staff or v.items.item_black_king_bar or v.items.item_glimmer_cape) and lock < 1.5 then c = c * 0.7 end
	-- their tower over the target
	for _, b in ipairs(R.EnemyTowers(ctx)) do
		if U.dist(b, v.loc) < 900 then c = c * 0.55 break end
	end
	c = U.clamp(c + CC.err(ctx, "gank" .. (v.pid or 0), 0.15, 8), 0, 1)
	return c, with
end

-- P2-GANK / P2-SPIKE: a side-lane target the bot knows the place of, reachable in time, with a good kill chance.
-- From level 6, a fresh item, or a gank rune; earlier only with a rune or a very good chance.
function R.GankIntent(ctx)
	local t = ctx.t
	if t < U.knob("rc_gank_from", 150) then return nil end
	local r = CC.mem(ctx)
	local since, sWhy = CC.Spike(ctx)
	local rune, runeW = CC.RuneBuff(ctx)
	local lvl = ctx.me.level or 1
	local window = (rune ~= nil) or (since ~= nil and since < U.knob("rc_spike_window", 150)) or lvl >= 6
	if not window then return nil end
	if not CC.notices(ctx, "gank", 0.2, 0.95, 20) then return nil end
	if (ctx.me.hpPct or 1) < 0.5 then return nil end
	local mid = CC.Front(ctx, LANE_MID)
	local ms = max(250, ctx.me.ms or 300) * (CC.HasMod(ctx, "modifier_rune_haste") and 1.7 or 1)
	local best, bestV, bestKc, bestWith, bestEta
	for _, v in ipairs(CC.Enemies(ctx)) do
		local fresh = v.loc ~= nil and (v.live or (v.lostAt ~= nil and GameTime() - v.lostAt < 3))
		if fresh and v.alive ~= false then
			local side = mid == nil or U.dist(v.loc, mid) > U.knob("rc_gank_side", 2200)
			local depth = CC.Depth(ctx, v.loc)
			local eta = U.dist(ctx.me.loc, v.loc) / ms
			if side and depth < U.knob("rc_gank_depth", 0.66) and eta < U.knob("rc_gank_eta", 22) then
				local kc, with = R.GankChance(ctx, v)
				local need = U.knob("rc_gank_kc", 0.55) - (runeW or 0) * 0.08 - 0.06 * ((ctx.P.aggr or 0.5) - 0.5) * 2
				if kc >= need then
					local val = kc - eta / 60
					if bestV == nil or val > bestV then best, bestV, bestKc, bestWith, bestEta = v, val, kc, with, eta end
				end
			end
		end
	end
	if best == nil then return nil end
	-- their wave on our side of mid: shove it first (unless a rune is ticking away)
	local front = CC.FrontAmount(ctx, LANE_MID)
	if rune == nil and #(ctx.creeps.enemy or {}) >= 3 and front < U.knob("rc_gank_front", 0.45) then
		r.pushUntil = GameTime() + 4
		return nil
	end
	-- (prolane PL-AFTER, rotate) level 6, a way back in time or a sure TP kill, 40 s at most
	local okR, whyR = PL.RotateOk(ctx, bestKc)
	if not okR then CC.note(ctx, "norotate", "no rotation: " .. tostring(whyR), 15) return nil end
	local why = string.format("pos2 gank %s: kill %.2f, eta %.0fs%s%s", U.short(best.name or "?"), bestKc, bestEta,
		rune and (" " .. (rune:gsub("modifier_rune_", ""))) or "", sWhy and (" after " .. sWhy) or "")
	return { kind = "gank", target = best, loc = best.loc, score = U.clamp(0.6 + 0.25 * bestKc, 0.6, 0.86), src = "role", ttl = 4,
		data = { with = bestWith }, why = why }
end

-- P2-TEMPO: a kill near a tower of theirs and nobody of theirs close: take the tower now.
function R.TempoIntent(ctx)
	local W = ctx.W
	if W == nil or W.events == nil then return nil end
	local tw = ctx.towers and ctx.towers.enemy
	if tw == nil or not U.valid(tw) then return nil end
	local now = GameTime()
	local kill = false
	for _, e in pairs(W.events) do
		if e.kind == "death" and e.t ~= nil and now - e.t < U.knob("rc_tempo_after", 15) and e.loc ~= nil and U.dist(e.loc, ctx.me.loc) < 2500 then kill = true end
	end
	if not kill then return nil end
	local near = CC.MaybeNear(ctx, tw:GetLocation(), 1800)
	local threat = 0
	for i = 1, #near do threat = threat + near[i][2] end
	if threat > U.knob("rc_tempo_threat", 0.9) then return nil end
	local allies = 0
	for _, a in ipairs(ctx.allies or {}) do if a.alive then allies = allies + 1 end end
	if allies == 0 and (ctx.me.level or 1) < 9 then return nil end
	local lane = LANE_MID
	local best
	for _, l in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local f = CC.Front(ctx, l)
		if f ~= nil and (best == nil or U.dist(f, tw:GetLocation()) < best) then best, lane = U.dist(f, tw:GetLocation()), l end
	end
	return { kind = "push", lane = lane, loc = tw:GetLocation(), score = 0.63, src = "role", ttl = 6,
		why = string.format("pos2 tempo: kill, tower next (%d allies)", allies) }
end

-- ------------------------------------------------------------------------------------------------ propose
function R.FarmRoute(ctx)
	local t = ctx.t or DotaTime()
	local lanes = { LANE_MID }
	if t > U.knob("rc_alllanes_from", 840) then lanes = { LANE_MID, LANE_TOP, LANE_BOT } end
	local _, far = CC.Space(ctx, ctx.me.loc, 5000, 12)
	return CC.Route(ctx, LT.RouteOpts(ctx, { lanes = lanes, deep = far >= 3 and t > 900, ancients = true }))
end

-- P2-FIGHT: the mid joins fights more readily than the carry (bench: 57-70% fight participation).
local function fightRule(ctx, out)
	local spot = CC.TeamFight(ctx)
	if spot == nil then return false end
	local gain, with, eta = CC.JoinValue(ctx, spot)
	gain = gain + CC.err(ctx, "join", 0.12, 8)
	local need = U.knob("rc_p2_join_gain", 0.12) - 0.05 * ((ctx.P.aggr or 0.5) - 0.5) * 2
	if eta > U.knob("rc_join_eta2", 16) or with < U.knob("rc_join_odds", 0.48) or gain < need then return false end
	local score = U.clamp(0.58 + gain * 1.2 + (with - 0.5) * 0.3, 0.58, 0.86)
	local why = string.format("pos2 join fight: +%.2f odds (%.2f), eta %.0fs", gain, with, eta)
	if spot.dist > U.knob("kl_tp_min", 3500) and CC.TPReady(ctx) then
		out[#out + 1] = { kind = "tp", loc = U.toward(spot.loc, ctx.base or spot.loc, 700), score = score, src = "role", ttl = 4, why = why .. " (tp)" }
	else
		out[#out + 1] = { kind = "fight", loc = spot.loc, score = score, src = "role", ttl = 3, why = why, data = { join = true } }
	end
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
	if U.every(ctx.mem, "rc_seecamps", 0.5) then CC.SeeCamps(ctx) CC.SeeWaves(ctx) end
	CC.Spike(ctx)
	local inLane = R.InLane(ctx)
	if inLane then CC.LaneRead(ctx) end
	local rune = R.RuneIntent(ctx)
	if rune ~= nil then out[#out + 1] = rune end
	local gank = R.GankIntent(ctx)
	if gank ~= nil then out[#out + 1] = gank end
	PL.RotateClock(ctx, gank ~= nil)
	PL.Itemize(ctx)
	-- (prolane) PL-BLOCK, PL-NUKESTACK, PL-AFTER
	if inLane then PL.MidPropose(ctx, out) end
	local tempo = R.TempoIntent(ctx)
	if tempo ~= nil then out[#out + 1] = tempo end
	if not inLane then
		fightRule(ctx, out)
		-- P2-FARM: mid wave and the camps near it between fights
		local route = R.FarmRoute(ctx)
		local step = route[1]
		if step ~= nil and CC.FoesNear(ctx, U.knob("rc_farm_foe", 1100)) == 0 then
			out[#out + 1] = { kind = "farm", loc = step.loc, lane = step.lane, score = CC.FoesNear(ctx, 1500) > 0 and 0.4 or 0.5, src = "role", ttl = 2.5, data = { route = route, camp = step.camp },
				why = string.format("pos2 farm %s %.0fg/s", step.kind, step.rate or 0) }
		end
	end
end

function R.Weights(ctx)
	local since = CC.Spike(ctx)
	local w = { lane = 1, farm = 1, fight = 1.0, push = 1, defend = 1, rune = 1.1, gank = 1.1, roshan = 1, base = U.knob("rc_base_w2", 1) }
	if since ~= nil and since < U.knob("rc_spike_window", 150) then w.fight, w.gank = 1.08, 1.15 end
	return w
end

function R.Stance(ctx, F)
	return { line = ctx.me.melee and "front" or "mid", first = "damage" }
end

function R.Buyback(ctx, respawnIn, cost) return CC.Buyback(ctx, respawnIn, cost) end

return CC.Guard(R)
