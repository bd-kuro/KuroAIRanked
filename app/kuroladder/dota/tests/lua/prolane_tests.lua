-- Tests for the lane-phase rules from the pro notes (kl/roles/prolane.lua and where pos1..pos5 call it). One or more
-- per rule id in prolane.lua's header; each also checks its kl_pl_* knob turns it off. test_prolane.py runs every
-- one on LuaJIT 2.1 and Lua 5.1, in the core roles' test world (roles_env.lua).
local E = require("roles_env")
local V = E.V
local K = E.K
local check = E.check

-- the map pieces these rules read that roles_env leaves out: lane paths, towers, unit lists of neutrals
local LANES = {
	[1] = { V(-6600, -4200, 0), V(-6300, 5900, 0), V(4200, 6200, 0) },
	[2] = { V(-4500, -4100, 0), V(4200, 3700, 0) },
	[3] = { V(-4200, -6600, 0), V(6200, -6300, 0), V(6400, 4100, 0) },
}
rawset(_G, "GetLocationAlongLane", function(lane, a)
	local pts = LANES[lane]
	local seg, total = {}, 0
	for i = 1, #pts - 1 do seg[i] = E.dist(pts[i], pts[i + 1]) total = total + seg[i] end
	local want = a * total
	for i = 1, #pts - 1 do
		if want <= seg[i] or i == #pts - 1 then
			local f = math.min(1, want / seg[i])
			return V(pts[i].x + (pts[i + 1].x - pts[i].x) * f, pts[i].y + (pts[i + 1].y - pts[i].y) * f, 0)
		end
		want = want - seg[i]
	end
end)
rawset(_G, "TOWER_TOP_1", 0) rawset(_G, "TOWER_MID_1", 3) rawset(_G, "TOWER_BOT_1", 6)
local TOWERS = {}
rawset(_G, "GetTower", function(team, id) return TOWERS[team .. ":" .. id] end)
rawset(_G, "GetItemStockCount", function() return 2 end)

local CC = require("bots/kl/roles/cores")
local S = require("bots/kl/roles/support")
local PL = require("bots/kl/roles/prolane")
local P1 = require("bots/kl/roles/pos1")
local P2 = require("bots/kl/roles/pos2")
local P3 = require("bots/kl/roles/pos3")
local P4 = require("bots/kl/roles/pos4")
local P5 = require("bots/kl/roles/pos5")
local T = {}

local function reset(o)
	E.reset(o)
	S.Reset()
	for k in pairs(TOWERS) do TOWERS[k] = nil end
