-- KuroLadder engine: vision for the supports. Observer wards on real spots (kl/data/wardspots.lua: where pros put
-- them in 7.41/7.42, by team and game phase), pulled toward the team's objective (Roshan, a push or high ground, a
-- defence) and the lanes the cores are in; sentries on the spots the enemy uses, on suspicion (an enemy support seen
-- stopping on a ward spot) and ahead of objectives; dewarding of wards the team can see.
-- Only what a player could know: our own wards, enemy wards that are visible, enemies seen where they were seen.
local U = require(GetScriptDirectory() .. "/kl/util")
local S = require(GetScriptDirectory() .. "/kl/roles/support")
local V = {}
local max, min, floor, exp = math.max, math.min, math.floor, math.exp

local SPOTS = nil
function V.Spots()
	if SPOTS == nil then
		local ok, t = pcall(require, GetScriptDirectory() .. "/kl/data/wardspots")
		SPOTS = (ok and type(t) == "table") and t or false
	end
	return SPOTS or nil
end
V.LIFE = { obs = 360, sen = 420 }
V.UNIT = { obs = "npc_dota_observer_wards", sen = "npc_dota_sentry_wards" }

-- game phase of the spot tables
function V.Phase(t)
	if t < 60 then return "start" end
	if t < 600 then return "lane" end
	if t < 1500 then return "mid" end
	return "late"
end
local NEXT = { start = "lane", lane = "mid", mid = "late" }
local BOUND = { start = 60, lane = 600, mid = 1500 }

