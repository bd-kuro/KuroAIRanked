-- KuroLadder engine: the team brain (INTERFACES.md 7.3). Once a team tick the team's picture is built (state.lua) and
-- the team's caller (coord.lua) works out the objective, Roshan, a close-out, the plan; on each engine bot's decision
-- tick its share of that comes back as intents (src = "team"), with gates on what the rest of its intents are worth
-- (Weigh: brain.lua multiplies and caps by it). The person's orders come first, at every rating.
--   Order of precedence (higher wins; a gate caps what is below it):
--     6 the person's order        5 Roshan being killed       4 a close-out after picks (and the base)
--     3 a Roshan call             2 a defence, a siege          1 a push or tempo plan, a pick-off, a fight call
--     0 everything else (the core's own and the role's intents)
-- What used to live in kuro/skill.lua, kuro/gank.lua and kuro/support.lua for the old base is here on the core's
-- blackboard and fight read; every rule keeps its knob names and its trace lines (KLO KLP KLR KLH KLC KLG KLA KLU).
local U = require(GetScriptDirectory() .. "/kl/util")
local World = require(GetScriptDirectory() .. "/kl/world")
local St = require(GetScriptDirectory() .. "/kl/team/state")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local Obj = require(GetScriptDirectory() .. "/kl/team/objective")
local Rosh = require(GetScriptDirectory() .. "/kl/team/roshan")
local Plans = require(GetScriptDirectory() .. "/kl/team/plans")
local Gank = require(GetScriptDirectory() .. "/kl/team/gank")
local Fights = require(GetScriptDirectory() .. "/kl/team/fights")
local Orders = require(GetScriptDirectory() .. "/kl/team/orders")
local Buyback = require(GetScriptDirectory() .. "/kl/team/buyback")
local Map = require(GetScriptDirectory() .. "/kl/team/map")
local Lanes = require(GetScriptDirectory() .. "/kl/team/lanes")
local T = {}
local max, min = math.max, math.min
local knob, slope = U.knob, Coord.slope

T.VERSION = "team-1"
-- the old base's modes this brain answers for an engine bot (brain.lua does not offer them as "base" intents)
T.Owns = { push_top = true, push_mid = true, push_bot = true, defend_top = true, defend_mid = true, defend_bot = true, roshan = true }
T.Modules = { State = St, Coord = Coord, Objective = Obj, Roshan = Rosh, Plans = Plans, Gank = Gank, Fights = Fights, Orders = Orders,
	Buyback = Buyback, Map = Map, Lanes = Lanes }

local cur = { S = nil }
function T.State() return cur.S end
function T.Reset()
	cur = { S = nil }
	St.Reset()
	Coord.Reset()
	Orders.Reset()
end

local PUSH_LANE, DEF_LANE = nil, nil
local function laneOfMode(k)
	if PUSH_LANE == nil then
		PUSH_LANE = { push_top = LANE_TOP, push_mid = LANE_MID, push_bot = LANE_BOT }
		DEF_LANE = { defend_top = LANE_TOP, defend_mid = LANE_MID, defend_bot = LANE_BOT }
	end
	if PUSH_LANE[k] then return "push", PUSH_LANE[k] end
	if DEF_LANE[k] then return "defend", DEF_LANE[k] end
	return k, nil
end

-- ------------------------------------------------------------------------------------------------ team tick
function T.Update(W)
	local team = GetTeam()
	local caller = Coord.Caller(team)
	local S = St.Build(W, caller)
	cur.S = S
	Rosh.Update(S)
	Gank.NoteSmokes(S)
	local gk = Gank.Check(S)
	Fights.Update(S)
	S.obj = Obj.Objective(S, Rosh.Rec(team))
	S.close, S.closeLead = Obj.Closing(S)
	local rr = Rosh.Rec(team)
	if gk ~= nil and (S.close ~= nil or rr.latch ~= nil) then
		Gank.Finish(S, S.close and "closing" or "roshan")
		gk = nil
	end
	if caller ~= nil then
		S.plan = Plans.Think(S, gk)
	else
		S.plan = Plans.Get(S)
	end
	if gk ~= nil and S.plan ~= nil and S.plan.goal == "siege" then Gank.Finish(S, "grouping") end
	S.gank = Gank.Rec(team).gank
