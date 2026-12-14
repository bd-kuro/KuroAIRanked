-- KuroLadder engine: what the two support brains share (pos 4 and pos 5). Lane support around a core, pulls, stacks,
-- camp blocks, saves, the shopping list, farm left to the cores, fight stance, rune and shrine pickups.
-- Every judgment is a knob; every rating effect comes from S.C (the support curves below) or the core's profile P.
-- Only what a player could know: visible units, the scoreboard, the clock, our own wards, the team's memory (ctx.W).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local S = {}
local max, min, abs, floor, sqrt = math.max, math.min, math.abs, math.floor, math.sqrt

local function opt(path)
	local ok, m = pcall(require, GetScriptDirectory() .. "/kl/" .. path)
	if ok and type(m) == "table" then return m end
	return nil
end
local World = opt("world")
local Fight = opt("fight")
local ABIL = nil
local function abilities()
	if ABIL == nil then ABIL = opt("data/abilities") or false end
	return ABIL or nil
end
S.Abilities = abilities

-- ------------------------------------------------------------------------------------------------ rating curves
-- name = { at 0 MMR, at 6000+ }. Values at 6000+ are the engine's best (a tier-1 support still misses some: those
-- misses come from the core's information and reaction model, not from these). Knobs sup_<name>_lo / _hi.
-- UNVERIFIED: estimates from general play until the bench tables (obs, sentries, dewards, stacks, pulls per game
-- by band) exist; S.FromBench rescales the ones that have measured rows.
S.CURVE = {
	wardRate   = { 0.25, 1.00 },   -- chance a ward opportunity is taken (re-rolled every 25 s)
	wardBuy    = { 0.30, 1.00 },   -- chance it buys the observers that are in stock
	sentryBuy  = { 0.10, 1.00 },   -- chance it keeps sentries on it
	spotQ      = { 0.25, 0.96 },   -- chance the ward goes on the best spot, not the handiest one
	objVision  = { 0.10, 1.00 },   -- how much the team's objective pulls the ward choice
	lhSteal    = { 0.45, 0.03 },   -- chance (held 8 s) the support takes last hits off its core
	posFwd     = { 230, 25 },      -- sd of where it stands in lane, units (forward = in harm's way)
	pullRate   = { 0.08, 0.92 },   -- chance a good pull window is used
	timeErr    = { 3.0, 0.30 },    -- sd of pull / stack / block timing, seconds
	stackRate  = { 0.06, 0.85 },   -- chance a free stack window is used
	saveRate   = { 0.35, 0.97 },   -- chance a save is seen in time at all
	saveLate   = { 0.90, 0.05 },   -- extra seconds before the save goes (mean)
	dewardRate = { 0.10, 0.92 },   -- chance it acts on a ward it could know about
	blockRate  = { 0.00, 0.75 },   -- chance it blocks an emptied enemy pull camp
	smokeUse   = { 0.15, 0.92 },   -- chance a gank that needs smoke gets one
	gankRead   = { 0.60, 0.12 },   -- sd of the gank kill-chance misread
	missingCare= { 0.10, 1.00 },   -- weight on enemies who may be near before walking somewhere
	runeCare   = { 0.20, 1.00 },   -- chance it goes for a rune / shrine / lotus it should take
	sacrifice  = { 0.40, 1.00 },   -- how strictly farm is left to the cores
	stealFarm  = { 0.50, 0.05 },   -- chance it farms a wave or camp a core was going to take
}
-- the engine's ceiling (knob kl_perfect, P.perfect): no misses at all
S.IDEAL = { wardRate = 1, wardBuy = 1, sentryBuy = 1, spotQ = 1, objVision = 1, lhSteal = 0, posFwd = 0, pullRate = 1, timeErr = 0,
	stackRate = 1, saveRate = 1, saveLate = 0, dewardRate = 1, blockRate = 1, smokeUse = 1, gankRead = 0, missingCare = 1,
	runeCare = 1, sacrifice = 1, stealFarm = 0 }
function S.C(ctx, name)
	local row = S.CURVE[name]
	local P = ctx.P or {}
	if P.perfect then return S.IDEAL[name] end
	local s = P.s or 0.5
	local lo, hi = U.knob("sup_" .. name .. "_lo", row[1]), U.knob("sup_" .. name .. "_hi", row[2])
	return lo + (hi - lo) * U.clamp(s, 0, 1)
end
-- bench.support = { wardRate = { lo, hi }, ... } replaces a curve's ends where measured
function S.FromBench(bench)
	if type(bench) ~= "table" or type(bench.support) ~= "table" then return 0 end
	local n = 0
	for k, row in pairs(bench.support) do
		if S.CURVE[k] and type(row) == "table" and tonumber(row[1]) and tonumber(row[2]) then
			S.CURVE[k] = { tonumber(row[1]), tonumber(row[2]) }
			n = n + 1
		end
	end
	return n
end
do
	local b = opt("data/bench")
	if b then pcall(S.FromBench, b) end
end

-- API names read through pcall: identical in the game, and a strict test world that does not model one of them
-- (or a future client that drops one) costs a missing answer, not an engine error
local G = _G
function S.const(name)
	local ok, v = pcall(function() return G[name] end)
	if ok then return v end
	return nil
end
function S.call(name, ...)
	local f = S.const(name)
	if type(f) ~= "function" then return false, nil end
	return pcall(f, ...)
end
-- a unit list, or nil when the API could not answer (unknown is not the same as empty)
function S.list(constName)
	local k = S.const(constName)
	if k == nil then return nil end
	local ok, l = S.call("GetUnitList", k)
	if ok and type(l) == "table" then return l end
	return nil
end

-- stable N(0,1) / roll for this bot and key (perfect play: no noise, every roll that is not 0 passes)
function S.noise(ctx, key, hold)
	if ctx.P and ctx.P.perfect then return 0 end
	return Rating.Noise(ctx.bot, key, hold)
end
function S.roll(ctx, key, p, hold)
	if p <= 0 then return false end
	if p >= 1 then return true end
	return Rating.Roll(ctx.bot, key, p, hold)
end

-- ------------------------------------------------------------------------------------------------ memory and trace
function S.mem(ctx)
	local m = ctx.mem.role
	if m == nil then m = { every = {} } ctx.mem.role = m end
	if m.every == nil then m.every = {} end
	return m
end
-- one table per team (a team's five bots share the Lua VM; keyed by team in case a harness shares one VM)
local TEAMS = {}
function S.team(ctx)
	local T = TEAMS[ctx.team]
	if T == nil then T = { every = {}, claim = {}, used = {}, placed = {}, suspect = {}, wardSeen = {} } TEAMS[ctx.team] = T end
	return T
end
function S.Reset() TEAMS = {} end
-- KL trace line (KLs = support), at most once per `every` seconds per key
function S.note(ctx, key, text, every)
	local m = S.mem(ctx)
	if not U.every(m, "note_" .. key, every or 5) then return end
	local line = "KLs " .. (ctx.short or "?") .. " p" .. tostring(ctx.pos) .. " " .. text
	if #line > 99 then line = line:sub(1, 99) end
	U.note(ctx.bot, line)
end

-- ------------------------------------------------------------------------------------------------ clock
function S.clock(ctx)
	local t = ctx.t or DotaTime()
	local minute = floor(t / 60)
	return t, minute, t - minute * 60
end
-- seconds until the next x:<at> (at in 0..60) from t
function S.until_(t, at)
	local s = t % 60
	local d = at - s
	if d < 0 then d = d + 60 end
	return d
end

-- ------------------------------------------------------------------------------------------------ items
local MAIN = { 0, 1, 2, 3, 4, 5 }
function S.item(ctx, name)
	local bot = ctx.bot
	for i = 1, #MAIN do
		local it = bot:GetItemInSlot(MAIN[i])
		if it ~= nil and it:GetName() == name then return it end
	end
	local it = bot:GetItemInSlot(16)
	if it ~= nil and it:GetName() == name then return it end
	return nil
end
function S.charges(it)
	if it == nil then return 0 end
	local ok, n = pcall(it.GetCurrentCharges, it)
	if ok and type(n) == "number" then return n end
	return 1
end
-- castable now (our own item or spell: reading our own cooldowns is allowed)
function S.ready(ab)
	if ab == nil then return false end
	local ok, v = pcall(ab.IsFullyCastable, ab)
	if ok then return v == true end
	return false
end
-- observer / sentry in hand: the item to use (the stacked dispenser is used with a toggle first), or nil
function S.wardItem(ctx, kind)
	local name = kind == "sen" and "item_ward_sentry" or "item_ward_observer"
	local it = S.item(ctx, name)
	if it ~= nil then return name, nil end
	local d = S.item(ctx, "item_ward_dispenser")
	if d == nil then return nil end
	-- the dispenser holds both; its toggle says which one goes down (true = sentry, as the game shows it)
	local okT, tog = pcall(d.GetToggleState, d)
	local isSentry = okT and tog == true
	if (kind == "sen") ~= isSentry then return "item_ward_dispenser", "toggle" end
	return "item_ward_dispenser", nil
end

-- ------------------------------------------------------------------------------------------------ allies and cores
-- every ally record the team knows (ctx.W.allies), self excluded
function S.allies(ctx)
	local out = {}
	local W = ctx.W
	if W and W.allies then
		for pid, a in pairs(W.allies) do
			if pid ~= ctx.pid and a.alive then out[#out + 1] = a end
		end
	else
		for _, a in ipairs(ctx.allies or {}) do if a.alive then out[#out + 1] = a end end
	end
	return out
end
function S.allyByPos(ctx, pos)
	for _, a in ipairs(S.allies(ctx)) do if a.pos == pos then return a end end
	return nil
end
-- the core this support lanes for: pos 5 with the pos 1, pos 4 with the pos 3; else the nearest core in its lane
function S.Partner(ctx)
	local want = (ctx.pos == 5 and 1) or (ctx.pos == 4 and 3) or nil
	local a = want and S.allyByPos(ctx, want)
	if a ~= nil and a.loc ~= nil then return a end
	local best, bd
	for _, x in ipairs(S.allies(ctx)) do
		if (x.pos or 9) <= 3 and x.loc then
			local d = U.dist(x.loc, ctx.me.loc)
			if bd == nil or d < bd then best, bd = x, d end
		end
	end
	return best
end
-- enemies as this bot knows them (alive)
function S.enemies(ctx)
	if World and World.Enemies and ctx.view then
		local ok, list = pcall(World.Enemies, ctx)
		if ok and type(list) == "table" then return list end
	end
	local out = {}
	for _, v in ipairs(ctx.foes or {}) do if v.alive ~= false then out[#out + 1] = v end end
	return out
end
-- expected number of enemies near a place (seen ones count 1, unseen ones by the bot's guess)
function S.danger(ctx, loc, radius)
	if World and World.MaybeNear and ctx.view then
		local ok, list = pcall(World.MaybeNear, ctx, loc, radius)
		if ok and type(list) == "table" then
			local s = 0
			for _, e in ipairs(list) do s = s + (e[2] or 0) end
			return s
		end
	end
	local s = 0
	for _, v in ipairs(ctx.foes or {}) do
		if v.loc and U.dist(v.loc, loc) <= radius then s = s + 1 end
	end
	return s
end
function S.foesWithin(ctx, r, loc)
	loc = loc or ctx.me.loc
	local n = 0
	for _, v in ipairs(ctx.foes or {}) do
		if v.live ~= false and v.loc and U.dist(v.loc, loc) <= r then n = n + 1 end
	end
	return n
end
-- calm enough to leave for a pull, stack, ward walk or shrine
-- (ignoreFoes: the caller judges the enemies near itself, e.g. prolane's pull gate)
function S.calm(ctx, hpMin, ignoreFoes)
	local me = ctx.me
	if me.hpPct < (hpMin or U.knob("sup_calm_hp", 0.45)) then return false end
	if (me.lastHitByHero or 99) < 3 then return false end
	if not ignoreFoes and S.foesWithin(ctx, U.knob("sup_calm_r", 1100)) > 0 then return false end
	return true
end

-- ------------------------------------------------------------------------------------------------ the map
-- lane path points (GetLocationAlongLane), cached per lane
local LANES = {}
function S.lanePath(lane)
	local p = LANES[lane]
	if p ~= nil then return p end
	p = {}
	for i = 0, 40 do
		local ok, v = S.call("GetLocationAlongLane", lane, i / 40)
		if ok and v ~= nil then p[#p + 1] = { loc = v, a = i / 40 } end
	end
	LANES[lane] = p
	return p
end
function S.nearestOnLane(lane, loc)
	local best, bd
	for _, q in ipairs(S.lanePath(lane)) do
		local d = U.dist(q.loc, loc)
		if bd == nil or d < bd then best, bd = q, d end
	end
	return best, bd
end
-- which lane a place belongs to and how far it is from it
function S.laneOf(loc)
	local bl, bd
	for _, lane in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local _, d = S.nearestOnLane(lane, loc)
		if d ~= nil and (bd == nil or d < bd) then bl, bd = lane, d end
	end
	return bl, bd
end
function S.safeLane(team) return team == TEAM_RADIANT and LANE_BOT or LANE_TOP end
function S.offLane(team) return team == TEAM_RADIANT and LANE_TOP or LANE_BOT end

-- neutral camps (GetNeutralSpawners: { type, team, location, min, max }), cached per team
function S.Camps(ctx)
	local T = S.team(ctx)
	if T.camps ~= nil and (#T.camps > 0 or not U.every(T, "camps", 10)) then return T.camps end
	local out = {}
	local ok, list = S.call("GetNeutralSpawners")
	if ok and type(list) == "table" then
		for i, c in pairs(list) do
			if type(c) == "table" then
				local loc = c.location
				if loc == nil and c.min ~= nil and c.max ~= nil then loc = Vector((c.min.x + c.max.x) / 2, (c.min.y + c.max.y) / 2, 0) end
				if loc ~= nil then
					out[#out + 1] = { idx = i, loc = loc, type = c.type or "medium", team = c.team, box = (c.min and c.max) and { c.min, c.max } or nil }
				end
			end
		end
	end
	table.sort(out, function(a, b) return tostring(a.idx) < tostring(b.idx) end)
	for i, c in ipairs(out) do c.key = i end
	T.camps = out
	return out
end
-- the camp a team pulls from in a lane: its own small or medium camp nearest that lane's path on its own half,
-- with the lane point the neutrals are led to
-- the place of a team's tier 1 tower in a lane (alive), or nil
function S.TierOne(team, lane)
	local name = (lane == LANE_TOP and "TOWER_TOP_1") or (lane == LANE_MID and "TOWER_MID_1") or (lane == LANE_BOT and "TOWER_BOT_1") or nil
	local id = name and S.const(name)
	if id == nil then return nil end
	local ok, tw = S.call("GetTower", team, id)
	if not ok or tw == nil then return nil end
	local okL, loc = pcall(tw.GetLocation, tw)
	if okL then return loc end
	return nil
end
function S.PullCamp(ctx, lane, team)
	team = team or ctx.team
	local T = S.team(ctx)
	T.pull = T.pull or {}
	local key = tostring(team) .. ":" .. tostring(lane)
	if T.pull[key] ~= nil then return T.pull[key] or nil end
	-- (review 13: Underlord walked 3000 behind his top tier 1 to a camp by the lane path there, eight times, and never
	-- drew it.) A pull camp is one whose lead point on the lane is near the team's tier 1 of that lane, where the
	-- waves meet in the laning phase (kl_pl_pull_t1). Without a tower to measure from, the old rule.
	local t1 = S.TierOne(team, lane)
	local best, bd, bq
	for _, c in ipairs(S.Camps(ctx)) do
		if c.team == team and (c.type == "small" or c.type == "medium") then
			local q, d = S.nearestOnLane(lane, c.loc)
			local nearT1 = t1 == nil or (q ~= nil and U.dist(q.loc, t1) <= U.knob("kl_pl_pull_t1", 1800))
			if q ~= nil and nearT1 and d < U.knob("sup_pull_reach", 1900) and (bd == nil or d < bd) then best, bd, bq = c, d, q end
		end
	end
	if best ~= nil then
		T.pull[key] = { camp = best, to = bq.loc, dist = bd }
		U.note(ctx.bot, string.format("KLL pull camp team %s lane %s: %s (%d,%d), lead (%d,%d), %d from tier 1", tostring(team), tostring(lane),
			tostring(best.type), floor(best.loc.x), floor(best.loc.y), floor(bq.loc.x), floor(bq.loc.y), t1 and floor(U.dist(bq.loc, t1)) or -1))
	else
		T.pull[key] = false
		U.note(ctx.bot, string.format("KLL pull camp team %s lane %s: none near tier 1", tostring(team), tostring(lane)))
	end
	return T.pull[key] or nil
end
-- our lane front: how far toward the enemy our creeps meet theirs (0 = our base, 1 = theirs)
function S.front(ctx, lane)
	local ok, a = S.call("GetLaneFrontAmount", ctx.team, lane or ctx.lane, false)
	if ok and type(a) == "number" then return a end
	return 0.5
end
-- a camp seen empty right now (we have vision of the box and no neutral stands in it)
function S.campEmpty(ctx, camp)
	local okV, vis = S.call("IsLocationVisible", camp.loc)
	if not (okV and vis) then return nil end
	local list = S.list("UNIT_LIST_NEUTRAL_CREEPS")
	if list == nil then return nil end
	for _, u in pairs(list) do
		if U.valid(u) and U.dist(u:GetLocation(), camp.loc) < U.knob("sup_camp_r", 450) then return false end
	end
	return true
end

-- ------------------------------------------------------------------------------------------------ lane support
-- The lane plan for a support next to its core: last hits left to the core, denies played, harass when the trade is
-- good, standing behind the core (rating: where it stands drifts, a weaker support stands in harm's way or so far
-- back it loses the experience, and now and then takes the core's last hits).
function S.LanePlan(ctx, core)
	local me, P = ctx.me, ctx.P or {}
	local plan = { posture = "trade", lastHit = 1, deny = 1, harass = 0.4, equilibrium = "hold", standOff = 0 }
	local near = core ~= nil and core.alive ~= false and core.loc ~= nil and U.dist(core.loc, me.loc) < U.knob("sup_core_near", 1300)
	local why = "alone"
	if near then
		plan.protect = core.pid
		plan.lastHit = 0                                   -- the core's attack layer: 0 = leave them all to the core
		why = "with core"
		if S.roll(ctx, "steal", S.C(ctx, "lhSteal"), 8) then
			plan.lastHit = 1
			why = "steals lh"
			S.note(ctx, "steal", "takes last hits off its core", 20)
		end
	end
	-- the trade: the fight read around the lane decides how hard it harasses (the core vetoes losing trades)
	local F = ctx.fight
	local odds = (F and F.odds) or 0.5
	local h = 0.35 + (odds - 0.5) * 1.2
	if me.manaPct ~= nil and me.manaPct < 0.25 then h = h - 0.1 end
	if me.melee then h = h - 0.1 end
	plan.harass = U.clamp(h * (0.7 + 0.6 * (P.aggr or 0.5)), 0.05, 0.9)
	if me.hpPct < U.knob("sup_lane_safe_hp", 0.35) or odds < U.knob("sup_lane_safe_odds", 0.33) then
		plan.posture = "safe"
		plan.harass = min(plan.harass, 0.1)
	elseif near and odds > U.knob("sup_zone_odds", 0.62) and not me.melee then
		plan.posture = "zone"                                      -- stand between their offlaner and our core's wave
	end
	-- behind the core: ranged supports hang back more; a misjudged spot lasts ~20 s
	local base = me.melee and U.knob("sup_stand_melee", 120) or U.knob("sup_stand", 220)
	if plan.posture == "safe" then base = base + 200 end
	local err = S.noise(ctx, "stand", 20) * S.C(ctx, "posFwd")
	plan.standOff = base + err
	if err < -120 then S.note(ctx, "fwd", "stands too far up (" .. floor(-err) .. ")", 25) end
	-- the wave: hold it; freeze near our tower when the core is in its safe lane and the wave sits there already
	if near and ctx.lane == S.safeLane(ctx.team) and S.front(ctx, ctx.lane) < U.knob("sup_freeze_front", 0.38) then
		plan.equilibrium = "freeze"
	end
	plan.why = why
	return plan
end

-- ------------------------------------------------------------------------------------------------ pulls
-- When the pull is worth doing: in lane, our wave would otherwise push out (the meeting point is at or past the
-- middle), the camp is ours to pull this minute, the core can be left for ~12 s, and nobody waits at the camp.
-- Pull at x:15 / x:45 (the standard timings), earlier by the walk, later or earlier by the timing error.
-- opts.force (prolane PL-SPIKE: a pull before their spike, already decided on the rating): no pullRate roll.
-- opts.contestGate (prolane PL-PULLGATE): enemy heroes in the lane do not stop it; the caller checks the contest.
function S.PullPlan(ctx, lane, opts)
	local t, minute, sec = S.clock(ctx)
	if t < U.knob("sup_pull_from", 75) or t > U.knob("sup_pull_until", 720) then return nil, "time" end
	local pc = S.PullCamp(ctx, lane or ctx.lane)
	if pc == nil then return nil, "no camp" end
	local T = S.team(ctx)
	local camp = pc.camp
	local half = (sec < 30) and 0 or 30
	local at = half + U.knob("sup_pull_at", 15)
	local window = minute * 60 + at
	if t > window + 1 then
		-- this half's window is gone: the next one
		if half == 0 then window = minute * 60 + 30 + U.knob("sup_pull_at", 15)
		else window = (minute + 1) * 60 + U.knob("sup_pull_at", 15) end
	end
	local spawnMinute = floor(window / 60)
	if T.used[camp.key] == spawnMinute then return nil, "used" end
	if S.campEmpty(ctx, camp) == true and floor(t / 60) == spawnMinute then return nil, "empty" end
	local ms = max(200, ctx.me.ms or 300)
	local walk = U.dist(ctx.me.loc, camp.loc) / ms
	local lead = window - t
	if lead > walk + U.knob("sup_pull_lead", 6) then return nil, "early" end
	if lead < walk - 1.5 then return nil, "late" end
	-- the lane: a pull is for a wave that would push out; with the wave already at our tower there is nothing to fix
	local front = S.front(ctx, lane or ctx.lane)
	if front < U.knob("sup_pull_front", 0.42) then return nil, "wave home" end
	if not S.calm(ctx, 0.4, opts and opts.contestGate) then return nil, "not calm" end
	local core = S.Partner(ctx)
	if core ~= nil and core.loc ~= nil and core.hpPct ~= nil and core.hpPct < U.knob("sup_pull_core_hp", 0.35) then return nil, "core low" end
	if S.danger(ctx, camp.loc, 900) * S.C(ctx, "missingCare") > U.knob("sup_pull_risk", 0.6) then return nil, "risky" end
	if not (opts and opts.force) and not S.roll(ctx, "pull" .. spawnMinute .. half, S.C(ctx, "pullRate"), 25) then return nil, "skipped" end
	local err = S.noise(ctx, "pullT", 30) * S.C(ctx, "timeErr")
	return { camp = camp, to = pc.to, hitAt = window + err, minute = spawnMinute, front = front }, "pull"
end
-- the pull's executor: wait by the camp on the lane side, hit the nearest neutral once at hitAt, lead them to the lane
function S.PullAct(ctx, intent)
	local d = intent.data
	local t = ctx.t or DotaTime()
	local act = ctx.act
	-- (a melee hero waits closer: it has to reach the camp in the half second it has)
	local wait = U.toward(d.camp.loc, d.to, min(U.knob("sup_pull_wait", 350), (ctx.me.range or 150) + U.knob("sup_pull_wait_pad", 120)))
	if d.hit == nil then
		if t < d.hitAt then
			if U.dist(ctx.me.loc, wait) > 80 then act.safeMove(wait) return true end
			return true
		end
		if t > d.hitAt + U.knob("sup_pull_late", 2.0) then         -- missed it: a late pull drags the wave wrong
			d.hit = false
			return false
		end
		local best, bd
		for _, c in ipairs(ctx.creeps.neutral or {}) do
			if U.valid(c) then
				local dd = U.dist(c:GetLocation(), ctx.me.loc)
				if bd == nil or dd < bd then best, bd = c, dd end
			end
		end
		if best == nil then
			if t > d.hitAt + 1.5 then d.hit = false S.team(ctx).used[d.camp.key] = d.minute return false end
			act.move(d.camp.loc) return true
		end
		if act.attack(best, { kind = "pull" }) then
			d.hit = t
			S.team(ctx).used[d.camp.key] = d.minute
			local m = S.mem(ctx)
			m.pulls = (m.pulls or 0) + 1
			S.note(ctx, "pull", string.format("pull %s camp at %d:%02d", tostring(d.camp.type), floor(t / 60), floor(t % 60)), 10)
		end
		return true
	end
	if d.hit == false then return false end
	-- lead: walk to the lane point once the swing has gone off
	if t < d.hit + (ctx.me.ap or 0.4) + 0.12 then return true end
	if t > d.hit + U.knob("sup_pull_walk", 9) then return false end
	act.move(d.to) return true
end

-- ------------------------------------------------------------------------------------------------ stacks
-- A camp to stack this minute: ours (the enemy's too for a pos 4 late), not small, nobody else on it, reachable
-- before the hit, and worth it (a core that will farm it: large and ancient camps for the carry later).
function S.StackPlan(ctx, opts)
	opts = opts or {}
	local t, minute, sec = S.clock(ctx)
	if t < U.knob("sup_stack_from", 105) or t > U.knob("sup_stack_until", 2400) then return nil, "time" end
	if sec < U.knob("sup_stack_walk", 28) or sec > 51 then return nil, "not now" end
	if not S.calm(ctx, 0.5) then return nil, "not calm" end
	local T = S.team(ctx)
	local ms = max(200, ctx.me.ms or 300)
	local ranged = not ctx.me.melee
	local hitBase = U.knob("sup_stack_at", 53.3) + (ranged and U.knob("sup_stack_ranged", 0.6) or 0)
	local carry = S.allyByPos(ctx, 1)
	local carryLvl = carry and carry.level or 1
	local best, bv
	for _, c in ipairs(S.Camps(ctx)) do
		local mine = c.team == ctx.team
		if (mine or opts.enemyCamps) and c.type ~= "small" then
			local claim = T.claim[c.key]
			if not (claim and claim.minute == minute and claim.pid ~= ctx.pid) and T.used[c.key] ~= minute then
				local d = U.dist(ctx.me.loc, c.loc)
				local walk = d / ms
				if walk <= hitBase - sec - 1 then
					local v = (c.type == "large" and 1.0) or (c.type == "ancient" and ((carryLvl >= U.knob("sup_ancient_lvl", 11)) and 1.1 or 0.2)) or 0.6
					if not mine then v = v * 0.6 end
					if opts.near and U.dist(c.loc, opts.near) > U.knob("sup_stack_near", 3500) then v = v * 0.3 end
					v = v / (1 + d / 3000)
					if S.danger(ctx, c.loc, 900) * S.C(ctx, "missingCare") > 0.5 then v = v * 0.2 end
					if bv == nil or v > bv then best, bv = c, v end
				end
			end
		end
	end
	if best == nil or bv < U.knob("sup_stack_min", 0.15) then return nil, "no camp" end
	if not S.roll(ctx, "stack" .. minute, (opts.rate or 1) * S.C(ctx, "stackRate"), 30) then return nil, "skipped" end
	T.claim[best.key] = { pid = ctx.pid, minute = minute }
	local err = S.noise(ctx, "stackT", 30) * S.C(ctx, "timeErr")
	return { camp = best, hitAt = minute * 60 + hitBase + err, minute = minute, value = bv }, "stack"
end
function S.StackAct(ctx, intent)
	local d = intent.data
	local t = ctx.t or DotaTime()
	local act = ctx.act
	local home = ctx.base or GetAncient(ctx.team):GetLocation()
	if d.away == nil then
		-- the way out: back toward where it came from (our base side), far enough for the camp to be empty at x:00
		d.away = U.toward(d.camp.loc, home, U.knob("sup_stack_lead", 1100))
	end
	if d.hit == nil then
		local stand = U.toward(d.camp.loc, d.away, max(300, min(600, (ctx.me.range or 150) + 150)))
		if t < d.hitAt then
			if U.dist(ctx.me.loc, stand) > 80 then act.move(stand) return true end
			return true
		end
		if t > d.hitAt + 2.5 then d.hit = false return false end      -- too late: walking in now would ruin it
		local best, bd
		for _, c in ipairs(ctx.creeps.neutral or {}) do
			if U.valid(c) then
				local dd = U.dist(c:GetLocation(), ctx.me.loc)
				if bd == nil or dd < bd then best, bd = c, dd end
			end
		end
		if best == nil then
			if U.dist(ctx.me.loc, d.camp.loc) > 500 then act.move(d.camp.loc) return true end
			d.hit = false
			S.team(ctx).used[d.camp.key] = d.minute         -- nothing there: an empty camp
			return false
		end
		if act.attack(best, { kind = "stack" }) then d.hit = t end
		return true
	end
	if d.hit == false then return false end
	if t < d.hit + (ctx.me.ap or 0.4) + 0.12 then return true end
	local _, minute = S.clock(ctx)
	if minute > d.minute and not d.counted then
		d.counted = true
		local m = S.mem(ctx)
		m.stacks = (m.stacks or 0) + 1
		S.note(ctx, "stack", "stacked " .. tostring(d.camp.type) .. " camp", 10)
		return false
	end
	act.move(d.away) return true
end

-- ------------------------------------------------------------------------------------------------ camp blocks
-- An enemy pull camp in our lane that we can see is empty near the minute: stand in its spawn box over x:00 so it
-- does not come back (a body in the box stops the spawn).
function S.BlockPlan(ctx)
	local t, minute, sec = S.clock(ctx)
	if t < 50 or t > U.knob("sup_block_until", 600) then return nil, "time" end
	if sec < U.knob("sup_block_from", 44) then return nil, "not now" end
	local pc = S.PullCamp(ctx, ctx.lane, GetOpposingTeam())
	if pc == nil then return nil, "no camp" end
	local camp = pc.camp
	local d = U.dist(ctx.me.loc, camp.loc)
	local ms = max(200, ctx.me.ms or 300)
	if d / ms > 60 - sec - 0.8 then return nil, "far" end
	local empty = S.campEmpty(ctx, camp)
	if empty ~= true then return nil, "not seen empty" end
	if S.foesWithin(ctx, 900, camp.loc) > 0 then return nil, "enemies" end
	if not S.roll(ctx, "block" .. minute, S.C(ctx, "blockRate"), 30) then return nil, "skipped" end
	return { camp = camp, minute = minute }, "block"
end
function S.BlockAct(ctx, intent)
	local d = intent.data
	local t, minute, sec = S.clock(ctx)
	if minute > d.minute and sec > 1.5 then
		local m = S.mem(ctx)
		m.blocks = (m.blocks or 0) + 1
		S.note(ctx, "block", "blocked their pull camp", 20)
		return false
	end
	local box = d.camp.loc
	if U.dist(ctx.me.loc, box) > 60 then ctx.act.move(box) return true end
	return true
end

-- ------------------------------------------------------------------------------------------------ saves
-- Abilities of this hero that save an ally (from the data tables): heal, shield, invulnerable, banish, dispel, a
-- swap or push. kind = how it saves.
local SAVEKINDS = { "invuln", "banish", "cyclone", "shield", "heal", "dispelEnemy", "dispelSelf", "invis", "haste" }
function S.SaveSpells(ctx)
	local m = S.mem(ctx)
	if m.saveSpells ~= nil then return m.saveSpells end
	local list = {}
	local A = abilities()
	for i = 0, 23 do
		local okA, ab = pcall(ctx.bot.GetAbilityInSlot, ctx.bot, i)
		if okA and ab ~= nil then
			local name = ab:GetName()
			local spec = A and A[name]
			if spec ~= nil and spec.behavior ~= "passive" and (spec.team == "ally" or spec.team == "both") then
				local tags = {}
				for _, tg in ipairs(spec.tags or {}) do tags[tg] = true end
				local eff = spec.effect or {}
				local kind = nil
				for _, k in ipairs(SAVEKINDS) do if eff[k] ~= nil then kind = k break end end
				if tags.save or kind ~= nil then
					list[#list + 1] = { name = name, kind = kind or "save", range = spec.castRange, self = spec.behavior == "none",
						dispel = (tags.dispel or eff.dispelSelf) and true or false }
				end
			end
		end
	end
	m.saveSpells = list
	return list
end
-- worth: who is saved first (the carry, then mid, then offlane, the supports, then itself)
local SAVEW = { [1] = 1.0, [2] = 0.9, [3] = 0.75, [4] = 0.55, [5] = 0.5 }
-- Who is about to die or is locked down with enemies on them, from what the bot sees: ally hp falling under fire
-- or a stun/hex on them with an enemy next to them.
function S.SaveNeed(ctx)
	local best, bv, bwhy
	local hpLine = U.knob("sup_save_hp", 0.33) + S.noise(ctx, "saveHp", 10) * 0.08 * (1 - ((ctx.P and ctx.P.s) or 0.5))
	for _, a in ipairs(ctx.allies or {}) do
		local u = a.unit
		if a.alive and u ~= nil and U.valid(u) and a.loc and U.dist(a.loc, ctx.me.loc) < U.knob("sup_save_r", 1200) then
			local hit = false
			local okH, h = pcall(u.WasRecentlyDamagedByAnyHero, u, 1.5)
			hit = okH and h == true
			local locked = false
			for _, fn in ipairs({ "IsStunned", "IsHexed", "IsRooted" }) do
				local f = u[fn]
				if f ~= nil then
					local ok, v = pcall(f, u)
					if ok and v then locked = true end
				end
			end
			local foes = S.foesWithin(ctx, 700, a.loc)
			local v, why = 0, nil
			if hit and (a.hpPct or 1) < hpLine and foes > 0 then v, why = 1 - (a.hpPct or 1), "low"
			elseif locked and foes > 0 and hit then v, why = 0.45, "locked" end
			if v > 0 then
				v = v * (SAVEW[a.pos or 5] or 0.5)
				if bv == nil or v > bv then best, bv, bwhy = a, v, why end
			end
		end
	end
	-- itself last
	if best == nil and ctx.me.hpPct < hpLine and (ctx.me.lastHitByHero or 99) < 1.5 and S.foesWithin(ctx, 700) > 0 then
		return { unit = ctx.bot, pid = ctx.pid, pos = ctx.pos, hpPct = ctx.me.hpPct, loc = ctx.me.loc, self = true }, 0.3, "self"
	end
	return best, bv, bwhy
end
-- The save order: the tool that fits (an invulnerable / banish when it is about to die, a dispel when locked, a
-- push out when it faces home, a heal or shield otherwise), after the bot's reaction and only if it noticed at all.
function S.Save(ctx)
	local a, v, why = S.SaveNeed(ctx)
	local m = S.mem(ctx)
	if a == nil then m.saveFor, m.saveSince = nil, nil return nil end
	local t = GameTime()
	if m.saveFor ~= a.pid or m.saveSince == nil then m.saveFor, m.saveSince = a.pid, t end
	-- reaction: the core's reaction time plus a support-specific lateness; and some saves are never seen at all
	local late = (ctx.P and ctx.P.react or 0.25) + S.C(ctx, "saveLate") * (1 + 0.3 * S.noise(ctx, "saveLate", 6))
	if ctx.P and ctx.P.perfect then late = 0 end
	if t - m.saveSince < late then return nil end
	if not S.roll(ctx, "save" .. tostring(a.pid), S.C(ctx, "saveRate"), 6) then
		S.note(ctx, "nosave", "misses the save on " .. tostring(a.pid), 8)
		return nil
	end
	local target = a.unit
	local dist = a.self and 0 or U.dist(a.loc, ctx.me.loc)
	local function inRange(r) return a.self or dist <= (r or 600) + 100 end
	-- spells first (they are what the hero is for), then items
	local spells = S.SaveSpells(ctx)
	local pick
	for _, sp in ipairs(spells) do
		local ab = ctx.bot:GetAbilityByName(sp.name)
		if S.ready(ab) then
			local r = sp.range
			if type(r) == "table" then r = r[#r] end
			local ok = inRange(tonumber(r) or 600) or sp.self
			-- an invulnerable / banish / grave-like save only when it is about to die; a dispel for a lock; heals and
			-- shields whenever it is in trouble
			local fits = (sp.kind == "invuln" or sp.kind == "banish" or sp.kind == "cyclone" or sp.kind == "save") and why == "low"
					and (a.hpPct or 1) < U.knob("sup_save_last", 0.25)
				or sp.dispel and why == "locked"
				or (sp.kind == "heal" or sp.kind == "shield") and why == "low"
				or (sp.kind == "invis" or sp.kind == "haste") and why == "low"
			if ok and fits then pick = { ability = sp.name, on = sp.self and "self" or "target", target = target, why = "save " .. sp.kind } break end
		end
	end
	if pick == nil then
		local glim, force, lotus = S.item(ctx, "item_glimmer_cape"), S.item(ctx, "item_force_staff") or S.item(ctx, "item_hurricane_pike"), S.item(ctx, "item_lotus_orb")
		if why == "locked" and lotus and S.ready(lotus) and inRange(900) then
			pick = { ability = "item_lotus_orb", on = "target", target = target, why = "lotus dispel" }
		elseif why == "low" and glim and S.ready(glim) and inRange(600) then
			pick = { ability = "item_glimmer_cape", on = "target", target = target, why = "glimmer save" }
		elseif why == "low" and force and S.ready(force) and inRange(550) and ctx.base ~= nil then
			local u = target
			local ang = 180
			local okA, va = pcall(U.angleTo, u, ctx.base)
			if okA then ang = va end
			if ang < U.knob("sup_force_angle", 60) then
				pick = { ability = force:GetName(), on = "target", target = target, why = "force out" }
			end
		elseif lotus and S.ready(lotus) and inRange(900) then
			pick = { ability = "item_lotus_orb", on = "target", target = target, why = "lotus" }
		end
	end
	if pick == nil then return nil end
	pick.prio = 0.95
	pick.walk = not a.self
	pick.saved = a.pid
	return pick, a
end

-- ------------------------------------------------------------------------------------------------ dust
-- An enemy that vanished next to us where our team has vision went invisible: dust it (only what was seen).
function S.Dust(ctx)
	local dust = S.item(ctx, "item_dust")
	if dust == nil or not S.ready(dust) then return nil end
	local t = GameTime()
	for _, v in ipairs(S.enemies(ctx)) do
		if v.alive and not v.live and v.loc and v.lostAt and t - v.lostAt < 1.5 and U.dist(v.loc, ctx.me.loc) < 900 then
			local okV, vis = S.call("IsLocationVisible", v.loc)
			if okV and vis then return { ability = "item_dust", on = "self", why = "dust " .. tostring(v.pid), prio = 0.9 } end
		end
	end
	return nil
end

-- ------------------------------------------------------------------------------------------------ shopping
-- What the support wants in its bags now (the core's shop executor buys; see INTERFACES / report). Wards and
-- sentries by phase and rating, smoke for ganks, dust against invisible heroes, regen in lane, always a TP.
local function enemyHasInvis(ctx)
	local T = S.team(ctx)
	if T.invis ~= nil and not U.every(T, "invis", 30) then return T.invis end
	local A = abilities()
	local n = 0
	for _, v in ipairs(S.enemies(ctx)) do
		local items = v.items or {}
		if items.item_invis_sword or items.item_silver_edge or items.item_glimmer_cape then n = n + 1
		elseif A ~= nil and v.name ~= nil then
			local H = opt("data/heroes")
			local h = H and H[v.name]
			for _, an in ipairs((h and h.abilities) or {}) do
				local sp = A[an]
				if sp and sp.effect and sp.effect.invis and (sp.team == "self" or sp.team == nil) then n = n + 1 break end
			end
		end
	end
	T.invis = n
	return n
end
S.EnemyInvis = enemyHasInvis
function S.Count(ctx, name)
	local n = 0
	for slot = 0, 8 do
		local it = ctx.bot:GetItemInSlot(slot)
		if it ~= nil and it:GetName() == name then n = n + S.charges(it) end
	end
	return n
end
function S.Shopping(ctx)
	local out = {}
	local t = ctx.t or DotaTime()
	local gold = ctx.me.gold or 0
	local function want(item, n, why, prio)
		local have = S.Count(ctx, item)
		if item == "item_ward_observer" or item == "item_ward_sentry" then
			local okD = S.item(ctx, "item_ward_dispenser")
			if okD then have = have + 1 end
		end
		if have < n then out[#out + 1] = { item = item, n = n - have, why = why, prio = prio or 0.5 } end
	end
	if S.Count(ctx, "item_tpscroll") < 1 and t > 60 then want("item_tpscroll", 1, "tp", 0.9) end
	-- observers: the pos 5 takes them all early, the pos 4 shares from the mid game
	local okS, stock = S.call("GetItemStockCount", "item_ward_observer")
	stock = (okS and type(stock) == "number") and stock or 0
	local share = (ctx.pos == 5) and 1 or ((t > U.knob("sup_obs4_from", 600)) and 0.5 or 0)
	if stock > 0 and share > 0 and S.roll(ctx, "wardBuy", S.C(ctx, "wardBuy"), 60) then
		want("item_ward_observer", min(stock, (ctx.pos == 5) and 2 or 1), "obs", 0.8)
	end
	-- sentries: in lane for their lane wards, more later for objectives; against invisible heroes always
	local sen = (t < 600 and 1) or (t < 1500 and 2) or 3
	if enemyHasInvis(ctx) > 0 then sen = sen + 1 end
	if S.roll(ctx, "senBuy", S.C(ctx, "sentryBuy"), 60) then want("item_ward_sentry", sen, "sentry", 0.6) end
	if ctx.pos == 4 and t > U.knob("sup_smoke_from", 300) then want("item_smoke_of_deceit", 1, "smoke", 0.55) end
	if enemyHasInvis(ctx) > 0 and t > 300 and S.roll(ctx, "dustBuy", S.C(ctx, "sentryBuy"), 120) then want("item_dust", 1, "dust", 0.5) end
	if t < U.knob("sup_regen_until", 720) then
		if ctx.me.hpPct < 0.6 and S.Count(ctx, "item_flask") == 0 then want("item_flask", 1, "salve", 0.7) end
		if S.Count(ctx, "item_tango") == 0 and ctx.me.hpPct < 0.85 then want("item_tango", 1, "tango", 0.6) end
		if ctx.me.manaPct ~= nil and ctx.me.manaPct < 0.35 and S.Count(ctx, "item_clarity") == 0 then want("item_clarity", 1, "clarity", 0.55) end
	end
	table.sort(out, function(a, b) return a.prio > b.prio end)
	out.gold = gold
	return out
end

-- ------------------------------------------------------------------------------------------------ farm left to the cores
-- Waves in lanes no core is near or heading to, and our camps no core is on: what a support may take. A weaker
-- support takes the cores' farm too (stealFarm).
function S.FarmRoute(ctx)
	local out = {}
	local cores = {}
	for _, a in ipairs(S.allies(ctx)) do
		if (a.pos or 9) <= 3 and a.loc then
			cores[#cores + 1] = a.loc
			if a.intent and a.intent.loc then cores[#cores + 1] = a.intent.loc end
		end
	end
	local strict = S.C(ctx, "sacrifice")
	local steal = S.roll(ctx, "stealFarm", S.C(ctx, "stealFarm"), 30)
	local function freeOf(loc)
		if steal then return true end
		for _, c in ipairs(cores) do if U.dist(c, loc) < U.knob("sup_core_farm_r", 2200) * strict then return false end end
		return true
	end
	for _, lane in ipairs({ LANE_TOP, LANE_MID, LANE_BOT }) do
		local ok, loc = S.call("GetLaneFrontLocation", ctx.team, lane, 0)
		if ok and loc ~= nil and freeOf(loc) and S.danger(ctx, loc, 1200) * S.C(ctx, "missingCare") < 0.6 then
			out[#out + 1] = { kind = "wave", loc = loc, lane = lane, value = 1 / (1 + U.dist(loc, ctx.me.loc) / 3000) }
		end
	end
	for _, c in ipairs(S.Camps(ctx)) do
		if c.team == ctx.team and c.type ~= "ancient" and freeOf(c.loc) then
			out[#out + 1] = { kind = "camp", loc = c.loc, camp = c, value = 0.6 / (1 + U.dist(c.loc, ctx.me.loc) / 2500) }
		end
	end
	table.sort(out, function(a, b) return a.value > b.value end)
	while #out > 4 do table.remove(out) end
	return out
end

-- ------------------------------------------------------------------------------------------------ fight stance
function S.Stance(ctx, F, initiator)
	local carry = S.allyByPos(ctx, 1)
	local peel = nil
	if carry ~= nil and carry.loc ~= nil then
		for _, v in ipairs(ctx.foes or {}) do
			if v.loc and v.melee and U.dist(v.loc, carry.loc) < 450 then peel = carry.pid break end
		end
	end
	local first = "save"
	if initiator then first = "init" elseif peel == nil and S.Save(ctx) == nil then first = "follow" end
	return { line = initiator and "mid" or "back", first = first, peel = peel }
end

-- ------------------------------------------------------------------------------------------------ runes, shrines, lotus
-- Shrines of Wisdom (npc_dota_xp_fountain, every 7 min) and Lotus Pools (npc_dota_lotus_pool) are found on the map
-- when the team can see them; the nearer one of each is ours to take.
function S.Landmarks(ctx)
	local T = S.team(ctx)
	if T.marks ~= nil and (T.marks.n > 0 or not U.every(T, "marks", 20)) then return T.marks end
	local marks = { shrine = {}, lotus = {}, n = 0 }
	local list = S.list("UNIT_LIST_ALL") or {}
	do
		for _, u in pairs(list) do
			if u ~= nil and not u:IsNull() then
				local okN, name = pcall(u.GetUnitName, u)
				if okN and name == "npc_dota_xp_fountain" then marks.shrine[#marks.shrine + 1] = u:GetLocation() marks.n = marks.n + 1
				elseif okN and name == "npc_dota_lotus_pool" then marks.lotus[#marks.lotus + 1] = u:GetLocation() marks.n = marks.n + 1 end
			end
		end
	end
	T.marks = marks
	return marks
end
local function ourSide(ctx, list)
	local home = ctx.base or GetAncient(ctx.team):GetLocation()
	local best, bd
	for _, loc in ipairs(list) do
		local d = U.dist(loc, home)
		if bd == nil or d < bd then best, bd = loc, d end
	end
	return best
end
-- Shrine of Wisdom: be standing in it as it opens (x:00 every shrine_every minutes; it counts down 3 s)
function S.ShrinePlan(ctx)
	local t = ctx.t or DotaTime()
	local every = U.knob("sup_shrine_every", 7) * 60
	local nextAt = (floor(t / every) + 1) * every
	if t >= every and t - floor(t / every) * every < 8 then nextAt = floor(t / every) * every end
	local lead = nextAt - t
	local marks = S.Landmarks(ctx)
	local loc = ourSide(ctx, marks.shrine)
	if loc == nil then return nil, "unknown" end
	local walk = U.dist(ctx.me.loc, loc) / max(200, ctx.me.ms or 300)
	if lead > walk + 8 or lead < -6 then return nil, "not now" end
	if not S.calm(ctx, 0.35) then return nil, "not calm" end
	if S.danger(ctx, loc, 1000) * S.C(ctx, "missingCare") > 0.8 then return nil, "risky" end
	if not S.roll(ctx, "shrine" .. floor(nextAt), S.C(ctx, "runeCare"), 60) then return nil, "skipped" end
	return { loc = loc, at = nextAt }, "shrine"
end
-- Lotus Pool: take the lotuses when it has grown some (every lotus_every s from lotus_first) and it is on the way
function S.LotusPlan(ctx)
	local t = ctx.t or DotaTime()
	local first, every = U.knob("sup_lotus_first", 180), U.knob("sup_lotus_every", 180)
	if t < first then return nil, "time" end
	local T = S.team(ctx)
	local grown = floor((t - first) / every) + 1
	if (T.lotusTaken or 0) >= grown then return nil, "taken" end
	local loc = ourSide(ctx, S.Landmarks(ctx).lotus)
	if loc == nil then return nil, "unknown" end
	local d = U.dist(ctx.me.loc, loc)
	if d > U.knob("sup_lotus_r", 2600) then return nil, "far" end
	if not S.calm(ctx, 0.3) then return nil, "not calm" end
	if not S.roll(ctx, "lotus" .. grown, S.C(ctx, "runeCare"), 60) then return nil, "skipped" end
	return { loc = loc, grown = grown }, "lotus"
end
function S.StandAct(ctx, intent)
	local d = intent.data
	local t = ctx.t or DotaTime()
	if U.dist(ctx.me.loc, d.loc) > U.knob("sup_stand_r", 120) then ctx.act.move(d.loc) return true end
	d.inAt = d.inAt or t
	local need = (d.kind == "lotus") and U.knob("sup_lotus_hold", 2.0) or U.knob("sup_shrine_hold", 3.4)
	if d.at ~= nil then
		if t >= d.at + need then S.note(ctx, "shrine", "took the shrine", 20) return false end
	elseif t - d.inAt >= need then
		S.team(ctx).lotusTaken = d.grown
		S.note(ctx, "lotus", "took the lotuses", 20)
		return false
	end
	return true
end

-- ------------------------------------------------------------------------------------------------ tasks
-- One running task per bot (a pull, stack, block, ward walk, shrine ...). Its data lives across decision ticks so the
-- executor keeps its place (waiting, hit, leading away); it ends when the executor says so or when its time is up.
function S.Task(ctx)
	local m = S.mem(ctx)
	local k = m.task
	if k ~= nil and (k.data.done or GameTime() > k.untilT) then
		m.task = nil
		k = nil
	end
	return k
end
function S.StartTask(ctx, label, score, why, act, data, maxT)
	local m = S.mem(ctx)
	data = data or {}
	m.task = { label = label, score = score, why = why, act = act, data = data, untilT = GameTime() + (maxT or 20) }
	S.note(ctx, "task" .. label, why, 3)
	return m.task
end
function S.EndTask(ctx) S.mem(ctx).task = nil end
function S.TaskIntent(ctx, k)
	local fn = k.act
	local it = S.intent(ctx, k.label, k.score, k.why, function(c, intent)
		local r = fn(c, intent)
		if not r then
			intent.data.done = true
			intent.till = GameTime()          -- decide again next frame (the brain re-decides once `till` has passed)
		end
		return r
	end, k.data, 0.6)
	return it
end

-- Intent kinds the core knows (they get its mode name, situation and the role's weight); the rest are "custom"
-- with the mode name they report (INTERFACES rev 2, item 7).
local KINDS = { ward = true, deward = true, pull = true, stack = true, gank = true, rune = true }
local MODEKIND = { save = "attack", dust = "attack", smoke = "roam", block = "farm", shrine = "rune", lotus = "rune" }
function S.intent(ctx, label, score, why, act, data, ttl)
	local kind = KINDS[label] and label or "custom"
	return { kind = kind, score = score, why = "p" .. tostring(ctx.pos) .. " " .. why, src = "role", ttl = ttl or 1.0,
		modeKind = (kind == "custom") and (MODEKIND[label] or "roam") or nil, act = act, data = data or {}, label = label }
end
-- when the supports' lane phase ends (the core's rule: kuro/skill LaneEnd, else 8:00 for a support)
function S.laneEnd(ctx)
	local K = U.skill and U.skill()
	if K and K.LaneEnd then
		local ok, v = pcall(K.LaneEnd, ctx.bot)
		if ok and type(v) == "number" then return v end
	end
	return U.knob("sup_lane_end", 480)
end
-- an order the support layer casts as a custom intent (saves, dust, smoke)
function S.CastAct(ctx, intent)
	local o = intent.data.order
	if o == nil or intent.data.done then return false end
	local r = ctx.act.cast(o)
	if r == "cast" or r == true then
		intent.data.done = true
		S.note(ctx, "cast" .. tostring(o.ability), o.why or tostring(o.ability), 3)
	end
	return r ~= false and r ~= nil
end

return S