-- how many observers of ours we want alive (the team's, both supports together)
function V.Want(t)
	if t < 60 then return U.knob("ward_want_start", 2) end
	if t < 600 then return U.knob("ward_want_lane", 3) end
	if t < 1500 then return U.knob("ward_want_mid", 4) end
	return U.knob("ward_want_late", 4)
end

-- Roshan's pit (U.RoshPit: the one shared rule)
function V.RoshPit(t) return U.RoshPit(t) end

-- ------------------------------------------------------------------------------------------------ our wards
-- Live wards of our team from the unit list (allied wards are always visible to us), with when each runs out.
-- Placement times come from our own record when we planted it, else from when the team first saw it.
function V.Ours(ctx)
	local T = S.team(ctx)
	local t = GameTime()
	if T.ours ~= nil and T.oursAt ~= nil and t - T.oursAt < 0.5 and t >= T.oursAt then return T.ours end
	local out = {}
	local list = S.list("UNIT_LIST_ALLIED_WARDS") or {}
	do
		for _, u in pairs(list) do
			if U.valid(u) then
				local name = u:GetUnitName()
				local kind = (name == V.UNIT.sen) and "sen" or ((name == V.UNIT.obs) and "obs" or nil)
				if kind ~= nil then
					local loc = u:GetLocation()
					local seen = T.wardSeen[u]
					if seen == nil then
						seen = t
						for _, p in ipairs(T.placed) do
							if p.kind == kind and U.dist(p.loc, loc) < 250 and t - p.at < 5 then seen = p.at break end
						end
						T.wardSeen[u] = seen
					end
					out[#out + 1] = { unit = u, loc = loc, kind = kind, at = seen, ends = seen + V.LIFE[kind] }
				end
			end
		end
	end
	T.ours, T.oursAt = out, t
	return out
end
-- enemy wards our team can see now
function V.Theirs(ctx)
	local out = {}
	local list = S.list("UNIT_LIST_ENEMY_WARDS") or {}
	do
		for _, u in pairs(list) do
			if U.seen(u) then
				local name = u:GetUnitName()
				local kind = (name == V.UNIT.sen) and "sen" or ((name == V.UNIT.obs) and "obs" or nil)
				if kind ~= nil then out[#out + 1] = { unit = u, loc = u:GetLocation(), kind = kind } end
			end
		end
	end
	return out
end
-- how much of a spot our live wards already cover (1 = fully, fading when the ward is about to run out)
function V.Covered(ours, loc, kind, t)
	local r = (kind == "sen") and U.knob("ward_cover_sen", 900) or U.knob("ward_cover_obs", 1250)
	local best = 0
	for _, w in ipairs(ours) do
		if w.kind == kind then
			local d = U.dist(w.loc, loc)
			if d < r then
				local left = w.ends - t
				local c = (left > 40) and 1 or max(0, left / 40)
				c = c * (1 - 0.5 * d / r)
				if c > best then best = c end
			end
		end
	end
	return best
end

-- ------------------------------------------------------------------------------------------------ spot choice
-- Spots of a kind for a team now: this phase's, and the next phase's when it is less than 90 s away.
function V.Candidates(team, kind, t)
	local D = V.Spots()
	if D == nil or D[kind] == nil or D[kind][team] == nil then return {} end
	local ph = V.Phase(t)
	local out = {}
	local function add(list, w)
		for _, s in ipairs(list or {}) do out[#out + 1] = { s = s, w = w, loc = Vector(s.x, s.y, 0) } end
	end
	add(D[kind][team][ph], 1)
	if NEXT[ph] and BOUND[ph] - t < 90 then add(D[kind][team][NEXT[ph]], 0.8) end
	return out
end
local function laneNear(loc, lane, r)
	local _, d = S.nearestOnLane(lane, loc)
	return d ~= nil and d < r
end
-- What a spot is worth now: how often pros use it, less if it gets killed, the team's objective, the cores' lanes,
-- what is already covered, the walk, and the danger of the walk (a weaker support weighs the last ones less).
function V.Score(ctx, c, kind, ours, objLoc, objW)
	local t = ctx.t or DotaTime()
	local s = c.s
	local v = (s.f or 0.02) * c.w * (1 - 0.5 * (s.dw or 0.2))
	local parts = {}
	if objLoc ~= nil then
		local d = U.dist(c.loc, objLoc)
		local r = U.knob("ward_obj_r", 1500)
		local b = 1 + objW * U.knob("ward_obj_boost", 5) * exp(-(d / r) * (d / r))
		-- with an objective called, vision elsewhere can wait
		if d > U.knob("ward_obj_far", 3500) then b = b * (1 - U.knob("ward_obj_far_cut", 0.7) * objW) end
		v = v * b
		parts.obj = b
	end
	-- laning: the lanes our cores are in matter more
	if t < 600 and ctx.lane ~= nil and laneNear(c.loc, ctx.lane, U.knob("ward_lane_r", 2600)) then
		v = v * U.knob("ward_lane_boost", 1.5)
		parts.lane = true
	end
	local cov = V.Covered(ours, c.loc, kind, t)
	v = v * (1 - 0.95 * cov)
	-- the walk: with an objective called the support goes there anyway, so the walk counts less
	local d = U.dist(ctx.me.loc, c.loc)
	v = v * exp(-d / (U.knob("ward_walk_r", 4500) * (1 + (objLoc and objW or 0))))
	local risk = S.danger(ctx, c.loc, 1200) * S.C(ctx, "missingCare")
	v = v * max(0.05, 1 - U.knob("ward_risk_w", 0.6) * risk)
	parts.cov, parts.dist, parts.risk = cov, d, risk
	return v, parts
end
-- The team's objective, if any, as a place to have vision around (and how much it should pull the choice)
function V.Objective(ctx)
	local t = ctx.t or DotaTime()
	local plan = ctx.W and ctx.W.plan
	if plan ~= nil and plan.loc ~= nil then
		local w = (plan.kind == "roshan" or plan.kind == "highground" or plan.kind == "smoke") and 1.0 or 0.7
		return plan.loc, w, plan.kind
	end
	-- Roshan coming back: vision on the pit before the window (8 to 11 minutes after the kill)
	local okR, killed = S.call("GetRoshanKillTime")
	if okR and type(killed) == "number" and killed > 0 then
		local since = t - killed
		if since > U.knob("ward_rosh_from", 7.5 * 60) and since < 11 * 60 then return V.RoshPit(t), 0.8, "rosh window" end
	end
	return nil, 0, nil
end
function V.Pick(ctx, kind, team)
	local t = ctx.t or DotaTime()
	local ours = V.Ours(ctx)
	local objLoc, objW, objKind = V.Objective(ctx)
	objW = objW * S.C(ctx, "objVision")
	local cands = V.Candidates(team or ctx.team, kind, t)
	-- spots a bot of ours could not walk to lately are left out for a while (review 15: Shadow Shaman stood about
	-- 50 s on one ward order)
	local bad = S.team(ctx).badWard
	if bad ~= nil then
		local keep = {}
		for _, c in ipairs(cands) do
			local until_ = bad[math.floor(c.loc.x) .. ":" .. math.floor(c.loc.y)]
			if until_ == nil or GameTime() > until_ then keep[#keep + 1] = c end
		end
		cands = keep
	end
	if #cands == 0 then return nil end
	local best, bv, bp
	local scored = {}
	for _, c in ipairs(cands) do
		local v, parts = V.Score(ctx, c, kind, ours, objLoc, objW)
		scored[#scored + 1] = { c = c, v = v, p = parts }
		if bv == nil or v > bv then best, bv, bp = c, v, parts end
	end
	if best == nil or bv <= 0 then return nil end
	-- a weaker support puts it where it is handy: the nearest uncovered spot, whatever it is worth
	if not S.roll(ctx, "spotQ", S.C(ctx, "spotQ"), 40) then
		local near, nd
		for _, x in ipairs(scored) do
			if x.p.cov < 0.5 and (nd == nil or x.p.dist < nd) then near, nd = x, x.p.dist end
		end
		if near ~= nil and near.c ~= best then
			S.note(ctx, "spotq", string.format("wards the handy spot (%d,%d)", near.c.s.x, near.c.s.y), 30)
			return near.c, near.v, near.p, objKind
		end
	end
	return best, bv, bp, objKind
end

-- ------------------------------------------------------------------------------------------------ observer plan
-- Ward when it holds an observer, the team is short of live observers (or the objective wants one), there is a
-- spot worth the walk, and the bot is calm. The rating decides how often an opportunity is taken at all.
function V.WardPlan(ctx)
	local t = ctx.t or DotaTime()
	if t < U.knob("ward_from", -55) then return nil, "time" end
	local item, toggle = S.wardItem(ctx, "obs")
	if item == nil then return nil, "no ward" end
	local ours = V.Ours(ctx)
	local live = 0
	for _, w in ipairs(ours) do if w.kind == "obs" and w.ends - t > 40 then live = live + 1 end end
	local objLoc = V.Objective(ctx)
	if live >= V.Want(t) and objLoc == nil then return nil, "enough" end
	if not S.calm(ctx, 0.35) then return nil, "not calm" end
	if not S.roll(ctx, "wardRate", S.C(ctx, "wardRate"), 25) then return nil, "skipped" end
	local c, v, parts, objKind = V.Pick(ctx, "obs")
	if c == nil or v < U.knob("ward_min_value", 0.004) then return nil, "no spot" end
	local score = U.knob("ward_score", 0.46) + (objKind and 0.12 or 0) + min(0.1, 0.03 * max(0, V.Want(t) - live))
	return { loc = c.loc, spot = c.s, item = item, toggle = toggle, kind = "obs", value = v, obj = objKind, score = score }, "ward"
end
-- walk there and plant it (the item's cast range is 500; the core walks the last bit)
function V.WardAct(ctx, intent)
	local d = intent.data
	local t = GameTime()
	if d.planted then return false end
	local dist = U.dist(ctx.me.loc, d.loc)
	if dist > U.knob("ward_cast_r", 450) then
		-- no progress toward the spot for ward_stall_s (a spot the path does not reach, or one the tower rule keeps
		-- the bot out of): give it up and mark it for the team
		if d.prog == nil or dist < d.progD - 150 or t - (d.lastAct or t) > 1 then d.prog, d.progD = t, dist end
		d.lastAct = t
		if t - d.prog > U.knob("ward_stall_s", 5) then
			local T = S.team(ctx)
			T.badWard = T.badWard or {}
			T.badWard[math.floor(d.loc.x) .. ":" .. math.floor(d.loc.y)] = t + U.knob("ward_bad_s", 180)
			S.note(ctx, "wardstall", string.format("gives up the ward at (%d,%d): no way there", floor(d.loc.x), floor(d.loc.y)), 10)
			return false
		end
		ctx.act.safeMove(d.loc)
		return true
	end
	if d.toggle == "toggle" then
		local r = ctx.act.cast({ ability = d.item, on = "toggle", why = "ward toggle" })
		d.toggle = nil
		return true
	end
	local r = ctx.act.item(d.item, { on = "point", loc = d.loc, why = "ward", walk = true, prio = 0.6 })
	d.tries = (d.tries or 0) + 1
	if r == "cast" or r == true then
		d.planted = true
		local T = S.team(ctx)
		T.placed[#T.placed + 1] = { loc = d.loc, kind = d.kind, at = t, pid = ctx.pid }
		while #T.placed > 20 do table.remove(T.placed, 1) end
		local m = S.mem(ctx)
		if d.kind == "obs" then m.obs = (m.obs or 0) + 1 else m.sen = (m.sen or 0) + 1 end
		S.note(ctx, "plant" .. d.kind, string.format("%s at (%d,%d)%s", d.kind, floor(d.loc.x), floor(d.loc.y), d.obj and (" for " .. d.obj) or ""), 2)
		return false
	end
	-- (review 15, late.lua LT-WARDCAST: Shadow Shaman held a ward order about 50 s.) In cast range and still not down
	-- after ward_cast_s: the spot cannot take a ward now (cliff, another ward, the order refused). Given up and marked
	-- for the team, like a spot it cannot walk to.
	d.inAt = d.inAt or t
	if d.tries > 30 or (t - d.inAt > U.knob("ward_cast_s", 4) and U.knob("kl_lt_wardcast", 1) == 1) then
		local T = S.team(ctx)
		T.badWard = T.badWard or {}
		T.badWard[math.floor(d.loc.x) .. ":" .. math.floor(d.loc.y)] = t + U.knob("ward_bad_s", 180)
		S.note(ctx, "wardcast", string.format("gives up the ward at (%d,%d): it will not go down", floor(d.loc.x), floor(d.loc.y)), 10)
		return false
	end
	return true
end

-- ------------------------------------------------------------------------------------------------ suspicion
-- An enemy seen standing on one of the enemy's usual ward spots: a ward there is likely. Recorded for the team
-- (what any of us saw), forgotten after a ward's lifetime.
function V.Observe(ctx)
	local T = S.team(ctx)
	if not U.every(S.mem(ctx), "observe", 0.5) then return end
	local t = GameTime()
	local enemyTeam = GetOpposingTeam()
	local D = V.Spots()
	if D == nil then return end
	for _, v in ipairs(ctx.foes or {}) do
		if v.live and v.loc then
			local spots = V.Candidates(enemyTeam, "obs", ctx.t or DotaTime())
			for _, c in ipairs(spots) do
				if U.dist(c.loc, v.loc) < U.knob("ward_suspect_r", 260) then
					local key = c.s.x .. ":" .. c.s.y
					local e = T.suspect[key]
					if e == nil or t - e.at > 60 then
						T.suspect[key] = { loc = c.loc, at = t, by = v.pid, f = c.s.f }
					end
				end
			end
		end
	end
	for k, e in pairs(T.suspect) do if t - e.at > V.LIFE.obs then T.suspect[k] = nil end end
end

-- ------------------------------------------------------------------------------------------------ sentries
-- A sentry goes on a suspected enemy ward near us, ahead of the team's objective on the enemy's usual spots, or in
-- lane on their usual lane ward; never where our own sentry already sees.
function V.SentryPlan(ctx)
	local t = ctx.t or DotaTime()
	if t < 0 then return nil, "time" end
	local item, toggle = S.wardItem(ctx, "sen")
	if item == nil then return nil, "no sentry" end
	if not S.calm(ctx, 0.35) then return nil, "not calm" end
	if not S.roll(ctx, "dewardRate", S.C(ctx, "dewardRate"), 25) then return nil, "skipped" end
	local T = S.team(ctx)
	local ours = V.Ours(ctx)
	local best, bv, why
	local function consider(loc, v, w)
		if V.Covered(ours, loc, "sen", t) > 0.5 then return end
		local d = U.dist(ctx.me.loc, loc)
		v = v * exp(-d / U.knob("sen_walk_r", 3000))
		v = v * max(0.05, 1 - 0.6 * S.danger(ctx, loc, 1000) * S.C(ctx, "missingCare"))
		if bv == nil or v > bv then best, bv, why = loc, v, w end
	end
	for _, e in pairs(T.suspect) do consider(e.loc, 1.0 * (0.5 + (e.f or 0.05) * 5), "suspect") end
	local objLoc, objW, objKind = V.Objective(ctx)
	local enemyTeam = GetOpposingTeam()
	if objLoc ~= nil then
		for _, c in ipairs(V.Candidates(enemyTeam, "obs", t)) do
			if U.dist(c.loc, objLoc) < U.knob("sen_obj_r", 1800) then consider(c.loc, (c.s.f or 0.02) * 6 * objW, "obj") end
		end
	end
	if t < 600 and ctx.lane ~= nil then
		for _, c in ipairs(V.Candidates(enemyTeam, "obs", t)) do
			if laneNear(c.loc, ctx.lane, 1800) then consider(c.loc, (c.s.f or 0.02) * 3, "lane") end
		end
	end
	if best == nil or bv < U.knob("sen_min_value", 0.08) then return nil, "no spot" end
	-- the sentry goes a little short of the spot, on our side, so it reveals the ward without standing on it
	local home = ctx.base or GetAncient(ctx.team):GetLocation()
	local loc = U.toward(best, home, U.knob("sen_short", 150))
	local score = U.knob("sen_score", 0.44) + ((why == "obj") and 0.1 or 0) + ((why == "suspect") and 0.05 or 0)
	return { loc = loc, item = item, toggle = toggle, kind = "sen", value = bv, obj = why, score = score }, "sentry " .. why
end

-- ------------------------------------------------------------------------------------------------ dewarding
-- A visible enemy ward in reach: kill it (observers first: vision and gold).
function V.DewardPlan(ctx)
	local best, bv
	for _, w in ipairs(V.Theirs(ctx)) do
		local d = U.dist(ctx.me.loc, w.loc)
		if d < U.knob("deward_r", 1600) then
			local v = ((w.kind == "obs") and 1 or 0.7) / (1 + d / 1000)
			if S.danger(ctx, w.loc, 900) * S.C(ctx, "missingCare") > 0.9 then v = 0 end
			if v > 0 and (bv == nil or v > bv) then best, bv = w, v end
		end
	end
	if best == nil then return nil, "none" end
	if not S.roll(ctx, "dewardSeen", S.C(ctx, "dewardRate"), 8) then return nil, "skipped" end
	return { unit = best.unit, loc = best.loc, kind = best.kind, score = (best.kind == "obs") and U.knob("deward_score", 0.6) or 0.5 }, "deward"
end
function V.DewardAct(ctx, intent)
	local d = intent.data
	local u = d.unit
	local t = GameTime()
	if u == nil or u:IsNull() or not u:IsAlive() then
		-- gone: ours if we were hitting it just now
		if d.hitAt ~= nil and t - d.hitAt < 2.5 and not d.counted then
			d.counted = true
			local m = S.mem(ctx)
			m.dewards = (m.dewards or 0) + 1
			S.note(ctx, "deward", "dewarded " .. tostring(d.kind), 3)
		end
		return false
	end
	if not U.seen(u) then return false end                  -- lost sight of it (the sentry ran out)
	if ctx.act.attack(u, { kind = "deward" }) then d.hitAt = t end
	return true
end

return V
