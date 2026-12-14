-- Tests for the core role brains: one or more per decision rule (the rule ids are in the role files' headers).
-- Each test is a function; test_roles_core.py runs every one on LuaJIT 2.1 and Lua 5.1.
local E = require("roles_env")
local V = E.V
local CC = require("bots/kl/roles/cores")
local P1 = require("bots/kl/roles/pos1")
local P2 = require("bots/kl/roles/pos2")
local P3 = require("bots/kl/roles/pos3")
local K = E.K
local T = {}
local check = E.check

-- a fake ctx.act that records what a custom executor ordered
local function fakeAct(ctx)
	local log = {}
	ctx.act = {
		move = function(loc) log[#log + 1] = { "move", loc } return true end,
		safeMove = function(loc) log[#log + 1] = { "safeMove", loc } return true end,
		attack = function(u) log[#log + 1] = { "attack", u } ctx.acted = "attack" return true end,
		spells = function() return false end,
	}
	return log
end

-- ================================================================================================ the clock
T["CLOCK runes: water 2:00/4:00, power every 2:00 from 6:00, bounty every 4:00"] = function()
	local k, at = CC.NextRune(0) check(k == "bounty" and at == 0, "0:00 bounty")
	k, at = CC.NextRune(100) check(k == "water" and at == 120, "water 2:00")
	k, at = CC.NextRune(130, 12) check(k == "water" and at == 120, "grace keeps 2:00")
	k, at = CC.NextRune(200) check(k == "bounty" and at == 240 or (k == "water" and at == 240), "4:00")
	k, at = CC.NextRune(250) check(k == "power" and at == 360, "first power 6:00, got " .. k .. " " .. at)
	k, at = CC.NextRune(365) check(k == "power" and at == 480, "power 8:00")
	k, at = CC.NextRune(500) check(k == "power" and at == 600, "power 10:00")
	k, at = CC.NextRune(700) check(at == 720, "12:00 rune")
end
T["CLOCK shrines every 7:00, lotuses every 3:00"] = function()
	check(CC.NextShrine(100) == 420, "7:00")
	check(CC.NextShrine(421) == 840, "14:00")
	check(CC.NextShrine(430, 20) == 420, "grace")
	check(CC.LotusCount(170) == 0 and CC.LotusCount(190) == 1, "lotus count")
	check(CC.sec(125) == 5, "seconds in minute")
end

-- ================================================================================================ camps
T["CAMPS seen empty stay empty until the minute; 2x creeps = stacked"] = function()
	E.reset({ time = 430 })
	local c1 = E.camp(2, "medium", V(-3000, -3000, 0), 1)
	local c2 = E.camp(2, "large", V(-2000, -4000, 0), 2)
	local ctx = E.ctx({ loc = V(-3000, -3100, 0) })
	CC.SeeCamps(ctx)
	local camps = CC.Camps()
	local alive = CC.CampState(ctx, camps[1])
	check(alive == false, "seen empty this minute")
	E.T.time = 481
	ctx.t = 481
	check((CC.CampState(ctx, camps[1])) == true, "back next minute")
	-- six creeps at the large camp: stacked once
	ctx.me.loc = V(-2000, -3900, 0)
	for i = 1, 6 do E.creep(ctx, "neutral", V(-2000 + i * 20, -4000, 0)) end
	CC.SeeCamps(ctx)
	local a2, s2 = CC.CampState(ctx, camps[2])
	check(a2 and s2 == 2, "stacked x2, got " .. tostring(s2))
end
T["CAMPS a support's stack intent counts after the minute"] = function()
	E.reset({ time = 413 })
	E.camp(2, "large", V(-2000, -4000, 0), 1)
	local ctx = E.ctx({ loc = V(3000, -6000, 0) })
	E.ally(ctx, { pos = 5, loc = V(-2100, -4100, 0), intent = { kind = "stack", loc = V(-2000, -4000, 0) } })
	CC.SeeCamps(ctx)
	local c = CC.Camps()[1]
	local _, s = CC.CampState(ctx, c)
	check(s == 1, "not yet: same minute")
	ctx.t = 425 E.T.time = 425
	_, s = CC.CampState(ctx, c)
	check(s == 2, "after the minute: stacked, got " .. tostring(s))
end

-- ================================================================================================ routes
T["ROUTE takes a stacked camp first (top rating)"] = function()
	E.reset({ time = 900 })
	local a = E.camp(2, "large", V(-2000, -4000, 0), 1)
	local b = E.camp(2, "large", V(2000, -4000, 0), 2)
	local ctx = E.ctx({ loc = V(0, -4000, 0), level = 14, items = { item_bfury = 0 } })
	CC.mem(ctx).camps[2] = { stacks = 2 }
	local route = CC.Route(ctx, { lanes = {} })
	check(route[1] and route[1].camp and route[1].camp.idx == 2, "stacked camp first")
	check(#route == 2, "both camps in the route")
end
T["ROUTE avoids a camp an enemy stands at"] = function()
	E.reset({ time = 900 })
	E.camp(2, "large", V(-2000, -4000, 0), 1)
	E.camp(2, "large", V(2000, -4000, 0), 2)
	local ctx = E.ctx({ loc = V(0, -4000, 0), level = 14, items = { item_bfury = 0 } })
	E.enemy(ctx, { loc = V(2100, -4000, 0), level = 14 })
	E.enemy(ctx, { loc = V(2000, -3900, 0), level = 14 })
	local route = CC.Route(ctx, { lanes = {} })
	check(route[1] and route[1].camp.idx == 1, "the safe camp first")
end
T["ROUTE low rating notices stacks less often (same kind of mistake, more often)"] = function()
	local function share(skill)
		local n = 0
		for i = 1, 40 do
			E.reset({ time = 900 })
			E.camp(2, "large", V(-2000, -4000, 0), 1)
			E.camp(2, "large", V(2400, -4000, 0), 2)
			local ctx = E.ctx({ loc = V(0, -4000, 0), level = 14, items = { item_bfury = 0 }, skill = skill, pid = 300 + i })
			CC.mem(ctx).camps[2] = { stacks = 3 }
			local route = CC.Route(ctx, { lanes = {} })
			if route[1] and route[1].camp.idx == 2 then n = n + 1 end
		end
		return n
	end
	local hi, lo = share(1), share(0)
	check(hi >= 36, "a top player takes the stack: " .. hi)
	check(lo < hi - 8, "a low one misses it more often: " .. lo .. " vs " .. hi)
end
T["ROUTE waves on our half, not deep ones"] = function()
	E.reset({ time = 900 })
	local ctx = E.ctx({ loc = V(0, -5000, 0) })
	E.T.fronts[K.LANE_BOT] = { loc = V(5000, -4500, 0), amount = 0.9 }      -- at their base
	local route = CC.Route(ctx, { lanes = { K.LANE_BOT } })
	check(#route == 0, "deep wave skipped")
	E.T.fronts[K.LANE_BOT] = { loc = V(1000, -6000, 0), amount = 0.45 }
	route = CC.Route(ctx, { lanes = { K.LANE_BOT } })
	check(route[1] and route[1].kind == "wave", "our wave taken")
end
T["CANFARM ancients need the kit and the level"] = function()
	E.reset({ time = 1200 })
	local weak = E.ctx({ level = 6, dmg = 60, aps = 1.5 })
	check(not CC.CanFarm(weak, "ancient"), "level 6, no kit: no ancients")
	local strong = E.ctx({ level = 15, dmg = 150, aps = 0.9, items = { item_bfury = 1 } })
	check(CC.CanFarm(strong, "ancient"), "battle fury level 15: ancients")
	local hurt = E.ctx({ level = 15, dmg = 150, aps = 0.9, items = { item_bfury = 1 }, hpPct = 0.3 })
	check(not CC.CanFarm(hurt, "ancient"), "not at 30% health")
end

-- ================================================================================================ items and spikes
T["ITEMS next core item from the build; components count once built in"] = function()
	E.reset({ time = 600 })
	local ctx = E.ctx({ name = "npc_dota_hero_juggernaut", pos = 1, gold = 1000 })
	local list = CC.Build(ctx)
	check(#list >= 3, "a build")
	local name = CC.NextItem(ctx)
	check(name == list[1], "first core item next")
	-- battle fury owned: perseverance (its part) is done too
	local ctx2 = E.ctx({ name = "npc_dota_hero_juggernaut", pos = 1, gold = 1000, items = { item_bfury = 0 } })
	local n2, cost, missing, done = CC.NextItem(ctx2)
	check(n2 ~= "item_pers" and n2 ~= "item_bfury", "pers and bfury done, next " .. tostring(n2))
	check(done >= 2, "done counts both")
end
T["SPIKE a finished item or level 6 opens a window"] = function()
	E.reset({ time = 600 })
	local ctx = E.ctx({ name = "npc_dota_hero_juggernaut", pos = 1, level = 5 })
	check(CC.Spike(ctx) == nil, "no spike yet")
	ctx.me.level = 6
	E.T.time = 610
	local since, why = CC.Spike(ctx)
	check(since == 0 and why == "level 6", "level 6 spike")
	E.T.time = 700
	ctx.bot._items = { item_bfury = 0 }
	CC.mem(ctx).nextItem = nil
	since, why = CC.Spike(ctx)
	check(since == 0 and why == "item", "item spike")
end

-- ================================================================================================ fights
local function patchFight(withOdds, mine, n)
	n = n or 3
	E.patch("bots/kl/fight", "Read", function(ctx, center, radius)
		return { odds = withOdds, oddsTrue = withOdds, us = { n = n, hp = 1000 * n, dps = 100 * n, burst = 300 * n, lock = n, tower = 0 },
			them = { n = n, hp = 1000 * n, dps = 95 * n, burst = 270 * n, lock = n, tower = 0 }, ttk = {} }
	end)
	E.patch("bots/kl/fight", "Power", function(ctx, rec)
		if rec == ctx then return mine or { ehp = 1500, dps = 150, burst = 300, lock = 0 } end
		return { ehp = 1000, dps = 80, burst = 200, lock = 1 }
	end)
end
T["JOIN value is our odds with the bot minus without it"] = function()
	E.reset({ time = 1500 })
	local ctx = E.ctx({ loc = V(0, 0, 0) })
	patchFight(0.6)
	local gain, with, eta = CC.JoinValue(ctx, { loc = V(1000, 0, 0), dist = 1000 })
	E.restore()
	check(with == 0.6, "with")
	check(gain > 0.05, "the bot adds to the odds: " .. gain)
	check(eta > 2 and eta < 4, "eta by speed")
end
T["TEAMFIGHT found where an ally has enemies on it"] = function()
	E.reset({ time = 1500 })
	local ctx = E.ctx({ loc = V(0, 0, 0) })
	E.ally(ctx, { pos = 3, loc = V(3000, 3000, 0) })
	check(CC.TeamFight(ctx) == nil, "nothing")
	E.enemy(ctx, { loc = V(3300, 3000, 0) })
	local spot = CC.TeamFight(ctx)
	check(spot ~= nil and spot.enemies == 1, "fight at the ally")
end

-- ================================================================================================ aggro draw
T["AGGRO draw: hit their hero, then walk back"] = function()
	E.reset({ time = 200 })
	local ctx = E.ctx({ loc = V(0, -6000, 0) })
	ctx.base = E.BASE[2]
	E.enemy(ctx, { loc = V(250, -6000, 0) })
	E.creep(ctx, "enemy", V(200, -5950, 0)) E.creep(ctx, "enemy", V(200, -6050, 0))
	local it = CC.AggroDraw(ctx, "test")
	check(it ~= nil and it.kind == "custom", "an aggro intent")
	local log = fakeAct(ctx)
	it.act(ctx, it)
	check(log[1][1] == "attack", "first the hit")
	E.T.time = 200.5
	it.act(ctx, it)
	check(log[2] and log[2][1] == "move", "then the walk back")
	-- under their tower: never
	local ctx2 = E.ctx({ loc = V(0, -6000, 0) })
	E.enemy(ctx2, { loc = V(250, -6000, 0) })
	E.creep(ctx2, "enemy", V(200, -5950, 0)) E.creep(ctx2, "enemy", V(200, -6050, 0))
	ctx2.towers.enemy = E.unit({ loc = V(700, -6000, 0), tower = true })
	check(CC.AggroDraw(ctx2, "x") == nil, "not under their tower")
end

-- ================================================================================================ buyback, objects, exec
T["BUYBACK only when it changes the game"] = function()
	E.reset({ time = 2400 })
	local ctx = E.ctx({ loc = E.FOUNTAIN[2], gold = 5000 })
	check(not CC.Buyback(ctx, 60, 2000), "nothing happening")
	E.enemy(ctx, { loc = V(-5200, -4800, 0) })
	E.enemy(ctx, { loc = V(-5000, -5000, 0) })
	check(CC.Buyback(ctx, 60, 2000), "two enemies on our high ground")
	check(not CC.Buyback(ctx, 10, 2000), "short respawn")
	check(not CC.Buyback(ctx, 60, 6000), "no gold")
	E.reset({ time = 1000 })
	check(CC.BuybackReserve(E.ctx({}), 1500) == 0, "no reserve early")
	E.reset({ time = 2400 })
	check(CC.BuybackReserve(E.ctx({}), 1500) == 1500, "reserve late")
end
T["OBJECTS found by unit name and by knob"] = function()
	E.reset({ time = 500, knobs = { rc_obj_lotus_2_x = -5600, rc_obj_lotus_2_y = 800 } })
	E.T.lists[K.UNIT_LIST_ALL] = { E.unit({ name = "npc_dota_xp_fountain", loc = V(-4000, 2500, 0), team = 4 }), E.unit({ name = "npc_dota_creep", loc = V(0, 0, 0) }) }
	local ctx = E.ctx({ loc = V(-6000, 0, 0) })
	local s = CC.NearestObject(ctx, "shrine", ctx.me.loc, 2)
	check(s ~= nil and s.loc.x == -4000, "shrine by name, on our side")
	check(CC.NearestObject(ctx, "shrine", ctx.me.loc, 3) == nil, "not theirs")
	local l = CC.NearestObject(ctx, "lotus", ctx.me.loc)
	check(l ~= nil and l.loc.y == 800, "lotus by knob")
end
T["EXEC uses the core's executor for the kind when it has one, else the role's fallback"] = function()
	E.reset({})
	local ctx = E.ctx({})
	local used = nil
	local f = CC.Exec("rune", function() used = "fallback" return true end)
	f(ctx, {})
	local Acts = CC.mod("/kl/acts")
	if Acts and Acts.rune then check(used == nil, "core executor ran") else check(used == "fallback", "fallback ran") end
end

-- ================================================================================================ pos 1
local function laneCtx1(o)
	o = o or {}
	E.reset({ time = o.time or 240 })
	local ctx = E.ctx({ pos = 1, loc = o.loc or V(2500, -6200, 0), melee = o.melee, skill = o.skill, pid = o.pid, deaths = o.deaths, lh = o.lh, level = o.level or 4 })
	return ctx
end
T["P1-LANE last hits first, denies, no free trades as a melee carry"] = function()
	local ctx = laneCtx1()
	E.enemy(ctx, { loc = V(2900, -6100, 0), melee = true })
	local plan = P1.Lane(ctx)
	check(plan.lastHit == 1 and plan.deny >= 0.9, "last hits and denies")
	check(plan.harass < 0.2, "melee carry does not trade")
	local ctx2 = laneCtx1({ melee = false })
	E.enemy(ctx2, { loc = V(2900, -6100, 0), melee = true })
	check(P1.Lane(ctx2).harass > 0.25, "ranged carry hits melee laners")
end
T["P1-FREEZE a lane it reads as lost is held at our tower"] = function()
	local ctx = laneCtx1()
	CC.mem(ctx).lane.pressure = 40
	E.T.fronts[K.LANE_BOT].amount = 0.4
	local plan = P1.Lane(ctx)
	check(plan.equilibrium == "freeze" and plan.harass == 0, "freeze")
	check(E.noted("freeze"), "traced")
end
T["P1-GIVEUP a lost lane: the jungle (top rating notices, low often does not)"] = function()
	local ctx = laneCtx1({ time = 420, deaths = 2, lh = 10, level = 6 })
	ctx.fight = E.fight(0.2)
	E.enemy(ctx, { loc = V(2800, -6100, 0) })
	CC.mem(ctx).lane.pressure = 60
	CC.mem(ctx).lane.at = 420
	E.camp(2, "medium", V(1000, -4500, 0))
	local out = {}
	P1.Propose(ctx, out)
	check(CC.mem(ctx).leftLane ~= nil, "left the lane")
	check(E.find(out, "farm") == nil, "not farming with the enemy on it")
	ctx.foes, ctx.view = {}, {}
	out = {}
	P1.Propose(ctx, out)
	check(E.find(out, "farm") ~= nil and E.find(out, "farm").score > 0.5, "then farming instead of the lane")
	check(E.noted("lane lost"), "traced why")
	local low = 0
	for i = 1, 30 do
		local c = laneCtx1({ time = 420, deaths = 2, lh = 10, level = 6, skill = 0, pid = 500 + i })
		c.fight = E.fight(0.2)
		E.enemy(c, { loc = V(2800, -6100, 0) })
		CC.mem(c).lane.pressure = 60 CC.mem(c).lane.at = 420
		E.camp(2, "medium", V(1000, -4500, 0))
		P1.Propose(c, {})
		if CC.mem(c).leftLane ~= nil then low = low + 1 end
	end
	check(low < 20, "a low rating keeps feeding the lost lane more often: " .. low .. "/30")
end
T["P1-PUSHOUT lane enemies gone: shove for the tower"] = function()
	local ctx = laneCtx1({ time = 400 })
	E.creep(ctx, "enemy", V(3000, -6200, 0))
	local out = {}
	P1.Propose(ctx, out)
	check(E.find(out, "push") ~= nil, "push")
	check(P1.Lane(ctx).equilibrium == "push", "lane plan pushes")
	-- an enemy at the front: no
	local ctx2 = laneCtx1({ time = 400 })
	E.creep(ctx2, "enemy", V(3000, -6200, 0))
	E.enemy(ctx2, { loc = V(3100, -6200, 0) })
	local out2 = {}
	P1.Propose(ctx2, out2)
	check(E.find(out2, "push") == nil, "not with an enemy there")
end
T["P1-AGGRO the wave drifting to their tower is drawn back"] = function()
	local ctx = laneCtx1({ time = 300 })
	E.T.fronts[K.LANE_BOT].amount = 0.62
	E.enemy(ctx, { loc = V(2700, -6200, 0) })
	E.creep(ctx, "enemy", V(2600, -6150, 0)) E.creep(ctx, "enemy", V(2600, -6250, 0))
	local out = {}
	P1.Propose(ctx, out)
	check(E.find(out, "custom", "aggro") ~= nil, "aggro draw")
end
T["P1-LANESTACK a stacked camp between waves"] = function()
	local ctx = laneCtx1({ time = 400, level = 7, loc = V(1500, -6000, 0) })
	E.C.KuroKnobs.kl_pl_wavefirst = 0      -- (prolane PL-WAVEFIRST gates this trip before 10:00; tested there)
	E.enemy(ctx, { loc = V(9000, 9000, 0), live = false, lostAgo = 1 })
	E.camp(2, "large", V(1000, -4800, 0), 1)
	CC.mem(ctx).camps[1] = { stacks = 2 }
	ctx.me.dmg, ctx.me.aps = 140, 0.8
	E.ally(ctx, { pos = 5, loc = V(2900, -6200, 0) })
	E.enemy(ctx, { loc = V(3300, -6200, 0) })       -- someone at the front: no push-out
	local out = {}
	P1.Propose(ctx, out)
	check(E.find(out, "farm", "stacked") ~= nil, "takes the stack")
end
local function midCtx1(o)
	o = o or {}
	E.reset({ time = o.time or 1000 })
	local ctx = E.ctx({ pos = 1, loc = o.loc or V(0, -5000, 0), level = o.level or 13, dmg = o.dmg or 110, aps = o.aps or 1.0, items = o.items, gold = o.gold, skill = o.skill })
	return ctx
end
T["P1-FARM after the lane: a farm intent on the best step of the route"] = function()
	local ctx = midCtx1()
	E.camp(2, "large", V(-1000, -4500, 0), 1)
	E.T.fronts[K.LANE_BOT] = { loc = V(1500, -6000, 0), amount = 0.45 }
	local out = {}
	P1.Propose(ctx, out)
	local f = E.find(out, "farm")
	check(f ~= nil and f.loc ~= nil and f.data.route ~= nil, "farm with a route")
	check(#f.why < 100, "trace line short")
end
T["P1-ANCIENT ancients in the route once the kit clears them"] = function()
	local ctx = midCtx1({ level = 16, dmg = 160, aps = 0.85, items = { item_bfury = 0 } })
	E.camp(2, "ancient", V(-500, -4800, 0), 1)
	local r = P1.FarmRoute(ctx)
	check(r[1] and r[1].camp and r[1].camp.tier == "ancient", "ancients")
	local ctx2 = midCtx1({ level = 8, dmg = 70, aps = 1.4 })
	E.camp(2, "ancient", V(-500, -4800, 0), 1)
	for _, st in ipairs(P1.FarmRoute(ctx2)) do check(st.kind ~= "camp" or st.camp.tier ~= "ancient", "not without the kit") end
end
T["P1-SPACE their jungle only when the team has made space"] = function()
	local ctx = midCtx1({ time = 1300, loc = V(2000, 1000, 0) })
	E.camp(3, "large", V(2500, 1500, 0), 1)
	for _, st in ipairs(P1.FarmRoute(ctx)) do check(st.kind ~= "camp", "no space: not their jungle") end
	local ctx2 = midCtx1({ time = 1300, loc = V(2000, 1000, 0) })
	E.camp(3, "large", V(2500, 1500, 0), 1)
	for i = 1, 3 do E.enemy(ctx2, { loc = V(-6000 + i * 100, 3000, 0) }) end
	local theirs = false
	for _, st in ipairs(P1.FarmRoute(ctx2)) do if st.camp and st.camp.team == 3 then theirs = true end end
	check(theirs, "their camp with three of them shown far away")
end
T["P1-FIGHT joins a fight worth more than the farm; P1-ITEM close to an item only a decisive one"] = function()
	local ctx = midCtx1({ loc = V(0, -3000, 0) })
	E.ally(ctx, { pos = 3, loc = V(800, -2500, 0) })
	E.enemy(ctx, { loc = V(1000, -2500, 0) })
	patchFight(0.55, { ehp = 500, dps = 40, burst = 100, lock = 0 }, 5)
	local out = {}
	P1.Propose(ctx, out)
	local small = E.find(out, "fight", "join")
	E.restore()
	patchFight(0.62, { ehp = 2500, dps = 250, burst = 600, lock = 1 })
	out = {}
	P1.Propose(ctx, out)
	local big = E.find(out, "fight", "join")
	E.restore()
	check(small == nil, "a small gain: keeps farming")
	check(big ~= nil, "a real gain: joins")
	-- P1-ITEM: a fair gain (+0.21) is joined, but not with an item 300 gold away
	local function fair(goldShort)
		local c = midCtx1({ loc = V(0, -3000, 0), gold = 0 })
		local name, cost = CC.NextItem(c)
		if goldShort ~= nil then c.me.gold = math.max(0, (cost or 0) - goldShort) end
		E.ally(c, { pos = 3, loc = V(800, -2500, 0) })
		E.enemy(c, { loc = V(1000, -2500, 0) })
		patchFight(0.55, { ehp = 1100, dps = 100, burst = 250, lock = 0 }, 5)
		local o = {}
		P1.Propose(c, o)
		E.restore()
		return E.find(o, "fight", "join"), E.find(o, "farm"), name
	end
	local j1, f1 = fair(nil)
	local j2, f2, name = fair(300)
	check(name ~= nil, "has a next item")
	check(j1 ~= nil, "fair gain joined")
	check(j2 == nil, "not 300 gold from the item")
	check(f1 ~= nil and f2 ~= nil and f2.score > f1.score + 0.05, "farm score up near the item")
end
T["P1-LATE late the carry joins at a smaller gain"] = function()
	local function at(t)
		local c = midCtx1({ time = t, loc = V(0, -3000, 0) })
		E.ally(c, { pos = 3, loc = V(800, -2500, 0) })
		E.enemy(c, { loc = V(1000, -2500, 0) })
		patchFight(0.55, { ehp = 900, dps = 80, burst = 200, lock = 0 }, 5)
		local o = {}
		P1.Propose(c, o)
		E.restore()
		return E.find(o, "fight", "join")
	end
	check(at(1500) == nil, "mid game: farms")
	check(at(2500) ~= nil, "late: joins")
end
T["P1-BUYBACK the carry buys back for its high ground"] = function()
	E.reset({ time = 2600 })
	local ctx = E.ctx({ pos = 1, loc = E.FOUNTAIN[2], gold = 6000 })
	check(not P1.Buyback(ctx, 70, 2500), "nothing at stake")
	E.enemy(ctx, { loc = V(-5000, -4600, 0) }) E.enemy(ctx, { loc = V(-5200, -4900, 0) }) E.enemy(ctx, { loc = V(-4800, -5000, 0) })
	local yes, why = P1.Buyback(ctx, 70, 2500)
	check(yes and why:find("high ground", 1, true), "high ground")
end
T["P1-FIGHT far fight with a TP: teleports"] = function()
	local ctx = midCtx1({ loc = V(-5000, -6000, 0), items = { item_tpscroll = 15 } })
	E.ally(ctx, { pos = 3, loc = V(4000, 3000, 0) })
	E.enemy(ctx, { loc = V(4200, 3000, 0) })
	patchFight(0.62, { ehp = 2500, dps = 250, burst = 600, lock = 1 })
	local out = {}
	P1.Propose(ctx, out)
	E.restore()
	check(E.find(out, "tp", "join") ~= nil, "tp to the fight")
end
T["P1-SPLIT a far lane when they show elsewhere; not into three missing"] = function()
	local ctx = midCtx1({ time = 1900, loc = V(0, -5000, 0), items = { item_tpscroll = 15, item_bfury = 0, item_manta = 1 } })
	E.T.fronts[K.LANE_BOT] = { loc = V(2500, -6000, 0), amount = 0.55 }
	for i = 1, 4 do E.enemy(ctx, { loc = V(-6000, 2000 + i * 200, 0) }) end
	local out = {}
	P1.Propose(ctx, out)
	local p = E.find(out, "push", "split")
	check(p ~= nil and p.lane == K.LANE_BOT, "split bot")
	local ctx2 = midCtx1({ time = 1900, loc = V(0, -5000, 0), items = { item_tpscroll = 15, item_bfury = 0, item_manta = 1 } })
	E.T.fronts[K.LANE_BOT] = { loc = V(4500, -3500, 0), amount = 0.75 }
	E.T.fronts[K.LANE_MID] = { loc = V(2500, 2200, 0), amount = 0.75 }
	E.T.fronts[K.LANE_TOP] = { loc = V(-3000, 5500, 0), amount = 0.75 }
	for i = 1, 3 do E.enemy(ctx2, { loc = V(-6000, -2000, 0), live = false, lostAgo = 30 }) end
	E.enemy(ctx2, { loc = V(-6000, 2000, 0) })
	E.enemy(ctx2, { loc = V(-6000, 2100, 0) })
	out = {}
	P1.Propose(ctx2, out)
	check(E.find(out, "push", "split") == nil, "three missing, lanes past the river: no split")
end
T["P1 weights and stance"] = function()
	local ctx = laneCtx1()
	local w = P1.Weights(ctx)
	check(w.fight < 0.9 and w.rune < 1, "lane: no all-ins, no runes")
	ctx.me.level = 6
	CC.Spike(ctx)
	local ctx2 = midCtx1({ time = 2400 })
	check(P1.Weights(ctx2).fight > 1, "late: with the team")
	local s = P1.Stance(E.ctx({ melee = false }), nil)
	check(s.line == "back" and s.first == "damage", "ranged carry at the back")
end

-- ================================================================================================ pos 2
local function midCtx2(o)
	o = o or {}
	E.reset({ time = o.time or 100 })
	E.T.runes[K.RUNE_POWERUP_1] = V(-1600, 1100, 0)
	E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
	local ctx = E.ctx({ pos = 2, loc = o.loc or V(-300, -300, 0), level = o.level or 3, items = o.items, mods = o.mods, skill = o.skill, pid = o.pid,
		hpPct = o.hpPct, manaPct = o.manaPct, melee = o.melee })
	return ctx
end
T["P2-RUNE P2-PUSHFIRST leaves for the 2:00 water rune in time, shoving the wave first"] = function()
	local ctx = midCtx2({ time = 105 })
	check(P2.RuneIntent(ctx) == nil, "too early")
	check(CC.mem(ctx).pushUntil ~= nil, "P2-PUSHFIRST: shove before leaving")
	check(P2.Lane(ctx).equilibrium == "push", "lane plan pushes")
	E.T.time = 113 ctx.t = 113
	local it = P2.RuneIntent(ctx)
	check(it ~= nil and it.kind == "rune" and it.data.runeKind == "water", "water rune")
	check(it.loc.x == 1200, "the nearer spot")
	E.T.time = 200 ctx.t = 200
	check(P2.RuneIntent(ctx) == nil, "long gone")
end
T["P2-RUNE without a pick-up executor it does not stand at the spot after the spawn"] = function()
	local ctx = midCtx2({ time = 122, loc = V(1180, -1290, 0) })
	local it = P2.RuneIntent(ctx)
	check(it ~= nil, "rune intent")
	local Acts = CC.mod("/kl/acts")
	if Acts and Acts.rune then return end
	fakeAct(ctx)
	check(it.act(ctx, it) == false, "gives up holding")
	check(P2.RuneIntent(ctx) == nil, "done for this rune")
end
T["P2-RUNESWITCH the nearer spot is empty: the other one"] = function()
	local ctx = midCtx2({ time = 122, loc = V(1150, -1250, 0) })
	E.T.runeStatus[K.RUNE_POWERUP_2] = K.RUNE_STATUS_MISSING
	local it = P2.RuneIntent(ctx)
	check(it ~= nil and it.loc.x == -1600, "switched to the other spot")
end
T["P2-BOTTLE a bottle makes runes worth more; power runes more than water"] = function()
	local a = P2.RuneIntent(midCtx2({ time = 116 }))
	local b = P2.RuneIntent(midCtx2({ time = 116, items = { item_bottle = 2 } }))
	check(a and b and b.score > a.score, "bottle")
	local c = P2.RuneIntent(midCtx2({ time = 356 }))
	check(c and c.data.runeKind == "power" and c.score > a.score, "power rune")
end
T["P2-RUNE low rating forgets runes far more often"] = function()
	local n = 0
	for i = 1, 40 do
		if P2.RuneIntent(midCtx2({ time = 116, skill = 0, pid = 700 + i })) ~= nil then n = n + 1 end
	end
	check(n < 25, "Herald-level mids miss many runes: " .. n .. "/40")
	local m = 0
	for i = 1, 20 do
		if P2.RuneIntent(midCtx2({ time = 116, skill = 1, pid = 800 + i })) ~= nil then m = m + 1 end
	end
	check(m >= 18, "top mids take them: " .. m .. "/20")
end
T["P2-RUNE not when the spot is a trap or the bot is low"] = function()
	local ctx = midCtx2({ time = 116 })
	E.enemy(ctx, { loc = V(1250, -1300, 0), level = 9 })
	E.enemy(ctx, { loc = V(1300, -1250, 0), level = 9 })
	E.enemy(ctx, { loc = V(1100, -1350, 0), level = 9 })
	check(P2.RuneIntent(ctx) == nil, "three enemies at the rune")
	check(P2.RuneIntent(midCtx2({ time = 116, hpPct = 0.2 })) == nil, "low health")
end
local function gankFight()
	E.patch("bots/kl/fight", "Power", function(ctx, rec)
		if rec == ctx then return { ehp = 1500, dps = 100, burst = 600, lock = 2 } end
		if rec.enemy then return { ehp = 800, dps = 60, burst = 200, lock = 1 } end
		return { ehp = 900, dps = 80, burst = 200, lock = 0.5 }
	end)
end
T["P2-GANK a side-lane kill after level 6"] = function()
	local ctx = midCtx2({ time = 500, level = 7 })
	E.C.KuroKnobs.kl_pl_rotate = 0          -- the rotation gate (prolane PL-AFTER) has its own tests
	E.ally(ctx, { pos = 1, loc = V(2800, -6000, 0) })
	local v = E.enemy(ctx, { loc = V(3000, -6200, 0), name = "npc_dota_hero_lion" })
	gankFight()
	local it = P2.GankIntent(ctx)
	E.restore()
	check(it ~= nil and it.kind == "gank" and it.target == v, "gank the lion")
	check(it.data.with and #it.data.with == 1, "with the carry")
	check(it.why:find("lion", 1, true) ~= nil, "trace names the target")
end
T["P2-SPIKE no window before 6 without a rune or an item; a haste rune opens it"] = function()
	local ctx = midCtx2({ time = 300, level = 4 })
	E.C.KuroKnobs.kl_pl_rotate = 0          -- prolane: no rotation before 6 at all (PL-AFTER tests)
	E.ally(ctx, { pos = 1, loc = V(2800, -6000, 0) })
	E.enemy(ctx, { loc = V(3000, -6200, 0) })
	gankFight()
	local none = P2.GankIntent(ctx)
	local ctx2 = midCtx2({ time = 300, level = 4, mods = { modifier_rune_haste = true } })
	E.C.KuroKnobs.kl_pl_rotate = 0
	E.ally(ctx2, { pos = 1, loc = V(2800, -6000, 0) })
	E.enemy(ctx2, { loc = V(3000, -6200, 0) })
	local it = P2.GankIntent(ctx2)
	E.restore()
	check(none == nil, "no window at level 4")
	check(it ~= nil and it.why:find("haste", 1, true) ~= nil, "haste rune gank")
end
T["P2-GANK not on a target it cannot kill; shove first when their wave is on ours"] = function()
	local ctx = midCtx2({ time = 500, level = 7 })
	E.enemy(ctx, { loc = V(3000, -6200, 0) })
	E.patch("bots/kl/fight", "Power", function(c, rec)
		if rec == c then return { ehp = 900, dps = 40, burst = 150, lock = 0 } end
		return { ehp = 2500, dps = 80, burst = 200, lock = 1 }
	end)
	local no = P2.GankIntent(ctx)
	E.restore()
	check(no == nil, "no kill: no gank")
	local ctx2 = midCtx2({ time = 500, level = 7 })
	E.ally(ctx2, { pos = 1, loc = V(2800, -6000, 0) })
	E.enemy(ctx2, { loc = V(3000, -6200, 0) })
	for i = 1, 3 do E.creep(ctx2, "enemy", V(-400 + i * 30, -400, 0)) end
	E.T.fronts[K.LANE_MID].amount = 0.38
	gankFight()
	local first = P2.GankIntent(ctx2)
	E.restore()
	check(first == nil and CC.mem(ctx2).pushUntil ~= nil, "shove first")
end
T["P2-TEMPO after a kill near their tower: the tower"] = function()
	local ctx = midCtx2({ time = 600, level = 8, loc = V(500, 500, 0) })
	ctx.towers.enemy = E.unit({ loc = V(1200, 1100, 0), tower = true })
	E.ally(ctx, { pos = 4, loc = V(600, 600, 0) })
	ctx.W.events = { { t = 595, kind = "death", loc = V(900, 800, 0) } }
	local it = P2.TempoIntent(ctx)
	check(it ~= nil and it.kind == "push", "push the tower")
	ctx.W.events = { { t = 560, kind = "death", loc = V(900, 800, 0) } }
	check(P2.TempoIntent(ctx) == nil, "not after the moment")
end
T["P2-LOST P2-LANE a lost mid plays safe; a ranged mid trades hard against melee"] = function()
	local ctx = midCtx2({ time = 300 })
	CC.mem(ctx).lane.pressure = 45
	E.enemy(ctx, { loc = V(200, 200, 0) })
	ctx.fight = E.fight(0.2)
	local plan = P2.Lane(ctx)
	check(plan.posture == "safe" and plan.harass < 0.1 and plan.lastHit == 1 and plan.standOff <= CC.MaxStandOff(ctx), "safe, in last-hit reach")
	-- (review 14) pressure held, but the read now is not lost: the normal plan
	ctx.fight = E.fight(0.45)
	check(P2.Lane(ctx).posture ~= "safe", "not really lost")
	local ctx2 = midCtx2({ time = 300, melee = false })
	E.enemy(ctx2, { loc = V(0, 0, 0), melee = true })
	check(P2.Lane(ctx2).harass > 0.5, "ranged vs melee mid trades hard")
end
T["P2-FIGHT the mid joins at a smaller gain than the carry"] = function()
	E.reset({ time = 1200 })
	local function run(mod, pos)
		E.reset({ time = 1200 })
		local ctx = E.ctx({ pos = pos, loc = V(0, -3000, 0), level = 13 })
		E.ally(ctx, { pos = 3, loc = V(800, -2500, 0) })
		E.enemy(ctx, { loc = V(1000, -2500, 0) })
		patchFight(0.55, { ehp = 900, dps = 80, burst = 200, lock = 0 }, 5)
		local out = {}
		mod.Propose(ctx, out)
		E.restore()
		return E.find(out, "fight", "join")
	end
	check(run(P2, 2) ~= nil, "mid joins")
	check(run(P1, 1) == nil, "carry keeps farming")
end
T["P2-FARM mid wave and camps after the lane"] = function()
	local ctx = midCtx2({ time = 1000, level = 12 })
	E.T.fronts[K.LANE_MID] = { loc = V(-800, -800, 0), amount = 0.45 }
	local out = {}
	P2.Propose(ctx, out)
	local f = E.find(out, "farm")
	check(f ~= nil and f.lane == K.LANE_MID, "mid wave")
end

-- ================================================================================================ pos 3
local function offCtx(o)
	o = o or {}
	E.reset({ time = o.time or 300, knobs = o.knobs })
	local ctx = E.ctx({ pos = 3, loc = o.loc or V(-6150, 100, 0), level = o.level or 5, hpPct = o.hpPct, manaPct = o.manaPct, items = o.items,
		name = o.name or "npc_dota_hero_axe", skill = o.skill })
	return ctx
end
local function frozen(ctx)
	ctx.towers.enemy = E.unit({ loc = V(-6200, 2000, 0), tower = true })
	E.creep(ctx, "enemy", V(-6200, 1200, 0))
end
T["P3-LANE pressure when winning, P3-SOAK experience when losing"] = function()
	local ctx = offCtx()
	E.enemy(ctx, { loc = V(-6100, 400, 0) })
	ctx.fight = E.fight(0.7)
	local plan = P3.Lane(ctx)
	check(plan.posture == "zone" and plan.harass > 0.4, "zone")
	ctx.fight = E.fight(0.3)
	plan = P3.Lane(ctx)
	-- (review 14) soaking keeps every last hit in reach
	check(plan.posture == "safe" and plan.lastHit == 1 and plan.standOff <= CC.MaxStandOff(ctx) and plan.standOff > 0, "soak")
	ctx.fight = E.fight(0.5)
	check(P3.Lane(ctx).posture == "trade", "even: trade")
end
T["P3-AGGRO a wave at their tower is drawn out"] = function()
	local ctx = offCtx()
	ctx.fight = E.fight(0.5)
	frozen(ctx)
	E.enemy(ctx, { loc = V(-6150, 350, 0) })
	E.creep(ctx, "enemy", V(-6200, 300, 0)) E.creep(ctx, "enemy", V(-6100, 250, 0))
	local out = {}
	P3.Propose(ctx, out)
	check(E.find(out, "custom", "aggro") ~= nil, "aggro draw")
end
T["P3-PULL our camp at x:15 when frozen and zoned"] = function()
	local ctx = offCtx({ time = 435 })
	E.C.KuroKnobs.kl_pl_wavefirst = 0      -- (prolane PL-WAVEFIRST gates this trip before 10:00; tested there)
	ctx.fight = E.fight(0.3)
	E.enemy(ctx, { loc = V(-6100, 900, 0) })
	frozen(ctx)
	E.camp(2, "medium", V(-4800, 1500, 0), 1)
	local out = {}
	P3.Propose(ctx, out)
	local p = E.find(out, "pull")
	check(p ~= nil and p.data.camp.idx == 1, "pull")
	-- the role's own fallback executor (the core's acts.pull runs in games; it is tested in the arena)
	local log = fakeAct(ctx)
	P3.PullFallback(ctx, p)
	check(log[1][1] == "safeMove", "walks to the camp")
	ctx.me.loc = V(-4900, 1450, 0)
	E.creep(ctx, "neutral", V(-4800, 1500, 0))
	P3.PullFallback(ctx, p)
	check(log[2][1] == "attack", "hits a neutral")
	P3.PullFallback(ctx, p)
	check(log[3][1] == "move", "leads it to the lane")
	local ctx2 = offCtx({ time = 450 })
	ctx2.fight = E.fight(0.3)
	E.enemy(ctx2, { loc = V(-6100, 900, 0) })
	frozen(ctx2)
	E.camp(2, "medium", V(-4800, 1500, 0), 1)
	local o2 = {}
	P3.Propose(ctx2, o2)
	check(E.find(o2, "pull") == nil, "not at x:30")
end
T["P3-SHRINE our Wisdom Shrine at 7:00"] = function()
	local ctx = offCtx({ time = 412, knobs = { rc_obj_shrine_2_x = -4000, rc_obj_shrine_2_y = 2500 } })
	E.C.KuroKnobs.kl_pl_wavefirst = 0      -- (prolane PL-WAVEFIRST gates this trip before 10:00; tested there)
	local out = {}
	P3.Propose(ctx, out)
	local s = E.find(out, "custom", "shrine")
	check(s ~= nil and s.loc.x == -4000, "goes to the shrine")
	local ctx2 = offCtx({ time = 500, knobs = { rc_obj_shrine_2_x = -4000, rc_obj_shrine_2_y = 2500 } })
	local o2 = {}
	P3.Propose(ctx2, o2)
	check(E.find(o2, "custom", "shrine") == nil, "not between shrines")
end
T["P3-LOTUS the pool when hurt"] = function()
	local ctx = offCtx({ time = 400, hpPct = 0.4, knobs = { rc_obj_lotus_2_x = -5600, rc_obj_lotus_2_y = 800 } })
	E.C.KuroKnobs.kl_pl_wavefirst = 0      -- (prolane PL-WAVEFIRST gates this trip before 10:00; tested there)
	local out = {}
	P3.Propose(ctx, out)
	local l = E.find(out, "custom", "lotus")
	check(l ~= nil, "lotus")
	local ctx2 = offCtx({ time = 400, hpPct = 0.95, knobs = { rc_obj_lotus_2_x = -5600, rc_obj_lotus_2_y = 800 } })
	local o2 = {}
	P3.Propose(ctx2, o2)
	check(E.find(o2, "custom", "lotus") == nil, "not when healthy")
	local ctx3 = offCtx({ time = 150, hpPct = 0.4, knobs = { rc_obj_lotus_2_x = -5600, rc_obj_lotus_2_y = 800 } })
	local o3 = {}
	P3.Propose(ctx3, o3)
	check(E.find(o3, "custom", "lotus") == nil, "no lotus before 3:00")
end
T["P3-SPACE pushes the lane away from our carry; not into the fog"] = function()
	local ctx = offCtx({ time = 900, level = 11, loc = V(-3000, 0, 0) })
	E.ally(ctx, { pos = 1, loc = V(3000, -6200, 0) })
	local out = {}
	P3.Propose(ctx, out)
	local p = E.find(out, "push", "space")
	check(p ~= nil and p.lane == K.LANE_TOP, "top, away from the carry at bot")
	local ctx2 = offCtx({ time = 900, level = 11, loc = V(-3000, 0, 0) })
	E.ally(ctx2, { pos = 1, loc = V(3000, -6200, 0) })
	E.T.fronts[K.LANE_TOP] = { loc = V(-2000, 5800, 0), amount = 0.7 }
	E.T.fronts[K.LANE_MID] = { loc = V(1500, 1500, 0), amount = 0.7 }
	E.T.fronts[K.LANE_BOT] = { loc = V(5800, -2000, 0), amount = 0.7 }
	for i = 1, 3 do E.enemy(ctx2, { loc = V(0, 0, 0), live = false, lostAgo = 30 }) end
	local o2 = {}
	P3.Propose(ctx2, o2)
	check(E.find(o2, "push", "space") == nil, "three missing, past the river: no")
end
T["P3-TORMENTOR from 15:00 with allies near"] = function()
	local ctx = offCtx({ time = 1000, level = 14, loc = V(-4000, -6000, 0) })
	E.T.lists[K.UNIT_LIST_ALL] = { E.unit({ name = "npc_dota_miniboss", loc = V(-3000, -7000, 0), team = 4 }) }
	E.ally(ctx, { pos = 4, loc = V(-3500, -6500, 0) })
	E.ally(ctx, { pos = 5, loc = V(-3400, -6600, 0) })
	local out = {}
	P3.Propose(ctx, out)
	check(E.find(out, "custom", "tormentor") ~= nil, "tormentor")
	local ctx2 = offCtx({ time = 800, level = 12, loc = V(-4000, -6000, 0) })
	E.T.lists[K.UNIT_LIST_ALL] = { E.unit({ name = "npc_dota_miniboss", loc = V(-3000, -7000, 0), team = 4 }) }
	E.ally(ctx2, { pos = 4, loc = V(-3500, -6500, 0) })
	E.ally(ctx2, { pos = 5, loc = V(-3400, -6600, 0) })
	local o2 = {}
	P3.Propose(ctx2, o2)
	check(E.find(o2, "custom", "tormentor") == nil, "not before 15:00")
end
T["P3-OUTPOST theirs on the way, never ours"] = function()
	local ctx = offCtx({ time = 1200, level = 14, loc = V(0, 2000, 0) })
	E.T.outposts = { E.unit({ name = "npc_dota_watch_tower", loc = V(500, 2500, 0), team = 3 }) }
	local out = {}
	P3.Propose(ctx, out)
	check(E.find(out, "custom", "outpost") ~= nil, "take it")
	local ctx2 = offCtx({ time = 1200, level = 14, loc = V(0, 2000, 0) })
	E.T.outposts = { E.unit({ name = "npc_dota_watch_tower", loc = V(500, 2500, 0), team = 2 }) }
	local o2 = {}
	P3.Propose(ctx2, o2)
	check(E.find(o2, "custom", "outpost") == nil, "ours: no")
end
T["P3-INIT initiates with the tools, else follows; P3-FIGHT joins readily"] = function()
	check(P3.Stance(offCtx({ name = "npc_dota_hero_axe" }), nil).first == "init", "axe call: init")
	check(P3.Stance(offCtx({ name = "npc_dota_hero_juggernaut" }), nil).first == "follow", "no tools: follow")
	check(P3.Stance(offCtx({ name = "npc_dota_hero_juggernaut", items = { item_blink = 0 } }), nil).first == "init", "blink: init")
	E.reset({ time = 1200 })
	local ctx = E.ctx({ pos = 3, loc = V(0, -3000, 0), level = 13 })
	E.ally(ctx, { pos = 1, loc = V(800, -2500, 0) })
	E.enemy(ctx, { loc = V(1000, -2500, 0) })
	patchFight(0.52, { ehp = 800, dps = 60, burst = 150, lock = 0.5 })
	local out = {}
	P3.Propose(ctx, out)
	E.restore()
	check(E.find(out, "fight", "join") ~= nil, "joins")
end

-- ================================================================================================ all roles
-- A sweep over the whole game for each role: no errors, every intent well formed, short trace lines, scores in range.
T["ALL roles: a sweep of the game clock gives well-formed intents"] = function()
	for _, R in ipairs({ P1, P2, P3 }) do
		for t = -60, 3600, 45 do
			E.reset({ time = t, knobs = { rc_obj_shrine_2_x = -4000, rc_obj_shrine_2_y = 2500, rc_obj_lotus_2_x = -5600, rc_obj_lotus_2_y = 800 } })
			E.T.runes[K.RUNE_POWERUP_1] = V(-1600, 1100, 0)
			E.T.runes[K.RUNE_POWERUP_2] = V(1200, -1300, 0)
			E.camp(2, "small", V(-2000, -4000, 0)) E.camp(2, "ancient", V(-500, -4800, 0)) E.camp(3, "large", V(2500, 1500, 0))
			for _, skill in ipairs({ 0, 0.5 }) do
				local ctx = E.ctx({ pos = R.pos, loc = V(-1000 + (t % 7) * 300, -2000, 0), level = math.min(25, 1 + math.floor(math.max(0, t) / 120)),
					skill = skill, hpPct = 0.3 + (t % 5) * 0.15, items = { item_tpscroll = 15 } })
				ctx.fight = E.fight(0.3 + (t % 3) * 0.2)
				E.enemy(ctx, { loc = V(-800, -1800, 0) })
				E.enemy(ctx, { loc = V(3000, 3000, 0), live = false, lostAgo = 20 })
				E.ally(ctx, { pos = 1, loc = V(2000, -6000, 0) })
				E.creep(ctx, "enemy", V(-900, -1900, 0)) E.creep(ctx, "enemy", V(-950, -1950, 0))
				local out = {}
				R.Propose(ctx, out)
				for _, it in ipairs(out) do
					check(type(it.kind) == "string", "kind")
					check(type(it.score) == "number" and it.score >= 0 and it.score <= 1, "score " .. tostring(it.score))
					check(it.src == "role", "src")
					check(type(it.why) == "string" and #it.why < 100, "why")
					check(it.ttl ~= nil and it.ttl > 0, "ttl")
					if it.kind == "custom" then check(type(it.act) == "function", "custom has act") end
					if it.kind == "farm" or it.kind == "rune" or it.kind == "pull" then check(it.loc ~= nil, it.kind .. " has loc") end
				end
				local plan = R.Lane(ctx)
				check(plan.lastHit >= 0 and plan.lastHit <= 1 and plan.harass >= 0 and plan.harass <= 1, "plan ranges")
				local w = R.Weights(ctx)
				for k, v in pairs(w) do check(v > 0.3 and v < 1.6, "weight " .. k) end
			end
		end
	end
end
T["ALL roles: interface functions present"] = function()
	for _, R in ipairs({ P1, P2, P3 }) do
		for _, f in ipairs({ "Propose", "Lane", "FarmRoute", "Weights", "Stance", "Buyback" }) do
			check(type(R[f]) == "function", f)
		end
	end
	check(P1.pos == 1 and P2.pos == 2 and P3.pos == 3, "pos")
end

return T
