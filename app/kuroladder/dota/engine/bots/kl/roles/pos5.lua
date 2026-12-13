-- KuroLadder engine: the hard support (pos 5). Lanes for the carry (harass, deny, leaves the last hits, stands
-- behind it), pulls the lane when the wave would push out, blocks the enemy's emptied pull camp when it lanes against
-- one, stacks when the lane can spare it, carries the team's observers and sentries (real spots, objectives,
-- dewarding), saves, keeps the shopping list (wards, sentries, dust, regen, TP) and leaves the farm to the cores.
-- How well it does each of these comes from its rating (roles/support.lua S.CURVE and the core's profile P).
local U = require(GetScriptDirectory() .. "/kl/util")
local S = require(GetScriptDirectory() .. "/kl/roles/support")
local V = require(GetScriptDirectory() .. "/kl/roles/vision")
local R = {}
R.pos = 5
local max, min = math.max, math.min

-- shared order of business for both supports: a save beats everything the role offers, then a running task,
-- then new tasks in the order given. Each check runs at most every few seconds (the budget).
function R.Propose(ctx, out)
	local t = ctx.t or DotaTime()
	local m = S.mem(ctx)
	V.Observe(ctx)
	local save, ally = S.Save(ctx)
	if save ~= nil then
		out[#out + 1] = S.intent(ctx, "save", U.knob("sup_save_score", 0.93), save.why .. " " .. tostring(ally and ally.pid), S.CastAct, { order = save }, 0.4)
	end
	local dust = S.Dust(ctx)
	if dust ~= nil then out[#out + 1] = S.intent(ctx, "dust", 0.8, dust.why, S.CastAct, { order = dust }, 0.4) end
	local k = S.Task(ctx)
	if k ~= nil then
		out[#out + 1] = S.TaskIntent(ctx, k)
		return
	end
	R.NewTask(ctx, out)
end

function R.NewTask(ctx, out)
	local t = ctx.t or DotaTime()
	local m = S.mem(ctx)
	local laning = t < S.laneEnd(ctx)
	-- a ward we can see: kill it
	if U.every(m, "dw", 0.5) then
		local d = V.DewardPlan(ctx)
		if d ~= nil then
			out[#out + 1] = S.intent(ctx, "deward", d.score, "deward " .. d.kind, V.DewardAct, { unit = d.unit, kind = d.kind }, 1.0)
		end
	end
	-- the pull (laning, in our safe lane)
	if laning and U.every(m, "pull", 0.5) then
		local p, why = S.PullPlan(ctx, ctx.lane)
		m.lastPull = why
		if p ~= nil then
			S.StartTask(ctx, "pull", U.knob("sup_pull_score", 0.6), "pull " .. tostring(p.camp.type), S.PullAct, p, 25)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- block their pull camp when we lane against one (a pos 5 in the offlane, or a dual lane)
	if laning and U.every(m, "block", 1.0) then
		local b = S.BlockPlan(ctx)
		if b ~= nil then
			S.StartTask(ctx, "block", 0.55, "block camp", S.BlockAct, b, 20)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- observers
	if U.every(m, "ward", 1.0) then
		local w, why = V.WardPlan(ctx)
		m.lastWard = why
		if w ~= nil then
			S.StartTask(ctx, "ward", w.score, string.format("ward (%d,%d)%s", math.floor(w.loc.x), math.floor(w.loc.y), w.obj and (" " .. w.obj) or ""), V.WardAct, w, 40)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- sentries
	if U.every(m, "sen", 2.0) then
		local w, why = V.SentryPlan(ctx)
		if w ~= nil then
			S.StartTask(ctx, "ward", w.score, string.format("%s (%d,%d)", why, math.floor(w.loc.x), math.floor(w.loc.y)), V.WardAct, w, 35)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- stacks: in lane only near the lane when the wave is pushed out; freely afterwards
	if U.every(m, "stack", 1.0) then
		local opts = { rate = laning and U.knob("sup5_stack_lane", 0.35) or U.knob("sup5_stack_mid", 0.6) }
		if laning then
			opts.near = ctx.me.loc
			if S.front(ctx, ctx.lane) < U.knob("sup_stack_front", 0.5) then opts = nil end
		end
		if opts ~= nil then
			local st = S.StackPlan(ctx, opts)
			if st ~= nil then
				S.StartTask(ctx, "stack", U.knob("sup_stack_score", 0.55), "stack " .. tostring(st.camp.type), S.StackAct, st, 35)
				out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
				return
			end
		end
	end
	-- the shrine and the lotuses on our side
	if U.every(m, "shrine", 2.0) then
		local sh = S.ShrinePlan(ctx)
		if sh ~= nil then
			sh.kind = "shrine"
			S.StartTask(ctx, "shrine", 0.5, "shrine of wisdom", S.StandAct, sh, 30)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
		local lo = S.LotusPlan(ctx)
		if lo ~= nil and not laning then
			lo.kind = "lotus"
			S.StartTask(ctx, "lotus", 0.45, "lotus pool", S.StandAct, lo, 20)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- after the lane: stay by the core that is most out on its own (behind it, not on its farm)
	if not laning then
		local f = R.Escort(ctx)
		if f ~= nil then out[#out + 1] = f end
	end
end

-- the core furthest from help, when it is out farming a lane: the support stands behind it
function R.Escort(ctx)
	local best, bv
	local home = ctx.base or GetAncient(ctx.team):GetLocation()
	for _, a in ipairs(S.allies(ctx)) do
		if (a.pos or 9) <= 3 and a.loc and a.unit then
			local alone = 1
			for _, b in ipairs(S.allies(ctx)) do
				if b ~= a and b.loc and U.dist(a.loc, b.loc) < 1500 then alone = alone - 0.4 end
			end
			local out = U.dist(a.loc, home) / 10000
			local v = max(0, alone) * out * (a.pos == 1 and 1.2 or 1)
			if bv == nil or v > bv then best, bv = a, v end
		end
	end
	if best == nil or bv < U.knob("sup_escort_min", 0.35) then return nil end
	if U.dist(best.loc, ctx.me.loc) < 900 then return nil end
	return { kind = "follow", target = best.unit, score = U.knob("sup_escort_score", 0.38), src = "role", ttl = 2,
		why = "p5 escort " .. tostring(best.pid), data = { dist = U.knob("sup_escort_dist", 800) } }
end

function R.Lane(ctx)
	return S.LanePlan(ctx, S.Partner(ctx))
end

function R.FarmRoute(ctx) return S.FarmRoute(ctx) end

function R.Weights(ctx)
	local t = ctx.t or DotaTime()
	local sac = S.C(ctx, "sacrifice")
	return { lane = 1, farm = 1 - 0.5 * sac, fight = 1, push = 0.85, defend = 1.1, rune = (t < 60) and 1.2 or 0.8, gank = 0.7, roshan = 1,
		base = U.knob("sup_base_w", 0.85) }
end

function R.Stance(ctx, F) return S.Stance(ctx, F, false) end

-- the shopping list (bought by the core's shop executor)
function R.Shopping(ctx) return S.Shopping(ctx) end

return R