end
local function setTime(ctx, t) E.T.time = t ctx.t = t end
local function fakeAct(ctx)
	local log = {}
	ctx.act = {
		move = function(loc) log[#log + 1] = { "move", loc } return true end,
		safeMove = function(loc) log[#log + 1] = { "safeMove", loc } return true end,
		attack = function(u) log[#log + 1] = { "attack", u } ctx.acted = "attack" return true end,
		cast = function(o) log[#log + 1] = { "cast", o } return "cast" end,
		item = function(n, o) log[#log + 1] = { "item", n, o } return "cast" end,
		spells = function() return false end,
	}
	return log
end
-- our own abilities: list of { name, level, ready }
local function abilities(ctx, list)
	ctx.bot.GetAbilityInSlot = function(self, i)
		local a = list[i + 1]
		if a == nil then return nil end
		return { GetName = function() return a[1] end, GetLevel = function() return a[2] or 1 end,
			IsFullyCastable = function() return a[3] ~= false end }
	end
end
-- share of `n` bots (pid 400+i) at `skill` for which f(ctx) is true
local function share(n, skill, make, f)
	local k = 0
	for i = 1, n do
		local ctx = make(skill, 400 + i)
		if f(ctx) then k = k + 1 end
	end
	return k
end
local function knobOff(name) E.C.KuroKnobs["kl_pl_" .. name] = 0 end
local function knobOn(name) E.C.KuroKnobs["kl_pl_" .. name] = nil end

-- ================================================================================================ rating
T["PL-RATING does: reliably at the top, sometimes at the bottom; late: 0 at the top"] = function()
	local function make(skill, pid)
		reset({ time = 300 })
		return E.ctx({ pos = 1, skill = skill, pid = pid })
	end
	local hi = share(60, 1.0, make, function(c) return PL.does(c, "x", 0.2, 0.95, 10) end)
	local lo = share(60, 0.3, make, function(c) return PL.does(c, "x", 0.2, 0.95, 10) end)
	check(hi >= 50, "top does it: " .. hi)
	check(lo <= 25 and lo >= 3, "bottom sometimes: " .. lo)
	local top = make(nil, 1)
	check(PL.late(top, "k", 5) == 0, "perfect is on time")
	local low = make(0.3, 2)
	check(PL.late(low, "k", 5) > 1, "low is late: " .. PL.late(low, "k", 5))
	check(PL.nerve(make(0.3, 3)) == 0 and PL.nerve(make(1.0, 4)) == 1, "nerve ends")
end
T["PL-RATING kl_prolane 0 turns every rule off"] = function()
	reset({ time = 300 })
	E.C.KuroKnobs.kl_prolane = 0
	check(not PL.on("bigblock") and not PL.on("items"), "all off")
	E.C.KuroKnobs.kl_prolane = nil
	check(PL.on("bigblock"), "on by default")
end

-- ================================================================================================ carry
local BIG = V(3800, -5400, 0)        -- their large camp by our (Radiant) safe lane
local SMALL = V(3100, -5300, 0)      -- our small pull camp
local function carry(o)
	o = o or {}
	reset({ time = o.time or 115, knobs = o.knobs })
	if o.big ~= false then E.camp(3, "large", BIG, 1) end
	if o.small ~= false then E.camp(2, "small", SMALL, 2) end
	-- the small camp's creeps are up (a camp seen empty is not pulled)
	E.T.lists[K.UNIT_LIST_NEUTRAL_CREEPS] = { E.unit({ loc = V(3120, -5300, 0), team = 4 }) }
	E.T.fronts[K.LANE_BOT] = { loc = V(3300, -6300, 0), amount = o.front or 0.5 }
	local ctx = E.ctx({ pos = 1, loc = o.loc or V(3200, -6000, 0), level = o.level or 3, skill = o.skill, pid = o.pid, name = o.name, hpPct = o.hpPct })
	return ctx
end

T["PL-BIGBLOCK the carry blocks their big camp at the minute; not with our sentry there, not a push hero"] = function()
	local ctx = carry()
	local it = PL.BigBlock(ctx)
	check(it ~= nil and it.lanePlay and it.why:find("big camp", 1, true), "blocks")
	check(E.dist(it.loc, BIG) < 1, "at the camp")
	local log = fakeAct(ctx)
	check(it.act(ctx, it) == true and log[1][1] == "move" and E.dist(log[1][2], BIG) < 1, "walks into the box")
	-- a sentry of ours in it: nothing to do
	local c2 = carry()
	S.team(c2).placed = { { loc = V(3850, -5420, 0), kind = "sen", at = GameTime() - 30 } }
	check(PL.BigBlock(c2) == nil, "our sentry blocks it")
	check(PL.BigBlock(carry({ name = "npc_dota_hero_alchemist" })) == nil, "a push hero leaves it")
	check(PL.BigBlock(carry({ time = 100 })) == nil, "not at x:40")
	local c3 = carry()
	knobOff("bigblock")
	check(PL.BigBlock(c3) == nil, "knob off")
end
T["PL-BIGBLOCK a low-rated carry blocks it less often"] = function()
	local function make(skill, pid) return carry({ skill = skill, pid = pid }) end
	local hi = share(40, 1.0, make, function(c) return PL.BigBlock(c) ~= nil end)
	local lo = share(40, 0.3, make, function(c) return PL.BigBlock(c) ~= nil end)
	check(hi >= 28, "top: " .. hi)
	check(lo < hi - 15, "low less often: " .. lo .. " vs " .. hi)
end
T["PL-CARRYPULL the support away: the carry pulls our small camp at x:15"] = function()
	local ctx = carry({ time = 128, front = 0.6, big = false, loc = V(3300, -6100, 0) })
	E.ally(ctx, { pos = 5, loc = V(-3000, 3000, 0) })
	local it = PL.CarryPull(ctx)
	check(it ~= nil and it.kind == "pull" and it.lanePlay, "pulls")
	check(PL.CarryPull(ctx).data == it.data, "the same pull next tick")
	check(math.abs(it.data.hitAt - 135) < 0.01, "at 2:15, got " .. tostring(it.data.hitAt))
	-- the support right there: its job
	local c2 = carry({ time = 128, front = 0.6, big = false, loc = V(3300, -6100, 0) })
	E.ally(c2, { pos = 5, loc = V(3400, -6200, 0) })
	check(PL.CarryPull(c2) == nil, "support in lane")
	-- their big camp up and usable: the pull would only lose the lane to it
	local c3 = carry({ time = 128, front = 0.6, loc = V(3300, -6100, 0) })
	E.T.lists[K.UNIT_LIST_NEUTRAL_CREEPS] = { E.unit({ loc = V(3820, -5400, 0), team = 4 }), E.unit({ loc = V(3120, -5300, 0), team = 4 }) }
	check(PL.CarryPull(c3) == nil, "their big camp alive")
	-- wave already at our tower
	check(PL.CarryPull(carry({ time = 128, front = 0.3, big = false, loc = V(3300, -6100, 0) })) == nil, "wave home")
	local c4 = carry({ time = 128, front = 0.6, big = false, loc = V(3300, -6100, 0) })
	knobOff("carrypull")
	check(PL.CarryPull(c4) == nil, "knob off")
end
T["PL-LVL6 a few creeps from 6 with the rune coming: every last hit, in the wave"] = function()
	local ctx = carry({ time = 340, level = 5 })
	ctx.me.level = 5
	ctx.bot.GetXPNeededToLevel = function() return 90 end
	local plan = P1.Lane(ctx)
	check(plan.six and plan.lastHitForce and plan.standOff <= 0, "takes them")
	check(E.noted("GetXPNeededToLevel = 90"), "the API's answer is noted once")
	local c2 = carry({ time = 340, level = 5 })
	c2.me.level = 5
	c2.bot.GetXPNeededToLevel = function() return 400 end
	check(not P1.Lane(c2).six, "not yet near")
	local c3 = carry({ time = 340, level = 5 })
	c3.me.level = 5
	c3.bot.GetXPNeededToLevel = function() return 90 end
	knobOff("lvl6")
	check(not P1.Lane(c3).six, "knob off")
end
local function runeCarry(o)
	local ctx = carry({ time = o.time or 352, level = 6, loc = V(2500, -3000, 0), skill = o.skill, pid = o.pid })
	ctx.me.level = 6
	E.T.runes[K.RUNE_POWERUP_1] = V(-1600, 1100, 0)
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	return ctx
end
T["PL-RUNE6 level 6: the power rune when their mid is seen far from it; not when he is near or unseen"] = function()
	local ctx = runeCarry({})
	local mid = E.enemy(ctx, { loc = V(3000, 3000, 0), level = 6 })
	mid.pos = 2
	local it = PL.Rune6(ctx)
	check(it ~= nil and it.kind == "rune" and it.lanePlay and E.dist(it.loc, V(1200, -1300, 0)) < 1, "goes to the near spot")
	check(P1.Weights(ctx).rune == 1, "the rune weight at 6")
	local c2 = runeCarry({})
	local m2 = E.enemy(c2, { loc = V(500, -800, 0), level = 6 })
	m2.pos = 2
	check(PL.Rune6(c2) == nil, "their mid is closer")
	local c3 = runeCarry({})
	local m3 = E.enemy(c3, { loc = V(3000, 3000, 0), level = 6, live = false, lostAgo = 30 })
	m3.pos = 2
	check(PL.Rune6(c3) == nil, "their mid unseen")
	local c4 = runeCarry({ time = 330 })
	local m4 = E.enemy(c4, { loc = V(3000, 3000, 0), level = 6 })
	m4.pos = 2
	check(PL.Rune6(c4) == nil, "too early")
	local c5 = runeCarry({})
	local m5 = E.enemy(c5, { loc = V(3000, 3000, 0), level = 6 })
	m5.pos = 2
	knobOff("rune6")
	check(PL.Rune6(c5) == nil, "knob off")
end
T["PL-WEAK a lost lane before the spike: freeze under our tower, no trades, no fights; over at 6"] = function()
	local ctx = carry({ time = 240, level = 4 })
	CC.mem(ctx).lane.pressure = 30
	local plan = P1.Lane(ctx)
	check(plan.weak and plan.equilibrium == "freeze" and plan.harass == 0 and plan.standOff >= math.min(120, CC.MaxStandOff(ctx)), "farm under the tower")
	check(P1.Weights(ctx).fight <= 0.6, "no fights")
	-- level 6: the spike
	ctx.me.level = 6
	ctx.bot._level = 6
	local p2 = P1.Lane(ctx)
	check(not p2.weak, "spike: over")
	local c2 = carry({ time = 240, level = 4 })
	CC.mem(c2).lane.pressure = 30
	knobOff("weak")
	check(not P1.Lane(c2).weak, "knob off")
end

-- ================================================================================================ supports
local function sup(o)
	o = o or {}
	reset({ time = o.time or 128, knobs = o.knobs })
	if o.big ~= false then E.camp(3, "large", BIG, 1) end
	E.camp(2, "small", SMALL, 2)
	E.T.lists[K.UNIT_LIST_NEUTRAL_CREEPS] = { E.unit({ loc = V(3120, -5300, 0), team = 4 }) }
	E.T.fronts[K.LANE_BOT] = { loc = V(3300, -6300, 0), amount = o.front or 0.6 }
	local ctx = E.ctx({ pos = o.pos or 5, lane = K.LANE_BOT, loc = o.loc or V(3300, -6150, 0), level = o.level or 3, skill = o.skill, pid = o.pid,
		items = o.items, melee = false, hpPct = o.hpPct })
	ctx.me.armor = 2
	return ctx
end
T["PL-EDGE stronger than their support: harass hard; weaker: hang back"] = function()
	local ctx = sup({ level = 4 })
	ctx.me.dmg = 60
	E.enemy(ctx, { loc = V(3600, -6000, 0), level = 2, dmg = 40, maxHp = 500 })
	E.enemy(ctx, { loc = V(3700, -6100, 0), level = 3, dmg = 60, maxHp = 700 })
	local plan = P5.Lane(ctx)
	check(plan.edge and plan.edge > 0 and plan.harass >= 0.55, "harass: " .. tostring(plan.harass))
	local c2 = sup({ level = 2 })
	c2.me.dmg = 40
	E.enemy(c2, { loc = V(3600, -6000, 0), level = 4, dmg = 70, maxHp = 900 })
	E.enemy(c2, { loc = V(3700, -6100, 0), level = 5, dmg = 70, maxHp = 900 })
	local base = S.LanePlan(c2, nil).standOff
	local p2 = P5.Lane(c2)
	check(p2.edge and p2.edge < 0 and p2.harass <= 0.1 and p2.standOff >= base + 99, "hangs back")
	local c3 = sup({ level = 4 })
	E.enemy(c3, { loc = V(3600, -6000, 0), level = 1, dmg = 30, maxHp = 400 })
	knobOff("edge")
	check(P4.Lane(c3).edge == nil, "knob off")
end
T["PL-PULLGATE no pull with an enemy hero by the camp, or their stronger support close; the pos 4 pulls too"] = function()
	local ctx = sup()
	local p = S.PullPlan(ctx, K.LANE_BOT)
	check(p ~= nil and PL.CanPull(ctx, p), "free pull")
	-- their laners in the lane, away from the camp: still a pull (the support layer's calm check left to the gate)
	local c1 = sup()
	E.enemy(c1, { loc = V(4000, -6300, 0) })
	check(P5.Pull(c1) ~= nil, "lane foes do not stop it")
	local c2 = sup()
	E.enemy(c2, { loc = V(2500, -4800, 0) })
	local p2 = p
	check(not PL.CanPull(c2, p2), "contested")
	check(P5.Pull(c2) == nil, "pos 5 does not")
	knobOff("pullgate")
	check(PL.CanPull(c2, p2), "knob off")
	knobOn("pullgate")
	-- the pos 4 by its own lane
	local c4 = sup({ pos = 4 })
	local out = {}
	P4.NewTask(c4, out)
	check(out[1] ~= nil and out[1].kind == "pull", "pos 4 pulls: " .. tostring(out[1] and out[1].why))
	local c5 = sup({ pos = 4, knobs = { kl_pl_pull4 = 0 } })
	local o5 = {}
	P4.NewTask(c5, o5)
	check(o5[1] == nil or o5[1].kind ~= "pull", "pull4 off")
end
T["PL-AGGROPULL a hit on their hero by their creeps before walking to the camp"] = function()
	local ctx = sup({ time = 127 })
	local v = E.enemy(ctx, { loc = V(3500, -6150, 0) })
	ctx.me.range = 500
	for i = 1, 3 do E.creep(ctx, "enemy", V(3400 + i * 30, -6200, 0)) end
	local p = S.PullPlan(ctx, K.LANE_BOT, { force = true, contestGate = true })
	check(p ~= nil, "pull planned")
	local it = { data = p }
	local log = fakeAct(ctx)
	PL.PullAct(ctx, it)
	check(log[1] and log[1][1] == "attack" and log[1][2] == v.unit and p.aggroDone, "aggro first")
	local log2 = fakeAct(ctx)
	PL.PullAct(ctx, it)
	check(log2[1] and log2[1][1] ~= "attack", "then to the camp")
	-- off
	local c2 = sup({ time = 127 })
	E.enemy(c2, { loc = V(3500, -6150, 0) })
	c2.me.range = 500
	for i = 1, 3 do E.creep(c2, "enemy", V(3400 + i * 30, -6200, 0)) end
	local p2 = S.PullPlan(c2, K.LANE_BOT, { force = true, contestGate = true })
	knobOff("aggropull")
	local l3 = fakeAct(c2)
	PL.PullAct(c2, { data = p2 })
	check(l3[1] == nil or l3[1][1] ~= "attack", "knob off")
end
T["PL-PULLHIT after the lead the pulled camp is hit until it dies"] = function()
	local ctx = sup({ time = 150 })
	local p = { camp = S.Camps(ctx)[2], to = V(3000, -6400, 0), hitAt = 135, minute = 2, hit = 135.5, aggroDone = true }
	for _, c in ipairs(S.Camps(ctx)) do if c.type == "small" then p.camp = c end end
	local a = E.creep(ctx, "neutral", V(3050, -6300, 0), 300)
	local b = E.creep(ctx, "neutral", V(3020, -6350, 0), 120)
	local it = { data = p }
	local log = fakeAct(ctx)
	check(PL.PullAct(ctx, it) == true and p.stage == "finish", "finishes the camp")
	PL.PullAct(ctx, it)
	check(log[1] and log[1][1] == "attack" and log[1][2] == b, "the weakest first")
	ctx.creeps.neutral = {}
	check(PL.PullAct(ctx, it) == false, "done when they are dead")
	local c2 = sup({ time = 150 })
	local p2 = { camp = p.camp, to = V(3000, -6400, 0), hitAt = 135, minute = 2, hit = 135.5, aggroDone = true }
	E.creep(c2, "neutral", V(3050, -6300, 0), 300)
	knobOff("pullhit")
	fakeAct(c2)
	check(PL.PullAct(c2, { data = p2 }) == false and p2.stage == nil, "knob off")
end
T["PL-SENTRY a sentry in their big pull camp; not twice"] = function()
	local ctx = sup({ time = 100, items = { item_ward_sentry = 1 } })
	local w = PL.SentryBig(ctx)
	check(w ~= nil and w.kind == "sen" and E.dist(w.loc, BIG) < 1, "in the box")
	local c2 = sup({ time = 100, items = { item_ward_sentry = 1 } })
	S.team(c2).placed = { { loc = BIG, kind = "sen", at = GameTime() - 100 } }
	check(PL.SentryBig(c2) == nil, "ours is there")
	check(PL.SentryBig(sup({ time = 100 })) == nil, "no sentry in hand")
	-- through the pos 5's tasks
	local c3 = sup({ time = 100, items = { item_ward_sentry = 1 }, front = 0.3 })
	local out = {}
	P5.NewTask(c3, out)
	local found = false
	for _, it in ipairs(out) do if it.why and it.why:find("big camp", 1, true) then found = true end end
	check(found, "pos 5 task")
	local c4 = sup({ time = 100, items = { item_ward_sentry = 1 } })
	knobOff("sentrybig")
	check(PL.SentryBig(c4) == nil, "knob off")
end
T["PL-BODYBLOCK the support stands in their pull camp seen empty at the minute"] = function()
	local ctx = sup({ pos = 4, time = 170 })
	E.camp(3, "small", V(4300, -5900, 0), 3)
	S.Reset()
	local b = S.BlockPlan(ctx)
	check(b ~= nil and E.dist(b.camp.loc, V(4300, -5900, 0)) < 1, "blocks their small camp")
	local log = fakeAct(ctx)
	S.BlockAct(ctx, { data = b })
	check(log[1] and log[1][1] == "move", "walks into it")
end
T["PL-CYCLE from 5:00: a stack for the mid (pos 4) or near the carry (pos 5), then the power rune"] = function()
	local ctx = sup({ pos = 4, time = 355, loc = V(1500, -2500, 0) })
	E.T.runes[K.RUNE_POWERUP_1] = V(-1600, 1100, 0)
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	local mid = E.ally(ctx, { pos = 2, loc = V(-300, -300, 0) })
	local r = PL.CycleRune(ctx)
	check(r ~= nil and r.at == 360 and E.dist(r.loc, V(1200, -1300, 0)) < 1, "the near rune")
	local opts = PL.CycleStackOpts(ctx, { rate = 0.3 })
	check(opts.cycle and opts.rate >= 0.9 and E.dist(opts.near, mid.loc) < 1, "stack for the mid")
	-- the mid already on it
	local c2 = sup({ pos = 4, time = 355, loc = V(1500, -2500, 0) })
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	E.ally(c2, { pos = 2, loc = V(900, -1000, 0), intent = { kind = "rune", loc = V(1200, -1300, 0) } })
	check(PL.CycleRune(c2) == nil, "the mid takes it")
	check(PL.CycleRune(sup({ pos = 4, time = 230, loc = V(1500, -2500, 0) })) == nil, "not before 5:00")
	-- through pos 5: the rune task
	local c3 = sup({ pos = 5, time = 355, loc = V(1500, -2500, 0), front = 0.3 })
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	local out = {}
	P5.NewTask(c3, out)
	local it = out[#out]
	check(it ~= nil and it.kind == "rune" and it.why:find("rune 6:00", 1, true), "pos 5 rune task: " .. tostring(it and it.why))
	check(P5.Weights(c3).rune == 1, "rune weight in the cycle")
	local log = fakeAct(c3)
	-- the task's act walks there (core rune executor when present, else the hold)
	local c4 = sup({ pos = 4, time = 355, loc = V(1500, -2500, 0) })
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	knobOff("cycle")
	check(PL.CycleRune(c4) == nil and not PL.CycleStackOpts(c4, {}).cycle, "knob off")
end
T["PL-MATCH their support in our lane: stay (no gank); it left: free"] = function()
	local ctx = sup({ pos = 4, time = 300, level = 4 })
	E.enemy(ctx, { loc = V(3600, -6000, 0), level = 3, name = "npc_dota_hero_lion" })
	E.enemy(ctx, { loc = V(3700, -6100, 0), level = 5 })
	check(PL.Match(ctx) == "stay", "stay")
	local g, why = P4.GankPlan(ctx)
	check(g == nil and why == "match their support", "no gank: " .. tostring(why))
	-- later: their support seen in the mid lane
	local sp = PL.TheirSupport(ctx)
	sp.loc = V(-500, -200, 0)
	ctx.foes = {}
	for _, v in pairs(ctx.view) do if v ~= sp then ctx.foes[#ctx.foes + 1] = v end end
	check(PL.Match(ctx) == "free", "free once it left")
	local c2 = sup({ pos = 4, time = 300, level = 4 })
	E.enemy(c2, { loc = V(3600, -6000, 0), level = 3 })
	E.enemy(c2, { loc = V(3700, -6100, 0), level = 5 })
	knobOff("match")
	check(PL.Match(c2) == nil, "knob off")
end
local function caught(o)
	o = o or {}
	local ctx = sup({ pos = o.pos or 5, time = 400, items = { item_tpscroll = 15 }, loc = V(3300, -6150, 0), skill = o.skill, pid = o.pid })
	local a = E.ally(ctx, { pos = 2, loc = o.allyLoc or V(-1000, -800, 0), hpPct = 0.5 })
	a.unit.WasRecentlyDamagedByAnyHero = function() return true end
	E.enemy(ctx, { loc = V((o.allyLoc or V(-1000, -800, 0)).x + 300, (o.allyLoc or V(-1000, -800, 0)).y, 0), live = false, lostAgo = 0.5 })
	return ctx, a
end
T["PL-TP an ally caught far away: TP in; not when it is close or nobody is on it"] = function()
	local ctx, a = caught()
	local it = PL.TpSave(ctx)
	check(it ~= nil and it.kind == "tp" and E.dist(it.loc, a.loc) < 400, "tp to it")
	local c2 = caught({ allyLoc = V(2000, -5000, 0) })
	check(PL.TpSave(c2) == nil, "close: walk")
	local c3, a3 = caught()
	a3.unit.WasRecentlyDamagedByAnyHero = function() return false end
	check(PL.TpSave(c3) == nil, "not hit")
	-- through pos 5's Propose
	local c4 = caught()
	local out = {}
	P5.Propose(c4, out)
	local found = false
	for _, it in ipairs(out) do if it.kind == "tp" then found = true end end
	check(found, "pos 5 proposes it")
	local c5 = caught()
	knobOff("tpsave")
	check(PL.TpSave(c5) == nil, "knob off")
end
T["PL-TP a low-rated support reacts late"] = function()
	local ctx = caught({ skill = 0.3, pid = 77 })
	check(PL.TpSave(ctx) == nil, "not at once")
end
T["PL-WIN the gank goes to the lane our core is winning"] = function()
	local ctx = sup({ pos = 4, time = 400, level = 6, loc = V(0, 0, 0) })
	E.patch("bots/kl/fight", "KillChance", function() return 0.6 end)
	E.ally(ctx, { pos = 1, loc = V(3000, -5800, 0), level = 8 })    -- carry ahead in the bot lane
	E.ally(ctx, { pos = 3, loc = V(-5600, 3000, 0), level = 3 })    -- offlaner behind in the top lane
	local good = E.enemy(ctx, { loc = V(3300, -5900, 0), level = 5 })
	local bad = E.enemy(ctx, { loc = V(-5800, 3200, 0), level = 6 })
	check(PL.WinBonus(ctx, good) > 0 and PL.WinBonus(ctx, bad) < 0, "bonus signs")
	local g = P4.GankPlan(ctx)
	E.restore()
	check(g ~= nil and g.target == good, "the winning lane")
	knobOff("wingank")
	check(PL.WinBonus(ctx, good) == 0, "knob off")
end

-- ================================================================================================ mid
local function mid(o)
	o = o or {}
	reset({ time = o.time or 200, knobs = o.knobs })
	E.T.fronts[K.LANE_MID] = { loc = o.front or V(300, 300, 0), amount = o.amount or 0.6 }
	E.T.runes[K.RUNE_POWERUP_1] = V(-1600, 1100, 0)
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	local ctx = E.ctx({ pos = 2, loc = o.loc or V(0, 0, 0), level = o.level or 5, skill = o.skill, pid = o.pid, items = o.items, mods = o.mods,
		melee = o.melee, manaPct = o.manaPct, hpPct = o.hpPct, name = o.name })
	return ctx
end
T["PL-BLOCK in front of the lead creep toward our high ground; stops when theirs comes unblocked"] = function()
	local ctx = mid({ time = 5, loc = V(-3300, -3200, 0) })
	TOWERS["2:3"] = E.unit({ loc = V(-1500, -1500, 0), tower = true, team = 2 })
	local it = PL.Block(ctx)
	check(it ~= nil and it.lanePlay and E.dist(it.data.stop, V(-1500, -1500, 0)) < 1, "block to our tier 1")
	local c = E.creep(ctx, "ally", V(-3400, -3400, 0))
	local log = fakeAct(ctx)
	check(it.act(ctx, it) == true, "blocking")
	local to = log[1][2]
	check(E.dist(to, V(-1500, -1500, 0)) < E.dist(c:GetLocation(), V(-1500, -1500, 0)) and E.dist(to, c:GetLocation()) < 160, "just ahead of it")
	-- their wave near our tower at 0:15: they are not blocking
	setTime(ctx, 15)
	E.creep(ctx, "enemy", V(-1000, -900, 0))
	check(it.act(ctx, it) == false and PL.mem(ctx).blockDone, "stops at once")
	check(PL.Block(ctx) == nil, "and stays stopped")
	-- at the tower: done
	local c2 = mid({ time = 20, loc = V(-1700, -1600, 0) })
	TOWERS["2:3"] = E.unit({ loc = V(-1500, -1500, 0), tower = true, team = 2 })
	local i2 = PL.Block(c2)
	E.creep(c2, "ally", V(-1550, -1560, 0))
	fakeAct(c2)
	check(i2.act(c2, i2) == false, "high ground reached")
	local c3 = mid({ time = 5 })
	knobOff("block")
	check(PL.Block(c3) == nil, "knob off")
end
T["PL-BLOCK a light block: it ends once our wave lags enough to move the meeting 300 toward us"] = function()
	local ctx = mid({ time = 2, loc = V(-3300, -3200, 0) })
	TOWERS["2:3"] = E.unit({ loc = V(-1500, -1500, 0), tower = true, team = 2 })
	local it = PL.Block(ctx)
	local c = E.creep(ctx, "ally", V(-3600, -3600, 0))
	fakeAct(ctx)
	check(PL.BlockLagCap(ctx, it.data) == 600, "a 300 shift: 600 of lag, got " .. PL.BlockLagCap(ctx, it.data))
	-- the blocked creep walks 220/s instead of 325/s: about 105 of lag a second
	local ended, at = false, nil
	for i = 0, 100 do
		local tt = 2 + i * 0.1
		setTime(ctx, tt)
		local step = 220 * 0.1 / math.sqrt(2)
		c._loc = V(c._loc.x + (i > 0 and step or 0), c._loc.y + (i > 0 and step or 0), 0)
		if it.act(ctx, it) == false then ended, at = true, tt break end
	end
	check(ended and at > 6.5 and at < 8.5, "ends after about 6 s of block: " .. tostring(at))
	check(E.noted("block over: enough"), "noted")
	-- unblocked creeps (full pace): no lag, the block goes on
	local c2 = mid({ time = 2, loc = V(-3300, -3200, 0) })
	TOWERS["2:3"] = E.unit({ loc = V(-1500, -1500, 0), tower = true, team = 2 })
	local i2 = PL.Block(c2)
	local k = E.creep(c2, "ally", V(-3600, -3600, 0))
	fakeAct(c2)
	local going = true
	for i = 0, 40 do
		setTime(c2, 2 + i * 0.1)
		local step = 325 * 0.1 / math.sqrt(2)
		k._loc = V(k._loc.x + (i > 0 and step or 0), k._loc.y + (i > 0 and step or 0), 0)
		if i2.act(c2, i2) == false then going = false break end
	end
	check(going, "no lag: still blocking")
end
T["PL-BLOCK no block at all when the middle is within 1200 of our tier 1 (never under our tower)"] = function()
	local ctx = mid({ time = 2, loc = V(-1500, -1400, 0) })
	TOWERS["2:3"] = E.unit({ loc = V(-900, -800, 0), tower = true, team = 2 })
	local it = PL.Block(ctx)
	E.creep(ctx, "ally", V(-1800, -1800, 0))
	fakeAct(ctx)
	check(PL.BlockLagCap(ctx, it.data) == 0 and it.act(ctx, it) == false, "no lag allowed: no block")
end
T["PL-AFTER the wave pushed: pressure with a level edge, else the two camps"] = function()
	local ctx = mid({ level = 7 })
	local v = E.enemy(ctx, { loc = V(1200, 1300, 0), level = 6 })
	v.pos = 2
	local it = PL.After(ctx)
	check(it ~= nil and it.kind == "push" and it.why:find("pressure", 1, true), "pressure: " .. tostring(it and it.why))
	-- no edge: camps
	local c2 = mid({ level = 6 })
	local v2 = E.enemy(c2, { loc = V(1200, 1300, 0), level = 6 })
	v2.pos = 2
	E.camp(2, "small", V(-800, -1600, 0), 1)
	E.camp(2, "medium", V(-1700, -600, 0), 2)
	E.camp(2, "large", V(-4000, 1000, 0), 3)
	local i2 = PL.After(c2)
	check(i2 ~= nil and i2.kind == "farm" and #i2.data.route == 2 and i2.lanePlay, "two camps: " .. tostring(i2 and i2.why))
	-- their creeps still here: nothing yet
	local c3 = mid({ level = 6 })
	E.creep(c3, "enemy", V(200, 200, 0))
	check(PL.After(c3) == nil, "wave not pushed")
	local c4 = mid({ level = 7 })
	local v4 = E.enemy(c4, { loc = V(1200, 1300, 0), level = 6 })
	v4.pos = 2
	knobOff("after")
	check(PL.After(c4) == nil, "knob off")
end
T["PL-AFTER the power rune needs health, mana and the key spell; water runes do not"] = function()
	local ctx = mid({ manaPct = 0.2 })
	check(not PL.RuneOk(ctx, "power") and PL.RuneOk(ctx, "water"), "no mana")
	local c2 = mid({})
	abilities(c2, { { "lina_dragon_slave", 2, false } })
	check(not PL.RuneOk(c2, "power"), "key spell down")
	abilities(c2, { { "lina_dragon_slave", 2, true } })
	check(PL.RuneOk(c2, "power"), "key spell up")
	-- through pos 2's rune intent at 5:50
	local c3 = mid({ time = 350, manaPct = 0.2, loc = V(-300, -300, 0) })
	check(P2.RuneIntent(c3) == nil, "pos 2 skips it")
	knobOff("runegate")
	check(PL.RuneOk(c3, "power"), "knob off")
end
T["PL-AFTER rotation: level 6, mobile or a sure TP kill, at most 40 s away"] = function()
	check(not PL.RotateOk(mid({ level = 5, items = { item_blink = 0 } })), "under 6")
	check(not PL.RotateOk(mid({ level = 7 }), 0.6), "immobile")
	check(PL.RotateOk(mid({ level = 7, items = { item_blink = 0 } }), 0.6), "blink")
	check(PL.RotateOk(mid({ level = 7, mods = { modifier_rune_haste = true } }), 0.6), "haste")
	check(PL.RotateOk(mid({ level = 7, items = { item_tpscroll = 15 } }), 0.9), "tp for a sure kill")
	check(not PL.RotateOk(mid({ level = 7, items = { item_tpscroll = 15 } }), 0.7), "tp, kill not sure")
	local ctx = mid({ level = 7, items = { item_blink = 0 }, loc = V(3000, -5000, 0) })
	PL.mem(ctx).awaySince = ctx.t - 45
	check(not PL.RotateOk(ctx, 0.9), "40 s up")
	local c2 = mid({ level = 7 })
	knobOff("rotate")
	check(PL.RotateOk(c2, 0.1), "knob off")
end
T["PL-NUKESTACK a long-range nuke on the small camp at x:55"] = function()
	local ctx = mid({ time = 170 })
	E.camp(2, "small", V(-300, -1100, 0), 1)
	abilities(ctx, { { "lina_dragon_slave", 2, true } })
	local it = PL.NukeStack(ctx)
	check(it ~= nil and it.data.ability == "lina_dragon_slave" and it.lanePlay, "planned")
	local log = fakeAct(ctx)
	check(it.act(ctx, it) == true and log[1][1] == "move", "walks to cast range")
	local stand = log[1][2]
	check(E.dist(stand, V(-300, -1100, 0)) <= 1075, "within range")
	setTime(ctx, 175.1)
	local n = E.creep(ctx, "neutral", V(-320, -1100, 0))
	check(it.act(ctx, it) == false and log[2][1] == "cast" and log[2][2].target == n, "nukes it at x:55")
	check(PL.NukeStack(ctx) == nil, "once a minute")
	-- no nuke: nothing
	local c2 = mid({ time = 170 })
	E.camp(2, "small", V(-300, -1100, 0), 1)
	abilities(c2, { { "antimage_blink", 2, true } })
	check(PL.NukeStack(c2) == nil, "no nuke")
	local c3 = mid({ time = 170 })
	E.camp(2, "small", V(-300, -1100, 0), 1)
	abilities(c3, { { "lina_dragon_slave", 2, true } })
	knobOff("nukestack")
	check(PL.NukeStack(c3) == nil, "knob off")
end
T["PL-SIEGE the siege wave pushed into their tower"] = function()
	local ctx = mid({ time = 310 })
	local s = E.creep(ctx, "ally", V(100, 100, 0))
	s._name = "npc_dota_goodguys_siege"
	check(P2.Lane(ctx).equilibrium == "push", "push the siege wave")
	local c2 = mid({ time = 400 })
	local s2 = E.creep(c2, "ally", V(100, 100, 0))
	s2._name = "npc_dota_goodguys_siege"
	check(not P2.Lane(c2).siege, "not between siege waves")
	local c3 = mid({ time = 310 })
	local s3 = E.creep(c3, "ally", V(100, 100, 0))
	s3._name = "npc_dota_goodguys_siege"
	knobOff("siege")
	check(not P2.Lane(c3).siege, "knob off")
end

-- ================================================================================================ offlane
local function off(o)
	o = o or {}
	reset({ time = o.time or 200, knobs = o.knobs })
	E.T.fronts[K.LANE_TOP] = { loc = V(-6200, 1000, 0), amount = o.amount or 0.4 }
	E.camp(2, "small", V(-5400, 600, 0), 1)
	E.T.lists[K.UNIT_LIST_NEUTRAL_CREEPS] = { E.unit({ loc = V(-5420, 600, 0), team = 4 }) }
	local ctx = E.ctx({ pos = 3, lane = K.LANE_TOP, loc = V(-6100, 800, 0), level = o.level or 3, skill = o.skill, pid = o.pid })
	E.enemy(ctx, { loc = V(-6100, 1900, 0), level = 4 })
	ctx.fight = E.fight(0.3)
	return ctx
end
T["PL-RECOVER a lane that can't be won: clear the wave, no trades; at 6 push their tower"] = function()
	local ctx = off()
	for i = 1, 25 do setTime(ctx, 200 + i) P3.Lane(ctx) end
	local plan = P3.Lane(ctx)
	check(plan.recover and plan.harass <= 0.05 and plan.equilibrium == "push" and plan.lastHit == 1, "recovery plan")
	-- the recovery pull at x:15
	setTime(ctx, 247)
	local out = {}
	PL.OffPropose(ctx, out)
	check(out[1] ~= nil and out[1].kind == "pull" and out[1].lanePlay, "recovery pull: " .. tostring(out[1] and out[1].why))
	-- level 6: push
	ctx.me.level = 6
	setTime(ctx, 260)
	check(PL.OffState(ctx, "lose") == "push", "then push")
	ctx.towers.enemy = E.unit({ loc = V(-6000, 3000, 0), tower = true, team = 3 })
	ctx.fight = E.fight(0.5)
	local o2 = {}
	PL.OffPropose(ctx, o2)
	check(o2[1] ~= nil and o2[1].kind == "push", "push their tower")
	local c2 = off()
	knobOff("recover")
	for i = 1, 25 do setTime(c2, 200 + i) P3.Lane(c2) end
	check(not P3.Lane(c2).recover, "knob off")
end
T["PL-RECOVER not before 3:00 (a 1v2 offlane is a losing read at 1:20)"] = function()
	local ctx = off({ time = 80 })
	for i = 1, 25 do setTime(ctx, 80 + i) P3.Lane(ctx) end
	check(not PL.mem(ctx).recover, "too early")
end
T["PL-RECOVER a team-mate's gank ends it early"] = function()
	local ctx = off()
	for i = 1, 25 do setTime(ctx, 200 + i) P3.Lane(ctx) end
	check(PL.mem(ctx).recover, "recovering")
	E.ally(ctx, { pos = 2, loc = V(-6000, 1100, 0) })
	setTime(ctx, 230)
	check(PL.OffState(ctx, "lose") == "push", "gank: push")
end

-- ================================================================================================ all roles
local function queue(ctx)
	ctx.mem.shopQ = {
		{ part = "item_tango", of = "item_tango" }, { part = "item_branches", of = "item_branches" },
		{ part = "item_magic_stick", of = "item_magic_wand" }, { part = "item_boots", of = "item_power_treads" },
		{ part = "item_gloves", of = "item_power_treads" }, { part = "item_claymore", of = "item_bfury" } }
	ctx.mem.shopI = 3
	return ctx.mem.shopQ
end
local function parts(q)
	local out = {}
	for i, e in ipairs(q) do out[i] = e.part end
	return table.concat(out, ",")
end
T["PL-ITEMS a strong lane: boots and an aggressive item first; a weak one: boots, armour, regen"] = function()
	local ctx = carry({ time = 150 })
	local q = queue(ctx)
	PL.mem(ctx).str, PL.mem(ctx).strN = 0.3, 20
	local kind = PL.Itemize(ctx)
	check(kind == "strong", "strong")
	check(q[3].part == "item_boots" and q[4].part == "item_orb_of_venom", "boots, orb: " .. parts(q))
	check(q[1].part == "item_tango" and q[#q].part == "item_claymore", "the rest kept: " .. parts(q))
	local c2 = carry({ time = 150 })
	local q2 = queue(c2)
	PL.mem(c2).str, PL.mem(c2).strN = -0.3, 20
	PL.Itemize(c2)
	check(q2[3].part == "item_boots" and q2[4].part == "item_ring_of_protection" and q2[5].part == "item_flask", "weak: " .. parts(q2))
	-- a strong support: Blood Grenade
	local c3 = sup({ time = 150 })
	local q3 = queue(c3)
	PL.mem(c3).str, PL.mem(c3).strN = 0.3, 20
	PL.Itemize(c3)
	check(q3[4].part == "item_blood_grenade", "support: " .. parts(q3))
	-- even: unchanged
	local c4 = carry({ time = 150 })
	local q4 = queue(c4)
	PL.mem(c4).str, PL.mem(c4).strN = 0.0, 20
	PL.Itemize(c4)
	check(#q4 == 6, "even lane: as built")
	local c5 = carry({ time = 150 })
	local q5 = queue(c5)
	PL.mem(c5).str, PL.mem(c5).strN = 0.3, 20
	knobOff("items")
	PL.Itemize(c5)
	check(#q5 == 6, "knob off")
end
T["PL-ITEMS a melee mid buys Quelling Blade; a ranged one does not"] = function()
	local ctx = mid({ time = -80, melee = true })
	local q = queue(ctx)
	ctx.mem.shopI = 1
	PL.Itemize(ctx)
	check(q[1].part == "item_quelling_blade", "qb first: " .. parts(q))
	local c2 = mid({ time = -80, melee = false })
	local q2 = queue(c2)
	PL.Itemize(c2)
	check(#q2 == 6, "ranged: none")
	local c3 = mid({ time = -80, melee = true })
	local q3 = queue(c3)
	knobOff("qb")
	PL.Itemize(c3)
	check(#q3 == 6, "knob off")
end
T["PL-ITEMS a low-rated bot adapts its build less often"] = function()
	local function make(skill, pid)
		local c = carry({ time = 150, skill = skill, pid = pid })
		queue(c)
		PL.mem(c).str, PL.mem(c).strN = 0.3, 20
		return c
	end
	local hi = share(30, 1.0, make, function(c) return PL.Itemize(c) == "strong" and #c.mem.shopQ > 6 end)
	local lo = share(30, 0.3, make, function(c) PL.Itemize(c) return #c.mem.shopQ > 6 end)
	check(hi >= 24 and lo < hi - 10, "hi " .. hi .. " lo " .. lo)
end
T["PL-SPIKE both their laners at 3 first: the cores skip the wave, the supports pull it"] = function()
	local ctx = carry({ time = 150, level = 2 })
	ctx.me.level = 2
	E.enemy(ctx, { loc = V(3600, -6000, 0), level = 3 })
	E.enemy(ctx, { loc = V(3700, -6100, 0), level = 3 })
	local plan = P1.Lane(ctx)
	check(plan.spike and plan.posture == "safe" and plan.harass == 0 and plan.standOff >= 380, "experience only")
	-- a support: the pull goes even when its rating's pull roll would have skipped it
	local c2 = sup({ time = 128, level = 2 })
	c2.me.level = 2
	E.enemy(c2, { loc = V(5400, -6300, 0), level = 3 })
	E.enemy(c2, { loc = V(5450, -6350, 0), level = 3 })
	local p, why = P5.Pull(c2)
	check(p ~= nil and p.force, "pull before their spike: " .. tostring(why))
	-- an item seen
	local c3 = carry({ time = 150, level = 3 })
	c3.me.level = 3
	E.enemy(c3, { loc = V(3600, -6000, 0), level = 3, items = { item_orb_of_venom = true } })
	check(PL.SpikeSoon(c3) == "orb_of_venom", "orb of venom")
	-- (review 12) a Blood Grenade is every support's starting item; level parity at 2:20 is no spike
	local c6 = carry({ time = 60, level = 1 })
	c6.me.level = 1
	E.enemy(c6, { loc = V(3600, -6000, 0), level = 1, items = { item_blood_grenade = true } })
	check(PL.SpikeSoon(c6) == nil, "blood grenade is not a spike")
	local c7 = carry({ time = 150, level = 2 })
	c7.me.level = 2
	E.enemy(c7, { loc = V(3600, -6000, 0), level = 2 })
	E.enemy(c7, { loc = V(3700, -6100, 0), level = 2 })
	check(PL.SpikeSoon(c7) == nil, "parity at 2:30 is not a spike")
	local c8 = carry({ time = 150, level = 1 })
	c8.me.level = 1
	E.enemy(c8, { loc = V(3600, -6000, 0), level = 2 })
	E.enemy(c8, { loc = V(3700, -6100, 0), level = 2 })
	check(PL.SpikeSoon(c8) == "a level behind both", "a level behind both")
	local c4 = carry({ time = 150, level = 2 })
	c4.me.level = 2
	E.enemy(c4, { loc = V(3600, -6000, 0), level = 3 })
	E.enemy(c4, { loc = V(3700, -6100, 0), level = 3 })
	knobOff("spike")
	check(not P1.Lane(c4).spike, "knob off")
end

-- ================================================================================================ the wave first
T["PL-WAVEFIRST a core with its wave at hand does not leave it; with the wave pushed and 15+ s free it may"] = function()
	-- at x:55 (bot lane waves meet at x:24 / x:54) with their creeps on it: the big-camp block is dropped
	local ctx = carry()
	E.creep(ctx, "enemy", V(3300, -6250, 0))
	local it = PL.BigBlock(ctx)
	check(it ~= nil, "the rule itself would go")
	local out = { { kind = "lane", src = "core", score = 0.5 }, it }
	PL.WaveFilter(ctx, out, 1)
	check(#out == 1 and out[1].kind == "lane", "dropped: the wave is here")
	check(PL.mem(ctx).refused.bigblock == 1 and E.noted("stays at the wave: no bigblock"), "counted and noted")
	-- the same through pos 1's Propose
	local c1 = carry()
	E.creep(c1, "enemy", V(3300, -6250, 0))
	local o1 = {}
	P1.Propose(c1, o1)
	for _, x in ipairs(o1) do check(x.rule ~= "bigblock", "pos 1 does not propose it") end
	-- the wave pushed (none of theirs near, the bot at its lane) and the next meeting 29 s away: it goes
	local c2 = carry()
	local i2 = PL.BigBlock(c2)
	local o2 = { i2 }
	PL.WaveFilter(c2, o2, 0)
	check(#o2 == 1, "kept: wave pushed, " .. math.floor(PL.FreeSeconds(c2.t, K.LANE_BOT)) .. " s free")
	-- the trip stands while it lasts, even with creeps seen on the way back
	E.creep(c2, "enemy", V(3300, -6250, 0))
	check(PL.WaveOk(c2, i2), "trip on")
	-- 12 s to the next meeting: no
	local c3 = carry({ time = 132 })
	local o3 = { { kind = "farm", src = "role", loc = V(-2000, -4000, 0), rule = "camps" } }
	PL.WaveFilter(c3, o3, 0)
	check(#o3 == 0, "12 s free is not enough")
	-- supports keep their loop; knob off: as before
	local s1 = sup()
	E.creep(s1, "enemy", V(3300, -6250, 0))
	local o4 = { { kind = "stack", src = "role", loc = V(-2000, -4000, 0) } }
	PL.WaveFilter(s1, o4, 0)
	check(#o4 == 1, "support free")
	local c5 = carry()
	E.creep(c5, "enemy", V(3300, -6250, 0))
	local o5 = { PL.BigBlock(c5) }
	knobOff("wavefirst")
	PL.WaveFilter(c5, o5, 0)
	check(#o5 == 1, "knob off")
	-- after 10:00 a core is free
	local c6 = carry({ time = 615 })
	E.creep(c6, "enemy", V(3300, -6250, 0))
	local o6 = { { kind = "farm", src = "role", loc = V(-2000, -4000, 0) } }
	PL.WaveFilter(c6, o6, 0)
	check(#o6 == 1, "after the lane")
end
T["PL-WAVEFIRST a rune on the way to the wave, at its moment; not one off the way"] = function()
	local ctx = carry({ time = 354, loc = V(2200, -2600, 0) })
	E.T.fronts[K.LANE_BOT] = { loc = V(300, -500, 0), amount = 0.6 }
	E.creep(ctx, "enemy", V(2250, -2600, 0))
	local it = { kind = "rune", src = "role", loc = V(1200, -1300, 0), data = { at = 360 }, rule = "rune6" }
	check(PL.WaveOk(ctx, it), "on the way")
	local c2 = carry({ time = 354, loc = V(3300, -6100, 0) })
	E.creep(c2, "enemy", V(3300, -6200, 0))
	check(not PL.WaveOk(c2, { kind = "rune", src = "role", loc = V(1200, -1300, 0), data = { at = 360 }, rule = "rune6" }), "off the way")
	local c3 = carry({ time = 330, loc = V(2200, -2600, 0) })
	E.T.fronts[K.LANE_BOT] = { loc = V(300, -500, 0), amount = 0.6 }
	E.creep(c3, "enemy", V(2250, -2600, 0))
	check(not PL.WaveOk(c3, { kind = "rune", src = "role", loc = V(1200, -1300, 0), data = { at = 360 } }), "not yet its moment")
end
T["PL-WAVEFIRST seconds away from the wave are counted per rule, with a line at 5:00"] = function()
	local ctx = carry({ time = 290, loc = V(-2000, -4000, 0) })
	ctx.mem.intent = { kind = "farm", src = "role", rule = "camps", loc = V(-2000, -4000, 0) }
	for i = 0, 12 do setTime(ctx, 290 + i) PL.AwayClock(ctx) end
	check(math.abs(ctx.stats.plAway.camps - 12) < 0.01, "12 s: " .. tostring(ctx.stats.plAway.camps))
	check(E.noted("KLL p1 away 5:00"), "the 5:00 line")
	-- at its wave: not counted
	local c2 = carry({ time = 200 })
	c2.mem.intent = { kind = "pull", src = "role", rule = "carryPull" }
	for i = 0, 5 do setTime(c2, 200 + i) PL.AwayClock(c2) end
	check((c2.stats.plAway.carryPull or 0) == 0, "at the wave")
end
T["PL-WAVEFIRST the mid nuke-stacks only from its lane"] = function()
	local ctx = mid({ time = 170 })
	E.camp(2, "small", V(-1800, -3200, 0), 1)
	abilities(ctx, { { "lina_dragon_slave", 2, true } })
	check(PL.NukeStack(ctx) == nil, "camp too far from the lane")
end

-- ================================================================================================ review 13
T["PL-PULLCAMP the pull camp is the one whose lead point is by our tier 1, not one far behind it"] = function()
	reset({ time = 200 })
	TOWERS["2:0"] = E.unit({ loc = V(-6250, 1800, 0), tower = true, team = 2 })
	E.camp(2, "small", V(-7300, -1500, 0), 1)          -- by the lane path, 3300 behind the tier 1
	local ctx = E.ctx({ pos = 3, lane = K.LANE_TOP, loc = V(-6100, 1500, 0) })
	check(S.PullCamp(ctx, K.LANE_TOP) == nil and E.noted("none near tier 1"), "the far camp is not a pull camp")
	reset({ time = 200 })
	TOWERS["2:0"] = E.unit({ loc = V(-6250, 1800, 0), tower = true, team = 2 })
	E.camp(2, "small", V(-7300, -1500, 0), 1)
	E.camp(2, "small", V(-5600, 900, 0), 2)
	local c2 = E.ctx({ pos = 3, lane = K.LANE_TOP, loc = V(-6100, 1500, 0) })
	local pc = S.PullCamp(c2, K.LANE_TOP)
	check(pc ~= nil and E.dist(pc.camp.loc, V(-5600, 900, 0)) < 1, "the camp by the tier 1")
	check(E.noted("KLL pull camp team 2 lane 1: small (-5600,900)"), "the choice is traced once")
end
T["PL-PULLFAIL a pull that draws nothing stops pulls for 2 minutes"] = function()
	local ctx = sup({ time = 128 })
	local p = P5.Pull(ctx)
	check(p ~= nil, "a pull")
	-- the window passes with no neutral to hit
	ctx.creeps.neutral = {}
	fakeAct(ctx)
	setTime(ctx, 135)
	E.T.time = 135
	local it = { data = p }
	PL.PullAct(ctx, it)
	setTime(ctx, 137.5)
	check(PL.PullAct(ctx, it) == false and PL.PullBlocked(ctx), "failed: blocked")
	check(E.noted("pull failed"), "noted")
	setTime(ctx, 158)
	check(P5.Pull(ctx) == nil, "no pull at 2:45")
	check(PL.PullData(ctx, K.LANE_BOT, "x") == nil, "nor a core's")
	-- a core pull that times out without a hit counts too
	local c2 = carry({ time = 128, front = 0.6, big = false, loc = V(3300, -6100, 0) })
	local d = PL.PullData(c2, K.LANE_BOT, "carrypull")
	PL.KeepPull(c2, "carryPull", d, 0.6, "t", 5)
	E.T.time = 140
	check(PL.KeepPull(c2, "carryPull", nil, 0.6) == nil and PL.PullBlocked(c2), "timed out: blocked")
	E.T.time = 270
	check(not PL.PullBlocked(c2), "two minutes later: free")
end
T["PL-BUDGET a core that spent its away budget makes no more trips, not even one under way"] = function()
	local ctx = carry()
	local it = PL.BigBlock(ctx)
	check(PL.WaveOk(ctx, it), "first trip")
	ctx.stats.plAway = { offPull = 40, rune6 = 10 }
	local ok, why = PL.WaveOk(ctx, it)
	check(not ok and why:find("budget", 1, true), "budget spent: " .. tostring(why))
end
T["PL-RECOVER ends when the lane read is no longer lost, and at level 6 on decision ticks"] = function()
	local ctx = off()
	for i = 1, 25 do setTime(ctx, 200 + i) P3.Lane(ctx) end
	check(PL.mem(ctx).recover, "recovering")
	for i = 1, 9 do setTime(ctx, 225 + i) PL.OffState(ctx, "even") end
	check(not PL.mem(ctx).recover, "read cleared: over")
	-- level 6 seen from Propose alone (the lane executor not running while it is on a trip)
	local c2 = off()
	for i = 1, 25 do setTime(c2, 200 + i) P3.Lane(c2) end
	check(PL.mem(c2).recover, "recovering")
	c2.me.level = 6
	setTime(c2, 230)
	P3.Propose(c2, {})
	check(not PL.mem(c2).recover and PL.mem(c2).pushUntil ~= nil, "level 6 ends it")
end
T["PL-LOST1V2 an offlaner facing two is lost only well under what that normally reads"] = function()
	local function st(odds, n)
		reset({ time = 200 })
		local ctx = E.ctx({ pos = 3, lane = K.LANE_TOP, loc = V(-6100, 800, 0) })
		E.enemy(ctx, { loc = V(-6000, 1300, 0) })
		if n ~= 1 then E.enemy(ctx, { loc = V(-5900, 1400, 0) }) end
		ctx.fight = E.fight(odds)
		return (P3.LaneState(ctx))
	end
	check(st(0.3) == "even", "against two at 0.30: normal for an offlane")
	check(st(0.18) == "lose", "against two at 0.18: lost")
	check(st(0.3, 1) == "lose", "one on one at 0.30: lost")
end

-- ================================================================================================ review 14: stand-backs
T["PL-REACH the soak and lost plans never stand a core out of last-hit reach"] = function()
	reset({ time = 200 })
	local melee = E.ctx({ pos = 3, lane = K.LANE_TOP, loc = V(-6100, 800, 0) })
	local m = CC.MaxStandOff(melee)
	check(m > 50 and m < 150, "melee: " .. m)
	local ranged = E.ctx({ pos = 2, melee = false, loc = V(0, 0, 0) })
	ranged.me.range = 550
	local r = CC.MaxStandOff(ranged)
	check(r > m and r < 300, "ranged: " .. r)
	-- pos 3 against two at 0.15: soak, with every last hit in reach
	local ctx = E.ctx({ pos = 3, lane = K.LANE_TOP, loc = V(-6100, 800, 0) })
	E.enemy(ctx, { loc = V(-6000, 1300, 0) })
	E.enemy(ctx, { loc = V(-5900, 1400, 0) })
	ctx.fight = E.fight(0.15)
	local plan = P3.Lane(ctx)
	check(plan.posture == "safe" and plan.lastHit == 1 and plan.standOff <= CC.MaxStandOff(ctx), "soak in reach")
	check(E.noted("soaking experience"), "noted")
	-- against two at 0.3: the normal trade plan, no stand-back
	ctx.fight = E.fight(0.3)
	check(P3.Lane(ctx).posture == "trade", "normal for an offlane")
	-- the weak-lane carry and the recovery stand no further back than that either
	local c = carry({ time = 240, level = 4 })
	CC.mem(c).lane.pressure = 30
	local p1 = P1.Lane(c)
	check(p1.weak and p1.standOff <= CC.MaxStandOff(c) + 0.01, "weak lane in reach: " .. p1.standOff)
end

-- ================================================================================================ discipline
T["PL-DISCIPLINE every rule id in the header has a test; no Action_*, no math.random, no pings or chat"] = function()
	local f = io.open(package.searchpath and package.searchpath("bots/kl/roles/prolane", package.path) or "", "r")
	if f == nil then
		for p in package.path:gmatch("[^;]+") do
			f = io.open((p:gsub("%?", "bots/kl/roles/prolane")), "r")
			if f then break end
		end
	end
	local src = f:read("*a")
	f:close()
	check(not src:find("Action_", 1, true) and not src:find("math.random", 1, true), "no direct orders, no random")
	check(not src:find("ActionImmediate_Ping", 1, true) and not src:find("Chat", 1, true) and not src:find("act.say", 1, true), "no pings, no chat")
	local head = src:sub(1, (src:find("local U =", 1, true)))
	local names = {}
	for k in pairs(T) do names[#names + 1] = k end
	local all = table.concat(names, " ")
	for id in head:gmatch("PL%-[A-Z0-9]+") do
		check(all:find(id, 1, true) ~= nil, "no test for " .. id)
	end
end

return T
