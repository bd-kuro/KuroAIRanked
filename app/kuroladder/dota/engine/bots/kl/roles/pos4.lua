-- KuroLadder engine: the soft support (pos 4). Lanes with the offlaner, then roams: ganks the lane with the best kill
-- chance it can reach (smoked when the walk crosses the enemy's usual vision), rotates through the lanes and the
-- power runes, initiates when its hero can, stacks, takes the shrine and the lotuses, helps with vision and
-- dewarding, saves, and takes farm nobody else is taking. Shared support logic is in roles/support.lua, vision in
-- roles/vision.lua; the rating decides how well (S.CURVE, the core's profile P).
local U = require(GetScriptDirectory() .. "/kl/util")
local S = require(GetScriptDirectory() .. "/kl/roles/support")
local V = require(GetScriptDirectory() .. "/kl/roles/vision")
local CC = require(GetScriptDirectory() .. "/kl/roles/cores")
local PL = require(GetScriptDirectory() .. "/kl/roles/prolane")
local LT = require(GetScriptDirectory() .. "/kl/roles/late")
local R = {}
R.pos = 4
local max, min, floor, exp = math.max, math.min, math.floor, math.exp

local function opt(path)
	local ok, m = pcall(require, GetScriptDirectory() .. "/kl/" .. path)
	if ok and type(m) == "table" then return m end
	return nil
end
local Fight = opt("fight")
local World = opt("world")

-- ------------------------------------------------------------------------------------------------ ganks
-- Kill chance of a gank on this enemy with whoever is near it, as this bot reads it (misread by gankRead).
function R.KillRead(ctx, v)
	local kc = 0
	if Fight and Fight.KillChance then
		local ok, c = pcall(Fight.KillChance, ctx, v)
		if ok and type(c) == "number" then kc = c end
	end
	return U.clamp(kc + S.noise(ctx, "gank" .. tostring(v.pid), 10) * S.C(ctx, "gankRead") * 0.5, 0, 1)
end
-- Can the lane be left: the lane partner is not alone in trouble
function R.CanLeave(ctx)
	local p = S.Partner(ctx)
	if p == nil or p.loc == nil then return true end
	local foes = S.foesWithin(ctx, 1400, p.loc)
	if foes >= 2 and (p.hpPct or 1) < U.knob("gank_partner_hp", 0.55) then return false end
	return true
end
-- Does the walk to a place cross the enemy's usual ward spots (by the phase), so that a smoke is worth it
function R.NeedsSmoke(ctx, loc)
	local t = ctx.t or DotaTime()
	local enemy = GetOpposingTeam()
	local n = 0
	local a, b = ctx.me.loc, loc
	for _, c in ipairs(V.Candidates(enemy, "obs", t)) do
		-- distance from the spot to the walk (segment a-b)
		local abx, aby = b.x - a.x, b.y - a.y
		local l2 = abx * abx + aby * aby
		local f = 0
		if l2 > 1 then f = U.clamp(((c.loc.x - a.x) * abx + (c.loc.y - a.y) * aby) / l2, 0, 1) end
		local px, py = a.x + abx * f, a.y + aby * f
		local d = math.sqrt((c.loc.x - px) ^ 2 + (c.loc.y - py) ^ 2)
		if d < U.knob("smoke_seen_r", 1400) then n = n + (c.s.f or 0.02) end
	end
	return n >= U.knob("smoke_need", 0.12), n
end
-- The best gank now, or nil. Targets: enemies the bot knows where they are (seen in the last few seconds), in
-- another lane or roaming, within walking reach. Value = kill chance read - danger of the others who may be near -
-- the walk; the bar is lower for an aggressive persona.
function R.GankPlan(ctx)
	local t = ctx.t or DotaTime()
	if t < U.knob("gank_from", 150) then return nil, "time" end
	local me = ctx.me
	if me.hpPct < U.knob("gank_hp", 0.55) or (me.manaPct or 1) < U.knob("gank_mana", 0.3) then return nil, "low" end
	if not R.CanLeave(ctx) then return nil, "lane needs me" end
	-- (prolane PL-MATCH) their support is still in our lane: so are we
	if PL.Match(ctx) == "stay" then return nil, "match their support" end
	local now = GameTime()
	local ms = max(200, me.ms or 300)
	local best, bv, bkc
	for _, v in ipairs(S.enemies(ctx)) do
		if v.alive and v.loc ~= nil then
			local age = v.live and 0 or (now - (v.at or v.lostAt or now))
			local d = U.dist(me.loc, v.loc)
			local walk = d / ms
			if age < U.knob("gank_info_age", 6) and walk < U.knob("gank_walk", 26) and d > 1300 then
				local kc = R.KillRead(ctx, v)
				-- others who may be around the target (not the target itself)
				local others = 0
				if World and World.MaybeNear and ctx.view then
					local ok, list = pcall(World.MaybeNear, ctx, v.loc, 1600)
					if ok then for _, e in ipairs(list) do if e[1] ~= v then others = others + (e[2] or 0) end end end
				end
				local val = kc - U.knob("gank_others_w", 0.25) * others * S.C(ctx, "missingCare") - walk / U.knob("gank_walk_cost", 90) - age * 0.02
				val = val + PL.WinBonus(ctx, v)            -- (prolane PL-WIN) the lane that is winning
				if bv == nil or val > bv then best, bv, bkc = v, val, kc end
			end
		end
	end
	local bar = U.knob("gank_bar", 0.45) - 0.15 * ((ctx.P and ctx.P.aggr or 0.5) - 0.5) - ((ctx.P and ctx.P.bias) or 0)
	if best == nil or bv < bar then return nil, "no target" end
	local with = {}
	for _, a in ipairs(S.allies(ctx)) do
		if a.loc and U.dist(a.loc, best.loc) < 1400 then with[#with + 1] = a.pid end
	end
	local smoke = false
	local needs = R.NeedsSmoke(ctx, best.loc)
	if needs and S.item(ctx, "item_smoke_of_deceit") ~= nil and S.roll(ctx, "smoke" .. tostring(best.pid), S.C(ctx, "smokeUse"), 30) then smoke = true end
	return { target = best, loc = best.loc, with = with, smoke = smoke, kc = bkc, value = bv, pid = best.pid }, "gank"
end
-- The gank's executor: smoke first when planned (the core casts it), walk on the safe path to where the target is,
-- and hand over to the fight once it is in sight and close. Called off when the read turns bad on the way.
function R.GankAct(ctx, intent)
	local d = intent.data
	local t = GameTime()
	local v = d.target
	if not v.alive then return false end
	if d.smoke and not d.smoked then
		local it = S.item(ctx, "item_smoke_of_deceit")
		if it == nil then d.smoked = true
		else
			local r = ctx.act.item("item_smoke_of_deceit", { on = "self", why = "smoke gank" })
			if r == "cast" or r == true then
				d.smoked = true
				local m = S.mem(ctx)
				m.smokes = (m.smokes or 0) + 1
				S.note(ctx, "smoke", "smokes for " .. tostring(v.pid), 5)
			end
			return true
		end
	end
	local loc = v.loc or d.loc
	if v.live and v.unit ~= nil and U.seen(v.unit) and U.dist(ctx.me.loc, v.loc) < U.knob("gank_engage_r", 900) then
		if not d.engaged then
			d.engaged = true
			local m = S.mem(ctx)
			m.ganks = (m.ganks or 0) + 1
			S.note(ctx, "engage", "engages " .. tostring(v.pid), 5)
		end
		return false                                  -- the fight takes it from here (core's fight intent)
	end
	-- on the way: re-read every second; stale or bad, call it off
	if U.every(S.mem(ctx), "gankre", 1.0) then
		local age = v.live and 0 or (t - (v.at or v.lostAt or t))
		if age > U.knob("gank_lost", 8) then S.note(ctx, "calloff", "calls off: lost " .. tostring(v.pid), 5) return false end
		if R.KillRead(ctx, v) < U.knob("gank_abort", 0.28) then S.note(ctx, "calloff", "calls off: read turned", 5) return false end
	end
	ctx.act.safeMove(loc)
	return true
end

-- ------------------------------------------------------------------------------------------------ the team's smoke
-- The team brain called a smoke and this bot holds one: smoke once the members are together.
function R.TeamSmoke(ctx)
	local plan = ctx.W and ctx.W.plan
	if plan == nil or plan.kind ~= "smoke" then return nil end
	if plan.members and not plan.members[ctx.pid] then return nil end
	if S.item(ctx, "item_smoke_of_deceit") == nil then return nil end
	local n = 0
	for _, a in ipairs(ctx.allies or {}) do
		if a.alive and a.loc and U.dist(a.loc, ctx.me.loc) < 900 and (plan.members == nil or plan.members[a.pid]) then n = n + 1 end
	end
	if n < U.knob("smoke_group", 2) then return nil end
	return { ability = "item_smoke_of_deceit", on = "self", why = "team smoke", prio = 0.8 }
end

-- ------------------------------------------------------------------------------------------------ propose
function R.Propose(ctx, out)
	local m = S.mem(ctx)
	V.Observe(ctx)
	local save, ally = S.Save(ctx)
	if save ~= nil then
		out[#out + 1] = S.intent(ctx, "save", U.knob("sup_save_score", 0.93), save.why .. " " .. tostring(ally and ally.pid), S.CastAct, { order = save }, 0.4)
	end
	local dust = S.Dust(ctx)
	if dust ~= nil then out[#out + 1] = S.intent(ctx, "dust", 0.8, dust.why, S.CastAct, { order = dust }, 0.4) end
	local smoke = R.TeamSmoke(ctx)
	if smoke ~= nil then out[#out + 1] = S.intent(ctx, "smoke", 0.78, "team smoke", S.CastAct, { order = smoke }, 0.4) end
	-- (prolane PL-TP) an ally caught far away: TP in
	if U.every(m, "pltp", 0.5) then
		local tp = PL.TpSave(ctx)
		if tp ~= nil then out[#out + 1] = tp end
	end
	PL.Itemize(ctx)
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
	if U.every(m, "dw", 0.5) then
		local d = V.DewardPlan(ctx)
		if d ~= nil then out[#out + 1] = S.intent(ctx, "deward", d.score, "deward " .. d.kind, V.DewardAct, { unit = d.unit, kind = d.kind }, 1.0) end
	end
	-- ganks and rotations
	if U.every(m, "gank", 1.0) then
		local g, why = R.GankPlan(ctx)
		m.lastGank = why
		if g ~= nil then
			local score = U.knob("gank_score", 0.58) + 0.15 * U.clamp(g.value, 0, 1)
			S.StartTask(ctx, "gank", score, string.format("gank %d kc %.2f%s", g.pid, g.kc or 0, g.smoke and " smoke" or ""), R.GankAct, g, 40)
			local k = S.Task(ctx)
			local it = S.TaskIntent(ctx, k)
			it.target, it.loc = g.target, g.loc
			out[#out + 1] = it
			return
		end
	end
	-- (prolane PL-PULLGATE, pull4) the pos 4 pulls our camp by its lane too, when nobody can contest it
	if laning and PL.on("pull4") and U.every(m, "pull", 0.5) then
		local force = PL.SpikeSoon(ctx) ~= nil
		local p, why = nil, "failed lately"
		if not PL.PullBlocked(ctx) then p, why = S.PullPlan(ctx, ctx.lane, { force = force, contestGate = PL.on("pullgate") }) end
		if p ~= nil and PL.CanPull(ctx, p) then
			S.StartTask(ctx, "pull", U.knob("sup_pull_score", 0.6), "pull " .. tostring(p.camp.type) .. (force and " (their spike)" or ""), PL.PullAct, p, 30)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- (prolane PL-SENTRY) a sentry in their big pull camp
	if laning and U.every(m, "senbig", 1.0) then
		local w = PL.SentryBig(ctx)
		if w ~= nil then
			S.StartTask(ctx, "ward", w.score, "sentry their big camp", V.WardAct, w, 35)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- block their pull camp (we lane against their safe lane)
	if laning and U.every(m, "block", 1.0) then
		local b = S.BlockPlan(ctx)
		if b ~= nil then
			S.StartTask(ctx, "block", 0.55, "block camp", S.BlockAct, b, 20)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	if U.every(m, "stack", 1.0) then
		local opts = { rate = laning and U.knob("sup4_stack_lane", 0.6) or U.knob("sup4_stack_mid", 0.8), enemyCamps = (t > 1200) }
		if laning then opts = PL.CycleStackOpts(ctx, opts) end
		local st = S.StackPlan(ctx, opts)
		if st ~= nil and not LT.TaskOk(ctx, st.camp.loc, "stack") then st = nil end
		if st ~= nil then
			local sc = (opts.cycle and U.knob("kl_pl_cycle_stack_score", 0.62)) or U.knob("sup_stack_score", 0.55)
			S.StartTask(ctx, "stack", sc, "stack " .. tostring(st.camp.type) .. (opts.cycle and " (cycle)" or ""), S.StackAct, st, 35)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- (prolane PL-CYCLE) the power rune after the stack
	if U.every(m, "cyrune", 0.5) then
		local r = PL.CycleRune(ctx)
		if r ~= nil then
			S.StartTask(ctx, "rune", U.knob("kl_pl_cycle_rune_score", 0.62), string.format("rune %d:%02d", floor(r.at / 60), r.at % 60),
				PL.RuneAct, { rune = r.rune, at = r.at, runeKind = "power", loc = r.loc }, 25)
			local it = S.TaskIntent(ctx, S.Task(ctx))
			it.loc = r.loc
			out[#out + 1] = it
			return
		end
	end
	if U.every(m, "shrine", 2.0) then
		local sh = S.ShrinePlan(ctx)
		if sh ~= nil and not LT.TaskOk(ctx, sh.loc, "shrine") then sh = nil end
		if sh ~= nil then
			sh.kind = "shrine"
			S.StartTask(ctx, "shrine", 0.52, "shrine of wisdom", S.StandAct, sh, 30)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
		local lo = S.LotusPlan(ctx)
		if lo ~= nil and not LT.TaskOk(ctx, lo.loc, "lotus") then lo = nil end
		if lo ~= nil then
			lo.kind = "lotus"
			S.StartTask(ctx, "lotus", 0.48, "lotus pool", S.StandAct, lo, 20)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- vision help: the pos 4 wards with what it holds (offensive spots come from the objective pull)
	if U.every(m, "ward", 1.5) then
		local w = V.WardPlan(ctx)
		if w ~= nil and not LT.TaskOk(ctx, w.loc, "obs") then w = nil end
		if w ~= nil then
			S.StartTask(ctx, "ward", w.score - 0.04, string.format("ward (%d,%d)%s", floor(w.loc.x), floor(w.loc.y), w.obj and (" " .. w.obj) or ""), V.WardAct, w, 40)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
		local s = V.SentryPlan(ctx)
		if s ~= nil and not LT.TaskOk(ctx, s.loc, "sen") then s = nil end
		if s ~= nil then
			S.StartTask(ctx, "ward", s.score - 0.04, string.format("sentry (%d,%d)", floor(s.loc.x), floor(s.loc.y)), V.WardAct, s, 35)
			out[#out + 1] = S.TaskIntent(ctx, S.Task(ctx))
			return
		end
	end
	-- (late.lua LT-GROUP) from 25:00, or when behind: nothing else to do, stay with the group
	if not laning then
		local g = LT.GroupFollow(ctx)
		if g ~= nil then out[#out + 1] = g end
	end
end

function R.Lane(ctx)
	local plan = S.LanePlan(ctx, S.Partner(ctx))
	-- the offlane support plays the lane harder than the pos 5: it is there to make the enemy carry's life hard
	plan.harass = U.clamp(plan.harass + U.knob("sup4_harass_add", 0.1), 0, 0.95)
	return PL.SupportLane(ctx, plan)
end

function R.FarmRoute(ctx) return S.FarmRoute(ctx) end

function R.Weights(ctx)
	local t = ctx.t or DotaTime()
	local sac = S.C(ctx, "sacrifice")
	return { lane = (t < 600) and 0.9 or 1, farm = 1 - 0.35 * sac, fight = 1, push = 0.9, defend = 1, rune = 1.25, gank = 1.2, roshan = 1,
		base = U.knob("sup_base_w", 0.85) }
end

-- the pos 4 starts fights when its hero has a way in (a stun or an initiation spell, or a Blink)
function R.Initiator(ctx)
	local m = S.mem(ctx)
	if m.init ~= nil and not U.every(m, "initchk", 10) then return m.init end
	local A = S.Abilities()
	local yes = S.item(ctx, "item_blink") ~= nil
	if not yes and A ~= nil then
		for i = 0, 5 do
			local okA, ab = pcall(ctx.bot.GetAbilityInSlot, ctx.bot, i)
			if okA and ab ~= nil then
				local sp = A[ab:GetName()]
				if sp and sp.tags then
					for _, tg in ipairs(sp.tags) do if tg == "init" or tg == "stun" then yes = true end end
				end
			end
		end
	end
	m.init = yes
	return yes
end

function R.Stance(ctx, F) return S.Stance(ctx, F, R.Initiator(ctx)) end

function R.Shopping(ctx) return S.Shopping(ctx) end

return R