end

function T.Plan()
	local S = cur.S
	if S == nil then return nil end
	local p = S.plan
	if S.close ~= nil then
		return { kind = "closeout", lane = S.close, loc = S.frontLoc[S.close], since = (St.Mem(S.team).close.start or {}).at or S.t,
			members = nil, why = "they are down " .. (5 - S.theirs) }
	end
	return p
end

-- ------------------------------------------------------------------------------------------------ executors
local function roshanAct(ctx, it)
	local pit = it.loc
	for _, c in ipairs(ctx.creeps.neutral or {}) do
		if U.valid(c) and string.find(c:GetUnitName(), "roshan", 1, true) then
			return ctx.act.attack(c, { kind = "farm" })
		end
	end
	if pit ~= nil then return ctx.act.safeMove(pit) end
	return false
end
local function buildingAct(target)
	return function(ctx, it)
		if not U.valid(target) then return false end
		if ctx.act.spells() then return true end
		if U.dist(ctx.me.loc, target:GetLocation()) > ctx.me.range + U.hull(target) + 250 then return ctx.act.safeMove(target:GetLocation()) end
		return ctx.act.attack(target, { kind = "push" })
	end
end

-- ------------------------------------------------------------------------------------------------ this bot's share
local EXCEPT_ALWAYS = { fight = true, retreat = true, heal = true }
local EXCEPT_BACK = { fight = true, retreat = true, heal = true, ward = true, defend = true }

function T.Assign(ctx, out)
	local S = cur.S
	if S == nil then return end
	local bot, t = ctx.bot, S.t
	local m = ctx.mem
	m.team = m.team or {}
	local tm = m.team
	tm.deadSince = nil
	local gates = {}
	tm.gates = gates
	local a = S.byPid[ctx.pid]
	if a == nil then return end
	a.loc, a.hpPct, a.alive = ctx.me.loc, ctx.me.hpPct, true
	local s = Coord.Skill(bot)
	local per = Coord.Persona(bot)
	-- A bot in a fight (an enemy it sees is on it, or its read says take it) fights: the team's walks to a building
	-- or to Roshan do not pull it out of one (the core's fight and retreat intents decide). The person's orders still do.
	local F = ctx.fight
	local busy = false
	if F ~= nil and (F.seen or 0) > 0 then
		busy = F.shouldFight or (F.threatToMe or 0) > 0
		if not busy and F.target ~= nil and F.target.loc ~= nil then busy = U.dist(F.target.loc, ctx.me.loc) < knob("team_fight_near", 900) end
	end
	tm.inFight = busy
	local function add(it, level)
		if busy and (level or 1) < 6 and it.kind ~= "retreat" and it.kind ~= "fight" and it.kind ~= "gank" then return it end
		it.src = "team"
		it.level = level or 1
		out[#out + 1] = it
		return it
	end
	local function gate(level, cap, except, above) gates[#gates + 1] = { level = level, cap = cap, except = except or EXCEPT_ALWAYS, above = above or 0.95 } end
	local hp = ctx.me.hpPct
	-- 6. the person's order (orders.lua): a call with a weight, not an override. Its intent (kl_order_want 0.7) beats
	-- the lane, farming and the team's own plans (all capped at kl_order_other while it runs), but not a retreat, a
	-- heal or a fight: those are never capped, and score above it when they matter (a core retreat is 0.74 and up, a
	-- fight it can win 0.6 to 0.88). A bot in a fight answers with kl_order_busy_want, so the fight comes first; one
	-- under kl_order_hp health does not answer. A ping speaks only to the bots near it (orders.lua M.Near).
	local o = Orders.Current(bot)
	if o ~= nil and o.kind == "roshan" and cur.orderRosh ~= o.at then
		cur.orderRosh = o.at
		local secs = max(10, (o.till or t + 30) - t)
		Rosh.HumanCall(S, secs)
		local p = Plans.Make(S, "roshan", nil, secs + knob("rosh_max", 100) + 10, "the person called it")
		p.loc = Rosh.Pit(S)
		if o.who == nil then
			p.all = true
		else
			p.members = {}
			for _, al in ipairs(S.allies) do if al.isBot then p.members[al.pid] = { on = o.who[al.pid] == true, at = t } end end
		end
		S.plan = p
	end
	-- a bot the order speaks to that cannot obey says so once, briefly (so the person does not read it as ignored)
	if o ~= nil and Orders.For(o, ctx.pid) and (hp <= knob("kl_order_hp", 0.4) or busy) then Orders.Cant(bot, o, busy and "fighting" or "can't, low hp") end
	if o ~= nil and Orders.For(o, ctx.pid) and hp > knob("kl_order_hp", 0.4) then
		local want = busy and knob("kl_order_busy_want", 0.5) or knob("kl_order_want", 0.7)
		local cap = knob("kl_order_other", 0.45)
		local lname = St.LANE_NAME[o.lane or 0] or "base"
		if o.kind == "push" and o.lane ~= nil then
			add({ kind = "push", lane = o.lane, loc = o.loc, score = want, ttl = 1.5, order = true, why = "order: push " .. lname }, 6)
			gate(6, cap)
		elseif o.kind == "defend" then
			add({ kind = "defend", lane = o.lane, loc = o.loc, score = want, ttl = 1.5, order = true, why = "order: defend " .. lname }, 6)
			gate(6, cap)
		elseif o.kind == "roshan" then
			add({ kind = "custom", score = want, ttl = 1.5, loc = Rosh.Pit(S), act = roshanAct, order = true, why = "order: roshan", modeKind = "roam" }, 6)
			gate(6, cap)
		elseif o.kind == "group" then
			local h = S.human
			if h ~= nil and h:IsAlive() then
				add({ kind = "follow", target = h, data = { dist = knob("kl_order_group_dist", 600) }, score = want, ttl = 1.5, order = true,
					why = "order: group" }, 6)
				gate(6, cap)
			end
		elseif o.kind == "back" then
			-- (chat: home; a caution ping: away from the pinged spot, toward our base)
			local far = S.ourAncientLoc ~= nil and U.dist(ctx.me.loc, S.ourAncientLoc) > knob("order_back_dist", 4500)
			local near = o.loc ~= nil and U.dist(ctx.me.loc, o.loc) < knob("kl_order_ping_near", 4000)
			if S.ourAncientLoc ~= nil and (o.src == "ping" and near or o.src ~= "ping" and far) then
				add({ kind = "retreat", score = max(want, knob("kl_order_back_want", 0.72)), ttl = 1.5, order = true,
					loc = U.toward(S.ourAncientLoc, ctx.me.loc, 1500), why = "order: back" }, 6)
			end
			gate(6, cap, EXCEPT_BACK)
		end
	end
	-- 5. Roshan being killed: stay (only the one he is hitting steps out when low, a support sooner)
	local rr = Rosh.Rec(S.team)
	if rr.latch ~= nil and rr.loc ~= nil and U.dist(ctx.me.loc, rr.loc) < knob("rosh_pit", 1300) + 1500 then
		if Rosh.StepOut(a) then
			add({ kind = "retreat", score = knob("rosh_step_want", 0.7), ttl = 1, loc = U.toward(rr.loc, ctx.base or rr.loc, 900), why = "roshan: step out" }, 5)
		elseif hp > knob("rosh_tank_hp", 0.4) then
			add({ kind = "custom", score = knob("rosh_latch_want", 0.95), ttl = 1, loc = rr.loc, act = roshanAct, why = "roshan: kill him", modeKind = "roam" }, 5)
			gate(5, knob("rosh_other", 0.3), nil, 0.99)
		end
	end
	-- 4. close-out after picks
	if S.close ~= nil and hp > knob("close_hp", 0.35) and Obj.CloseMember(S, a, S.close) then
		local lane = S.close
		local target = Obj.EndTarget(S, a)
		if target ~= nil then
			add({ kind = "custom", score = knob("close_want", 0.93), ttl = 1.5, lane = lane, loc = target:GetLocation(), act = buildingAct(target),
				why = "close: the end", modeKind = "push_" .. (St.LANE_NAME[lane] or "mid") }, 4)
		else
			add({ kind = "push", lane = lane, score = knob("close_want", 0.93), ttl = 1.5, why = "close " .. (St.LANE_NAME[lane] or "?") .. ": " .. (5 - S.theirs) .. " down" }, 4)
		end
		if Obj.CloseTP(S, a, ctx, lane) then
			add({ kind = "tp", score = knob("close_want", 0.93) + 0.01, ttl = 4, loc = S.frontLoc[lane], why = "close: teleport" }, 4)
		end
		gate(4, knob("close_other", 0.15))
	end
	local p = S.plan
	local member = p ~= nil and Coord.Joins(bot, p) and (p.all or Coord.Heard(bot, "plan" .. p.id, p.made) or (p.members[ctx.pid] and p.members[ctx.pid].at == p.made))
	-- 3. a Roshan call: healthy followers go, whatever they see from where they stand
	-- (while he is being killed the ones far from the pit who follow the call still come: nobody healthy leaves)
	local farFromLatch = rr.latch ~= nil and (rr.loc == nil or U.dist(ctx.me.loc, rr.loc) >= knob("rosh_pit", 1300) + 1500)
	if p ~= nil and p.goal == "roshan" and (rr.latch == nil or farFromLatch) and S.close == nil and member and Rosh.Answers(a) then
		local want = max(slope("roshan", 0.4, 0.84, s), knob("rosh_call_want", 0.78), knob("rosh_called_want", 0.86))
		add({ kind = "custom", score = want, ttl = 1.5, loc = Rosh.Pit(S), act = roshanAct, why = "roshan: called", modeKind = "roam" }, 3)
		gate(3, knob("rosh_call_other", 0.6), nil, 0.9)
	end
	-- 2. a defence / a siege
	if p ~= nil and (p.goal == "defend" or p.goal == "base") and member and hp > knob("gank_leave_hp", 0.35) then
		local want = p.goal == "base" and knob("def_base_want", 0.9) or slope("def", 0.78, 0.86, s)
		add({ kind = "defend", lane = p.lane, loc = p.loc, score = want, ttl = 1.5, why = (p.goal == "base" and "defend the base" or "defend " .. (St.LANE_NAME[p.lane] or "?")) }, p.goal == "base" and 4 or 2)
	end
	if p ~= nil and p.goal == "siege" and member and hp > knob("close_hp", 0.35) then
		local gw = knob("group_want", 0.84)
		if knob("aegis_push", 1) == 1 and S.aegis then gw = max(gw, knob("aegis_want", 0.88)) end
		local target = Obj.EndTarget(S, a)
		if target ~= nil then
			add({ kind = "custom", score = gw, ttl = 1.5, lane = p.lane, loc = target:GetLocation(), act = buildingAct(target), why = "group: the end",
				modeKind = "push_" .. (St.LANE_NAME[p.lane] or "mid") }, 2)
		else
			add({ kind = "push", lane = p.lane, score = gw, ttl = 1.5, why = "group " .. (St.LANE_NAME[p.lane] or "?") }, 2)
		end
		gate(2, knob("group_other", 0.4), nil, 0.9)
	end
	-- 1. a tower together (after a pick, or tempo)
	if p ~= nil and (p.goal == "push" or p.goal == "tempo") and member and hp > 0.5 and S.close == nil then
		local want = slope("objective", 0.76, 0.86, s)
		local late = knob("late_lo", 29) + (knob("late_hi", 26) - knob("late_lo", 29)) * s
		if t / 60 > late then want = max(want, knob("late_want", 0.8)) end
		if S.aegis and knob("aegis_push", 1) == 1 then want = max(want, knob("aegis_want", 0.88)) end
		-- before the mid game is over the carry and the mid stay on their farm unless the lane is close by or the lead is
		-- big (real teams have four or more together 7% of the time in minutes 10-20)
		local far = U.dist(ctx.me.loc, S.frontLoc[p.lane]) > knob("objective_core_range", 3500)
		if not (t / 60 < knob("objective_core_until", 20) and S.mine - S.theirs < knob("objective_core_lead", 3) and not S.aegis
			and ctx.pos <= knob("objective_core_pos", 2) and far) then
			add({ kind = "push", lane = p.lane, score = want, ttl = 1.5, why = p.goal .. " " .. (St.LANE_NAME[p.lane] or "?") .. ": " .. (p.why or "") }, 1)
		end
	end
	-- pick-offs and smokes: this bot may spot one (once a second for the team), or be in one
	local g = Gank.Rec(S.team)
	if g.gank == nil and S.close == nil and rr.latch == nil and rr.call == nil and (p == nil or p.goal == "push" or p.goal == "tempo")
	and (g.nextScan == nil or t >= g.nextScan or t < g.nextScan - 5) then
		g.nextScan = t + knob("gank_scan", 1)
		local gk = Gank.Scan(ctx, S, p and (p.goal ~= "push" and p.goal ~= "tempo") and p or nil)
		if gk ~= nil then
			S.gank = gk
			if Plans.Get(S) == nil or Plans.Get(S).goal == "push" or Plans.Get(S).goal == "tempo" then
				local pl = Plans.Make(S, gk.smoke and "smoke" or "gank", nil, (gk.till - t) + 5, gk.smoke and "smoke" or "one alone")
				pl.members, pl.loc = gk.plan.members, gk.loc
				S.plan = pl
			end
		end
	end
	if g.gank ~= nil then
		local it = Gank.Intent(ctx, S, g.gank)
		if it ~= nil then add(it, 1) end
	end
	-- fights: tell the team about this one, or go to the one called
	pcall(Fights.Post, ctx, S)
	local fj = Fights.Join(ctx, S)
	if fj ~= nil then add(fj, 1) end
	-- off their high ground when the team has no right to be on it (the lead has run out, the defenders are about to
	-- be back): a team that stays is the team that loses three heroes there. A bot in an "over" misread stays.
	local mis = Coord.Misread(bot)
	if knob("highground", 1) == 1 and knob("hg_leave", 1) == 1 and t > 60 * knob("hg_from", 12) and S.ancientLoc ~= nil
	and U.dist(ctx.me.loc, S.ancientLoc) < knob("hg_zone", 4400) and Obj.HGLatch(S) == nil and S.close == nil and mis ~= "over"
	and (o == nil or o.kind ~= "push") then
		if not Obj.MayBeUp(S, s) then
			add({ kind = "retreat", score = knob("hg_leave_want", 0.85), ttl = 1.5, loc = U.toward(S.ancientLoc, ctx.me.loc, knob("hg_zone", 4400) + 600), why = "off their high ground" }, 2)
		end
	end
	-- towers by one or two, split pushes (not while a plan, a call or the close-out has the bot)
	if S.close == nil and not (p ~= nil and member) then
		local lane, tw = Obj.FreeTower(S, a, ctx)
		if lane ~= nil then
			add({ kind = "push", lane = lane, loc = tw:GetLocation(), score = knob("free_want", 0.76), ttl = 1.5, why = "free tower " .. (St.LANE_NAME[lane] or "?") }, 0)
		end
		local sl = Obj.Split(S, a, s, ctx)
		if sl ~= nil and not Obj.HoldOffHG(S, sl, s, mis) then
			add({ kind = "push", lane = sl, score = slope("split", 0.5, 0.72, s), ttl = 2, why = "split " .. (St.LANE_NAME[sl] or "?") }, 0)
		end
	end
	-- the map
	local mm = Map.Missing(ctx, S)
	if mm ~= nil and S.close == nil and rr.latch == nil and not (p ~= nil and member and (p.goal == "siege" or p.goal == "roshan" or p.goal == "base")) then add(mm, 0) end
	if ctx.pos >= 4 and (tm.wardLook == nil or t - tm.wardLook >= 3 or t < tm.wardLook) then
		tm.wardLook = t
		tm.ward = Map.Ward(ctx, S)
	end
	if tm.ward ~= nil and t - tm.wardLook < 3 then add(tm.ward, 0) end
	-- gates on pushes and chases (Weigh reads these)
	tm.outnumbered = knob("hold_outnumbered", 1) == 1 and t > 60 * knob("hold_from", 15) and S.mine < S.theirs and not S.aegis
	tm.hgHold = {}
	for _, l in ipairs(St.LANES) do tm.hgHold[l] = Obj.HoldOffHG(S, l, s, mis) end
	tm.objLane = (S.obj ~= nil and (S.obj.kind == "tower" or S.obj.kind == "highground")) and S.obj.lane or nil
	tm.focus = Obj.Focus(s, per)
end

-- ------------------------------------------------------------------------------------------------ gates
-- What an intent is worth after the team's gates: a multiplier and a cap (brain.lua: s = min(s * mult, cap)).
function T.Weigh(ctx, it)
	local tm = ctx.mem.team
	if tm == nil or tm.gates == nil then return 1, nil end
	local level = it.level or 0
	local kind, lane = it.kind, it.lane
	if kind == "base" and it.data ~= nil and type(it.data.kind) == "string" then kind, lane = laneOfMode(it.data.kind) end
	if kind == "custom" and it.modeKind ~= nil and it.modeKind:sub(1, 5) == "push_" then kind = "push" end
	local mult, cap = 1, nil
	local sc = it.score or 0
	for _, g in ipairs(tm.gates) do
		if level < g.level and not g.except[kind] and sc < g.above then cap = min(cap or 1, g.cap) end
	end
	if kind == "push" and level < 2 and sc < 0.9 then
		if tm.outnumbered then cap = min(cap or 1, knob("hold_cap", 0.15)) end     -- (W1: no pushing while outnumbered)
		if lane ~= nil and tm.hgHold and tm.hgHold[lane] then cap = min(cap or 1, knob("hg_cap", 0.25)) end
		if tm.objLane ~= nil and lane ~= nil and lane ~= tm.objLane then mult = mult * (1 - knob("obj_push_cut", 0.5) * (tm.focus or 0)) end
	end
	-- a chase into the fog counts for less the more the bot weighs the objective
	if kind == "fight" and level == 0 and sc < 0.9 and type(it.target) == "table" and it.target.enemy and not it.target.live then
		mult = mult * (1 - (tm.focus or 0))
	end
	return mult, cap
end

-- ------------------------------------------------------------------------------------------------ the rest of 7.3
function T.Stance(ctx, F) return Fights.Stance(ctx, F, cur.S) end
function T.Buyback(ctx)
	local bot = ctx and (ctx.bot or ctx) or nil
	if bot == nil or cur.S == nil then return false end
	local ok, v = pcall(Buyback.Want, bot, cur.S)
	return ok and v == true
end
function T.BuybackReserve(ctx)
	local bot = ctx and (ctx.bot or ctx) or nil
	if bot == nil or cur.S == nil then return 0 end
	local ok, v = pcall(Buyback.Reserve, bot, cur.S)
	return (ok and type(v) == "number") and v or 0
end
function T.Order(pid, text) return Orders.HumanChat(text) end
function T.Lane(ctx) return Lanes.Of(ctx.pos, ctx.team) end
-- may this bot buy a Smoke of Deceit now (its team will use one soon)?
function T.SmokeBuy(bot)
	if cur.S == nil then return true end
	if DotaTime() < 0 then return Coord.Skill(bot) >= knob("smoke_pre_from", 0.4) end
	return Gank.SmokeDue(cur.S, knob("smoke_buy_ahead", 90))
end

return T
