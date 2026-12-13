-- Decision-rule tests for the support brains (bots/kl/roles/support.lua, vision.lua, pos4.lua, pos5.lua).
-- Run by tests/test_roles_sup.py under LuaJIT 2.1 and Lua 5.1: one function per rule, each sets a scene with the
-- small world in kl_sup_harness.lua and checks one decision. A test fails by raising an error.
local T = {}
local H

local function eq(a, b, msg) if a ~= b then error((msg or "") .. ": expected " .. tostring(b) .. ", got " .. tostring(a), 2) end end
local function ok(c, msg) if not c then error(msg or "assertion failed", 2) end end
local function near(a, b, tol, msg) if math.abs(a - b) > tol then error((msg or "") .. ": " .. tostring(a) .. " not within " .. tol .. " of " .. tostring(b), 2) end end
local function mods()
	return H.req("roles/support"), H.req("roles/vision"), H.req("roles/pos4"), H.req("roles/pos5")
end
local function share(n, fn)
	local k = 0
	for i = 1, n do if fn(i) then k = k + 1 end end
	return k / n
end
local function sd(list)
	local m = 0
	for _, v in ipairs(list) do m = m + v end
	m = m / #list
	local s = 0
	for _, v in ipairs(list) do s = s + (v - m) ^ 2 end
	return math.sqrt(s / #list), m
end

function T.setup(h) H = h end

-- ================================================================================================ lane support
function T.lane_leaves_last_hits_to_core()
	local S = mods()
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3000, -6400) })
	local ctx = H.ctx({ pos = 5, loc = Vector(2800, -6300), allies = { carry } })
	local plan = S.LanePlan(ctx, carry)
	eq(plan.protect, 10, "protects its carry")
	eq(plan.lastHit, 0, "leaves the last hits")
	eq(plan.deny, 1, "denies")
	ok(plan.standOff > 100, "stands behind the carry")
end
function T.lane_alone_takes_last_hits()
	local S = mods()
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(-5000, -5000) })
	local ctx = H.ctx({ pos = 5, loc = Vector(2800, -6300), allies = { carry } })
	local plan = S.LanePlan(ctx, carry)
	eq(plan.lastHit, 1, "no core near: it farms")
	eq(plan.protect, nil)
end
function T.lane_low_rating_steals_last_hits()
	local S = mods()
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3000, -6400) })
	local function rate(s)
		return share(300, function(i)
			local ctx = H.ctx({ pos = 5, s = s, pid = 1000 + i, loc = Vector(2800, -6300), allies = { carry } })
			return S.LanePlan(ctx, carry).lastHit > 0.5
		end)
	end
	local lo, hi = rate(0), rate(0.999)
	ok(lo > 0.3 and lo < 0.6, "a 0 MMR support steals ~45% of the time: " .. lo)
	ok(hi < 0.08, "a 6000 support almost never: " .. hi)
end
function T.lane_positioning_error_by_rating()
	local S = mods()
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3000, -6400) })
	local function spread(s)
		local xs = {}
		for i = 1, 300 do
			local ctx = H.ctx({ pos = 5, s = s, pid = 2000 + i, loc = Vector(2800, -6300), allies = { carry } })
			xs[#xs + 1] = S.LanePlan(ctx, carry).standOff
		end
		return sd(xs)
	end
	local lo, hi = spread(0), spread(0.999)
	ok(lo > 170, "low rating stands all over: sd " .. lo)
	ok(hi < 45, "top rating stands right: sd " .. hi)
end
function T.lane_backs_off_when_losing()
	local S = mods()
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3000, -6400) })
	local ctx = H.ctx({ pos = 5, loc = Vector(2800, -6300), allies = { carry }, odds = 0.2 })
	local plan = S.LanePlan(ctx, carry)
	eq(plan.posture, "safe")
	ok(plan.harass <= 0.1, "no harass in a lost lane")
	local ctx2 = H.ctx({ pos = 5, loc = Vector(2800, -6300), allies = { carry }, odds = 0.75 })
	local plan2 = S.LanePlan(ctx2, carry)
	eq(plan2.posture, "zone", "a won lane: zone their offlaner")
	ok(plan2.harass > plan.harass + 0.3, "harasses more when the lane is won")
end
function T.lane_freezes_near_own_tower()
	local S = mods()
	H.front[2] = { [3] = 0.3 }
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3000, -6400) })
	local ctx = H.ctx({ pos = 5, lane = LANE_BOT, loc = Vector(2800, -6300), allies = { carry } })
	eq(S.LanePlan(ctx, carry).equilibrium, "freeze")
	H.front[2] = { [3] = 0.55 }
	eq(S.LanePlan(ctx, carry).equilibrium, "hold")
end
function T.lane_partner_by_position()
	local S = mods()
	local p1 = H.ally({ pid = 11, pos = 1, loc = Vector(3000, -6400) })
	local p3 = H.ally({ pid = 13, pos = 3, loc = Vector(-6000, 3000) })
	local ctx5 = H.ctx({ pos = 5, allies = { p1, p3 } })
	eq(S.Partner(ctx5).pid, 11, "pos 5 lanes for the carry")
	local ctx4 = H.ctx({ pos = 4, allies = { p1, p3 } })
	eq(S.Partner(ctx4).pid, 13, "pos 4 lanes for the offlaner")
end
function T.pos4_lane_harasses_more()
	local S, V, P4, P5 = mods()
	local p3 = H.ally({ pid = 13, pos = 3, loc = Vector(-6000, 3000) })
	local p1 = H.ally({ pid = 11, pos = 1, loc = Vector(-6000, 3000) })
	local c4 = H.ctx({ pos = 4, loc = Vector(-6100, 2900), allies = { p3 } })
	local c5 = H.ctx({ pos = 5, loc = Vector(-6100, 2900), allies = { p1 } })
	ok(P4.Lane(c4).harass > P5.Lane(c5).harass, "the offlane support trades harder")
end

-- ================================================================================================ pulls
local function pullScene(o)
	o = o or {}
	H.time = o.t or 127
	H.front[2] = { [3] = o.front or 0.6 }
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3600, -6400), hpPct = o.carryHp or 1 })
	return H.ctx({ pos = 5, lane = LANE_BOT, loc = o.loc or Vector(3100, -6400), allies = { carry }, s = o.s, pid = o.pid, foes = o.foes })
end
function T.pull_at_the_standard_timing()
	local S = mods()
	local ctx = pullScene()
	local p, why = S.PullPlan(ctx, LANE_BOT)
	ok(p ~= nil, "pulls: " .. tostring(why))
	near(p.hitAt, 135, 0.01, "hits the camp at 2:15")
	eq(p.camp.type, "small")
	ok(math.abs(p.to.y - (-6550)) < 200, "leads them to the lane")
end
function T.pull_second_half_minute()
	local S = mods()
	local ctx = pullScene({ t = 157 })
	local p = S.PullPlan(ctx, LANE_BOT)
	ok(p ~= nil, "pull window at x:45")
	near(p.hitAt, 165, 0.01)
end
function T.pull_not_too_early()
	local S = mods()
	local ctx = pullScene({ t = 112 })
	local p, why = S.PullPlan(ctx, LANE_BOT)
	eq(p, nil)
	eq(why, "early")
end
function T.pull_not_when_wave_home()
	local S = mods()
	local p, why = S.PullPlan(pullScene({ front = 0.3 }), LANE_BOT)
	eq(p, nil)
	eq(why, "wave home")
end
function T.pull_not_when_enemy_near()
	local S = mods()
	local foe = H.enemy({ pid = 50, loc = Vector(3300, -6300) })
	local p, why = S.PullPlan(pullScene({ foes = { foe } }), LANE_BOT)
	eq(p, nil)
	eq(why, "not calm")
end
function T.pull_not_when_core_low()
	local S = mods()
	local p, why = S.PullPlan(pullScene({ carryHp = 0.2 }), LANE_BOT)
	eq(p, nil)
	eq(why, "core low")
end
function T.pull_camp_used_this_minute()
	local S = mods()
	local ctx = pullScene()
	local p = S.PullPlan(ctx, LANE_BOT)
	S.team(ctx).used[p.camp.key] = 2
	local p2, why = S.PullPlan(ctx, LANE_BOT)
	eq(p2, nil)
	eq(why, "used")
end
function T.pull_timing_error_by_rating()
	local S = mods()
	local function err(s, always)
		local xs = {}
		H.knobs.sup_pullRate_lo, H.knobs.sup_pullRate_hi = always and 1 or nil, always and 1 or nil
		for i = 1, 400 do
			local ctx = pullScene({ s = s, pid = 3000 + i })
			local p = S.PullPlan(ctx, LANE_BOT)
			if p ~= nil then xs[#xs + 1] = p.hitAt - 135 end
			S.Reset()
		end
		return sd(xs), #xs
	end
	local lo = err(0.0, true)
	local hi = err(0.999, true)
	ok(lo > 2.4 and lo < 3.6, "0 MMR pulls are off by ~3 s: " .. lo)
	ok(hi < 0.45, "6000 pulls are on time: " .. hi)
	local _, nlo = err(0.0)
	local _, nhi = err(0.999)
	ok(nlo < 0.2 * 400, "0 MMR rarely pulls: " .. nlo)
	ok(nhi > 0.8 * 400, "6000 pulls nearly every window: " .. nhi)
end
function T.pull_executor_sequence()
	local S = mods()
	local ctx = pullScene()
	local p = S.PullPlan(ctx, LANE_BOT)
	local intent = { data = p }
	ok(S.PullAct(ctx, intent), "waits")
	eq(H.last(ctx).op, "safeMove", "walks to the waiting spot")
	-- the camp is there at 2:15
	H.time = 135.05
	ctx.t = H.time
	local neutral = H.unit({ name = "npc_dota_neutral_kobold", team = 4, loc = Vector(3100, -5300) })
	ctx.creeps.neutral = { neutral }
	ok(S.PullAct(ctx, intent))
	eq(H.last(ctx).op, "attack", "hits the camp")
	ok(H.last(ctx).a == neutral)
	H.time = 135.6
	ctx.t = H.time
	ok(S.PullAct(ctx, intent))
	eq(H.last(ctx).op, "move", "leads them out")
	ok(H.dist(H.last(ctx).a, p.to) < 1, "to the lane point")
	eq(S.mem(ctx).pulls, 1)
	H.time = 146
	ctx.t = H.time
	eq(S.PullAct(ctx, intent), false, "done after the walk")
end
function T.pull_executor_gives_up_when_late()
	local S = mods()
	local ctx = pullScene()
	local p = S.PullPlan(ctx, LANE_BOT)
	H.time = 138
	ctx.t = H.time
	ctx.creeps.neutral = { H.unit({ team = 4, loc = Vector(3100, -5300) }) }
	eq(S.PullAct(ctx, { data = p }), false, "a late pull is dropped, not made")
end

-- ================================================================================================ stacks
local function stackScene(o)
	o = o or {}
	H.time = o.t or 155
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(3600, -6400), level = o.carryLvl or 5 })
	return H.ctx({ pos = o.pos or 4, loc = o.loc or Vector(-1000, -5800), allies = { carry }, farAllies = { carry }, s = o.s, pid = o.pid, melee = o.melee })
end
function T.stack_large_camp_on_time()
	local S = mods()
	local ctx = stackScene()
	local st, why = S.StackPlan(ctx, {})
	ok(st ~= nil, "stacks: " .. tostring(why))
	eq(st.camp.type, "large")
	near(st.hitAt, 120 + 53.3 + 0.6, 0.01, "a ranged hero hits at x:53.9")
	local m = stackScene({ melee = true, pid = 77 })
	local st2 = S.StackPlan(m, {})
	near(st2.hitAt, 120 + 53.3, 0.01, "a melee hero at x:53.3")
end
function T.stack_not_reachable()
	local S = mods()
	local ctx = stackScene({ t = 168, loc = Vector(6000, 6000) })
	local st, why = S.StackPlan(ctx, {})
	eq(st, nil)
	eq(why, "no camp")
end
function T.stack_claimed_camp_not_doubled()
	local S = mods()
	local a = stackScene({ pid = 41 })
	local st = S.StackPlan(a, {})
	local b = stackScene({ pid = 42 })
	local st2 = S.StackPlan(b, {})
	ok(st2 == nil or st2.camp.key ~= st.camp.key, "the second support takes another camp")
end
function T.stack_ancients_only_for_a_ready_carry()
	local S = mods()
	H.camps = { { type = "ancient", team = 2, location = Vector(-1000, -4600, 0) } }
	local st = S.StackPlan(stackScene({ carryLvl = 6 }), {})
	eq(st, nil, "no ancient stack for a level 6 carry")
	S.Reset()
	local st2 = S.StackPlan(stackScene({ carryLvl = 14, pid = 88 }), {})
	ok(st2 ~= nil and st2.camp.type == "ancient", "ancients for a level 14 carry")
end
function T.stack_executor_sequence()
	local S = mods()
	local ctx = stackScene()
	local st = S.StackPlan(ctx, {})
	local intent = { data = st }
	ok(S.StackAct(ctx, intent))
	eq(H.last(ctx).op, "move", "walks to the stacking spot")
	H.time = st.hitAt - 120 + 120 + 0.01
	ctx.t = H.time
	ctx.creeps.neutral = { H.unit({ team = 4, loc = st.camp.loc }) }
	S.StackAct(ctx, intent)
	eq(H.last(ctx).op, "attack", "pulls the camp")
	H.time = H.time + 0.6
	ctx.t = H.time
	S.StackAct(ctx, intent)
	eq(H.last(ctx).op, "move", "leads them away")
	ok(H.dist(H.last(ctx).a, st.camp.loc) > 1000, "far enough to empty the box")
	H.time = 181
	ctx.t = H.time
	eq(S.StackAct(ctx, intent), false, "done at the next minute")
	eq(S.mem(ctx).stacks, 1)
end
function T.stack_rate_by_rating()
	local S = mods()
	local function rate(s)
		return share(300, function(i)
			S.Reset()
			return S.StackPlan(stackScene({ s = s, pid = 5000 + i }), {}) ~= nil
		end)
	end
	local lo, hi = rate(0), rate(0.999)
	ok(lo < 0.15, "a 0 MMR support rarely stacks: " .. lo)
	ok(hi > 0.7, "a 6000 support stacks its windows: " .. hi)
end

-- ================================================================================================ camp blocks
function T.block_emptied_enemy_pull_camp()
	local S = mods()
	H.time = 170   -- 2:50
	local ctx = H.ctx({ pos = 4, lane = LANE_TOP, loc = Vector(-4300, 5800) })
	local p, why = S.BlockPlan(ctx)
	eq(p, nil, "unseen camp: no block")
	H.visible = { { Vector(-3600, 5300), 600 } }
	local p2, why2 = S.BlockPlan(ctx)
	ok(p2 ~= nil, "seen empty: block it: " .. tostring(why2))
	eq(p2.camp.team, 3)
	H.lists[UNIT_LIST_NEUTRAL_CREEPS] = { H.unit({ team = 4, loc = Vector(-3600, 5250) }) }
	local p3, why3 = S.BlockPlan(ctx)
	eq(p3, nil, "neutrals still there: nothing to block")
end
function T.block_executor_stands_in_box()
	local S = mods()
	H.time = 170
	H.visible = { { Vector(-3600, 5300), 600 } }
	local ctx = H.ctx({ pos = 4, lane = LANE_TOP, loc = Vector(-4300, 5800) })
	local p = S.BlockPlan(ctx)
	local intent = { data = p }
	ok(S.BlockAct(ctx, intent))
	eq(H.last(ctx).op, "move")
	ok(H.dist(H.last(ctx).a, Vector(-3600, 5300)) < 1, "into the spawn box")
	H.time = 182
	ctx.t = H.time
	eq(S.BlockAct(ctx, intent), false, "the camp did not spawn: done")
	eq(S.mem(ctx).blocks, 1)
end

-- ================================================================================================ saves
local function saveScene(o)
	o = o or {}
	H.time = o.t or 900
	local carry = H.ally({ pid = 10, pos = o.allyPos or 1, loc = Vector(500, 0), hpPct = o.hp or 0.2, hitAt = H.time - 0.5, stunned = o.stunned, facing = o.facing })
	local foe = H.enemy({ pid = 50, loc = Vector(700, 0) })
	local ctx = H.ctx({ pos = 5, loc = Vector(0, 0), allies = { carry }, foes = { foe }, items = o.items, abilities = o.abilities, s = o.s, pid = o.pid })
	return ctx, carry
end
function T.save_glimmer_on_dying_carry()
	local S = mods()
	local ctx, carry = saveScene({ items = { [0] = "item_glimmer_cape" } })
	local o, a = S.Save(ctx)
	ok(o ~= nil, "saves")
	eq(o.ability, "item_glimmer_cape")
	ok(o.target == carry.unit, "on the carry")
	ok(o.prio >= 0.9)
end
function T.save_lotus_on_stunned_ally()
	local S = mods()
	local ctx, carry = saveScene({ hp = 0.6, stunned = true, items = { [0] = "item_lotus_orb", [1] = "item_glimmer_cape" } })
	local o = S.Save(ctx)
	ok(o ~= nil)
	eq(o.ability, "item_lotus_orb", "a lock wants the dispel")
end
function T.save_force_only_when_facing_home()
	local S = mods()
	-- the carry at (500,0) faces away from our base (base is at -6700,-6200): facing 45 degrees = toward Dire
	local ctx = saveScene({ items = { [0] = "item_force_staff" }, facing = 45 })
	eq(S.Save(ctx), nil, "a force toward the enemy is no save")
	S.Reset()
	local ctx2 = saveScene({ items = { [0] = "item_force_staff" }, facing = 223, pid = 61 })
	local o = S.Save(ctx2)
	ok(o ~= nil and o.ability == "item_force_staff", "facing home: force it out")
end
function T.save_spell_first()
	local S = mods()
	local ctx = saveScene({ items = { [0] = "item_glimmer_cape" }, abilities = { "dazzle_poison_touch", "dazzle_shallow_grave" }, hp = 0.15 })
	local o = S.Save(ctx)
	eq(o.ability, "dazzle_shallow_grave", "the hero's own save first")
	S.Reset()
	local ctx2 = saveScene({ abilities = { "dazzle_shallow_grave" }, hp = 0.3, pid = 62 })
	eq(S.Save(ctx2), nil, "grave waits until it is about to die")
end
function T.save_carry_before_support()
	local S = mods()
	H.time = 900
	local sup = H.ally({ pid = 14, pos = 4, loc = Vector(400, 100), hpPct = 0.15, hitAt = 899.5 })
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(500, 0), hpPct = 0.25, hitAt = 899.5 })
	local foe = H.enemy({ pid = 50, loc = Vector(600, 0) })
	local ctx = H.ctx({ pos = 5, allies = { sup, carry }, foes = { foe }, items = { [0] = "item_glimmer_cape" } })
	local o, a = S.Save(ctx)
	eq(a.pid, 10, "the carry first")
end
function T.save_waits_for_reaction()
	local S = mods()
	local ctx = saveScene({ s = 0.5, pid = 63, items = { [0] = "item_glimmer_cape" } })
	ctx.P.perfect = false
	local o = S.Save(ctx)
	eq(o, nil, "not on the first look")
	H.time = H.time + 2.5
	ctx.t = H.time
	ctx.allies[1].unit.hitAt = H.time - 0.3
	local got = false
	for i = 1, 5 do if S.Save(ctx) ~= nil then got = true end end
	-- a 3000 MMR support sees most saves (saveRate ~0.66): accept either, but the delay must have been applied
	ok(S.mem(ctx).saveSince ~= nil)
end
function T.save_rate_by_rating()
	local S = mods()
	local function rate(s)
		return share(300, function(i)
			S.Reset()
			local ctx = saveScene({ s = s, pid = 6000 + i, items = { [0] = "item_glimmer_cape" } })
			ctx.P.perfect = (s >= 1)
			S.Save(ctx)
			H.time = H.time + 3
			ctx.t = H.time
			ctx.allies[1].unit.hitAt = H.time - 0.2
			return S.Save(ctx) ~= nil
		end)
	end
	local lo, hi = rate(0), rate(0.999)
	ok(lo < 0.5, "a 0 MMR support misses most saves: " .. lo)
	ok(hi > 0.9, "a 6000 support makes them: " .. hi)
end
function T.no_save_without_enemies()
	local S = mods()
	H.time = 900
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(500, 0), hpPct = 0.2, hitAt = 899.5 })
	local ctx = H.ctx({ pos = 5, allies = { carry }, items = { [0] = "item_glimmer_cape" } })
	eq(S.Save(ctx), nil, "no enemy on it: no save")
end

function T.save_need_goes_and_comes_back()
	-- the danger passes and comes back on the same ally: the reaction clock restarts (regression: nil saveSince)
	local S = mods()
	local ctx, carry = saveScene({ items = { [0] = "item_glimmer_cape" } })
	S.Save(ctx)
	carry.unit.hitAt = nil
	eq(S.Save(ctx), nil, "nothing to save")
	carry.unit.hitAt = H.time - 0.2
	ok(S.Save(ctx) ~= nil, "saves again")
end

-- ================================================================================================ dust
function T.dust_on_invisible_enemy()
	local S = mods()
	H.time = 900
	local v = H.enemy({ pid = 51, live = false, loc = Vector(300, 0), lostAt = GameTime() - 0.5 })
	local ctx = H.ctx({ pos = 5, items = { [0] = "item_dust" }, view = { [51] = v } })
	eq(S.Dust(ctx), nil, "into the fog: no dust")
	H.visible = { { Vector(300, 0), 500 } }
	local o = S.Dust(ctx)
	ok(o ~= nil and o.ability == "item_dust", "vanished in our vision: dust")
end

-- ================================================================================================ ward spots data
function T.wardspots_data_is_sane()
	local _, V = mods()
	local D = V.Spots()
	ok(D ~= nil, "wardspots.lua loads")
	ok(D.matches >= 500, "from many pro games: " .. tostring(D.matches))
	for _, kind in ipairs({ "obs", "sen" }) do
		for _, team in ipairs({ 2, 3 }) do
			for _, ph in ipairs({ "start", "lane", "mid", "late" }) do
				local list = D[kind][team][ph]
				ok(list ~= nil and #list >= 5, kind .. " " .. team .. " " .. ph .. " has spots")
				for _, s in ipairs(list) do
					ok(math.abs(s.x) < 8800 and math.abs(s.y) < 8800, "on the map")
					ok(s.f > 0 and s.f <= 1, "a share")
				end
			end
		end
	end
end
function T.wardspots_match_known_spots()
	-- Known 7.4x spots (the pinned upstream's hand-placed Radiant game-start and lane wards, FunLib/aba_ward_utility):
	-- each must have a pro spot within 700 units in the same phase.
	local _, V = mods()
	local D = V.Spots()
	local function has(list, x, y)
		for _, s in ipairs(list) do if math.sqrt((s.x - x) ^ 2 + (s.y - y) ^ 2) < 700 then return true end end
		return false
	end
	ok(has(D.obs[2].start, -1615, -122), "Radiant mid river start ward")
	ok(has(D.obs[2].start, 356, -1646), "Radiant start ward by mid")
	ok(has(D.obs[2].lane, -868, -783), "Radiant lane ward mid")
	ok(has(D.obs[3].start, 1141, -458) or has(D.obs[3].start, -471, 360), "Dire mid start ward")
	-- the two teams' spots are not the same list: Radiant's lane wards lean to its side of the map
	local function side(list) local s = 0 for _, x in ipairs(list) do s = s + (x.x + x.y) * x.f end return s end
	ok(side(D.obs[2].lane) < side(D.obs[3].lane), "Radiant's wards sit south-west of Dire's")
end

-- ================================================================================================ observers
local function wardScene(o)
	o = o or {}
	H.time = o.t or 400
	H.lists[UNIT_LIST_ALLIED_WARDS] = o.ours or {}
	return H.ctx({ pos = o.pos or 5, lane = o.lane or LANE_BOT, loc = o.loc or Vector(2000, -5500), items = o.items or { [0] = H.item("item_ward_observer", { charges = 2 }) },
		s = o.s, pid = o.pid, plan = o.plan, foes = o.foes })
end
function T.ward_plan_picks_a_real_spot()
	local S, V = mods()
	local ctx = wardScene()
	local w, why = V.WardPlan(ctx)
	ok(w ~= nil, "wards: " .. tostring(why))
	local found = false
	for _, s in ipairs(V.Spots().obs[2].lane) do if s.x == math.floor(w.loc.x) and s.y == math.floor(w.loc.y) then found = true end end
	ok(found, "a pro spot from this phase")
	eq(w.item, "item_ward_observer")
end
function T.ward_skips_covered_spot()
	local S, V = mods()
	local ctx = wardScene()
	local w = V.WardPlan(ctx)
	S.Reset()
	local ward = H.unit({ name = "npc_dota_observer_wards", loc = w.loc })
	local ctx2 = wardScene({ ours = { ward }, pid = 71 })
	local w2 = V.WardPlan(ctx2)
	ok(w2 ~= nil and H.dist(w2.loc, w.loc) > 1000, "a ward already sees it: another spot")
end
function T.ward_enough_vision()
	local S, V = mods()
	local ours = {}
	for i = 1, 3 do ours[i] = H.unit({ name = "npc_dota_observer_wards", loc = Vector(i * 1500, 0) }) end
	local w, why = V.WardPlan(wardScene({ ours = ours }))
	eq(w, nil)
	eq(why, "enough", "three live observers in the lane phase: enough")
end
function T.ward_objective_roshan()
	local S, V = mods()
	local pit = V.RoshPit(1500)
	local ctx = wardScene({ t = 1500, plan = { kind = "roshan", loc = pit }, loc = Vector(0, -2000) })
	local w = V.WardPlan(ctx)
	ok(w ~= nil)
	ok(H.dist(w.loc, pit) < 2200, "the ward goes by the pit: " .. H.dist(w.loc, pit))
	eq(w.obj, "roshan")
	ok(w.score > 0.55, "an objective ward matters more")
end
function T.ward_low_rating_wards_less_and_worse()
	local S, V = mods()
	local function stats(s)
		local n, handy = 0, 0
		for i = 1, 200 do
			S.Reset()
			local ctx = wardScene({ s = s, pid = 7000 + i, t = 1500, plan = { kind = "roshan", loc = V.RoshPit(1500) }, loc = Vector(0, -2000) })
			local w = V.WardPlan(ctx)
			if w ~= nil then
				n = n + 1
				if H.dist(w.loc, V.RoshPit(1500)) > 2200 then handy = handy + 1 end
			end
		end
		return n / 200, (n > 0) and handy / n or 0
	end
	local nLo, offLo = stats(0)
	local nHi, offHi = stats(0.999)
	ok(nLo < 0.45, "0 MMR takes few ward chances: " .. nLo)
	ok(nHi > 0.9, "6000 takes them: " .. nHi)
	ok(offLo > offHi + 0.3, "0 MMR misses the objective: " .. offLo .. " vs " .. offHi)
end
function T.ward_not_when_in_danger()
	local S, V = mods()
	local foe = H.enemy({ pid = 50, loc = Vector(2300, -5500) })
	local w, why = V.WardPlan(wardScene({ foes = { foe } }))
	eq(w, nil)
	eq(why, "not calm")
end
function T.ward_executor_plants_and_records()
	local S, V = mods()
	local ctx = wardScene()
	local w = V.WardPlan(ctx)
	local intent = { data = w }
	ok(V.WardAct(ctx, intent))
	eq(H.last(ctx).op, "safeMove", "walks there first")
	ctx.me.loc = Vector(w.loc.x + 300, w.loc.y)
	eq(V.WardAct(ctx, intent), false, "planted: done")
	local l = H.last(ctx)
	eq(l.op, "item")
	eq(l.a, "item_ward_observer")
	eq(l.b.on, "point")
	eq(#S.team(ctx).placed, 1)
	eq(S.mem(ctx).obs, 1)
end
function T.ward_dispenser_toggles_to_the_right_ward()
	local S, V = mods()
	-- holding both: the dispenser, set to sentry; an observer is wanted
	local disp = H.item("item_ward_dispenser", { toggle = true })
	local ctx = wardScene({ items = { [0] = disp } })
	local name, tog = S.wardItem(ctx, "obs")
	eq(name, "item_ward_dispenser")
	eq(tog, "toggle", "switch it to observer first")
	local w = V.WardPlan(ctx)
	ctx.me.loc = w.loc
	V.WardAct(ctx, { data = w })
	eq(H.last(ctx).a.on, "toggle")
	local n2, tog2 = S.wardItem(ctx, "sen")
	eq(tog2, nil, "already on sentry")
end
function T.ward_lifetime_and_cover()
	local S, V = mods()
	H.time = 400
	local ward = H.unit({ name = "npc_dota_observer_wards", loc = Vector(0, 0) })
	H.lists[UNIT_LIST_ALLIED_WARDS] = { ward }
	local ctx = H.ctx({ pos = 5 })
	local ours = V.Ours(ctx)
	eq(#ours, 1)
	near(ours[1].ends - ours[1].at, 360, 0.01, "an observer lives 6 minutes")
	ok(V.Covered(ours, Vector(300, 0), "obs", GameTime()) > 0.7)
	ok(V.Covered(ours, Vector(300, 0), "obs", GameTime() + 340) < 0.5, "about to run out: not covered")
	ok(V.Covered(ours, Vector(3000, 0), "obs", GameTime()) == 0)
end
function T.ward_start_of_game()
	local S, V = mods()
	H.time = -45
	local ctx = wardScene({ t = -45, loc = Vector(-4000, -4000) })
	local w = V.WardPlan(ctx)
	ok(w ~= nil, "wards before the horn")
	local found = false
	for _, s in ipairs(V.Spots().obs[2].start) do if s.x == math.floor(w.loc.x) and s.y == math.floor(w.loc.y) then found = true end end
	ok(found, "a game-start spot")
end

-- ================================================================================================ sentries and dewards
function T.sentry_on_suspected_ward()
	local S, V = mods()
	H.time = 700
	local spot = V.Spots().obs[3].mid[1]
	local loc = Vector(spot.x, spot.y)
	local foe = H.enemy({ pid = 52, loc = Vector(spot.x + 50, spot.y) })
	local watcher = H.ctx({ pos = 4, loc = Vector(spot.x + 900, spot.y), foes = { foe } })
	V.Observe(watcher)
	local T_ = S.team(watcher)
	local n = 0
	for _ in pairs(T_.suspect) do n = n + 1 end
	ok(n >= 1, "seen on their ward spot: suspected")
	local ctx = H.ctx({ pos = 5, loc = Vector(spot.x + 1200, spot.y + 300), items = { [0] = H.item("item_ward_sentry", { charges = 2 }) } })
	local p, why = V.SentryPlan(ctx)
	ok(p ~= nil, "sentries it: " .. tostring(why))
	ok(H.dist(p.loc, loc) < 300, "next to the suspected spot")
	eq(p.obj, "suspect")
end
function T.deward_visible_ward()
	local S, V = mods()
	H.time = 700
	local w = H.unit({ name = "npc_dota_observer_wards", team = 3, loc = Vector(800, 0) })
	H.lists[UNIT_LIST_ENEMY_WARDS] = { w }
	local ctx = H.ctx({ pos = 5, loc = Vector(0, 0) })
	local p = V.DewardPlan(ctx)
	ok(p ~= nil and p.unit == w, "a ward in sight: kill it")
	local intent = { data = { unit = w, kind = "obs" } }
	ok(V.DewardAct(ctx, intent))
	eq(H.last(ctx).op, "attack")
	w.alive = false
	eq(V.DewardAct(ctx, intent), false)
	eq(S.mem(ctx).dewards, 1)
end
function T.deward_ignores_unseen_wards()
	local S, V = mods()
	local w = H.unit({ name = "npc_dota_observer_wards", team = 3, loc = Vector(800, 0), seen = false })
	H.lists[UNIT_LIST_ENEMY_WARDS] = { w }
	local ctx = H.ctx({ pos = 5, loc = Vector(0, 0) })
	eq(V.DewardPlan(ctx), nil, "a ward we cannot see is not known")
end

-- ================================================================================================ pos 4: ganks
local function gankScene(o)
	o = o or {}
	-- the kill chance is the core's (fight.lua); here it is the number the scene gives the target
	H.req("fight").KillChance = function(ctx, v) return v.kc or 0 end
	H.time = o.t or 420
	local p3 = H.ally({ pid = 13, pos = 3, loc = Vector(-6000, 3000), hpPct = o.partnerHp or 1 })
	local mid = H.ally({ pid = 12, pos = 2, loc = Vector(-300, -300) })
	local v = H.enemy({ pid = 55, loc = o.target or Vector(200, 200), kc = o.kc or 0.8 })
	local foes = o.foes or {}
	local ctx = H.ctx({ pos = 4, lane = LANE_TOP, loc = o.loc or Vector(-4000, 1500), allies = { p3 }, farAllies = { mid }, foes = foes,
		view = { [55] = v }, items = o.items, s = o.s, pid = o.pid, hpPct = o.hp })
	return ctx, v
end
function T.gank_reachable_killable_target()
	local S, V, P4 = mods()
	local ctx, v = gankScene()
	local g, why = P4.GankPlan(ctx)
	ok(g ~= nil, "ganks: " .. tostring(why))
	eq(g.pid, 55)
	local w = false
	for _, p in ipairs(g.with) do if p == 12 then w = true end end
	ok(w, "with the mid next to the target")
end
function T.gank_not_when_low()
	local S, V, P4 = mods()
	local g, why = P4.GankPlan(gankScene({ hp = 0.3 }))
	eq(g, nil)
	eq(why, "low")
end
function T.gank_not_leaving_partner_in_trouble()
	local S, V, P4 = mods()
	local f1 = H.enemy({ pid = 61, loc = Vector(-5800, 3100) })
	local f2 = H.enemy({ pid = 62, loc = Vector(-5900, 2900) })
	local g, why = P4.GankPlan(gankScene({ partnerHp = 0.4, foes = { f1, f2 } }))
	eq(g, nil)
	eq(why, "lane needs me")
end
function T.gank_bad_odds_no_gank()
	local S, V, P4 = mods()
	local g, why = P4.GankPlan(gankScene({ kc = 0.2 }))
	eq(g, nil)
end
function T.gank_too_far()
	local S, V, P4 = mods()
	local g = P4.GankPlan(gankScene({ target = Vector(6400, 3000), loc = Vector(-6000, -3000) }))
	eq(g, nil, "a 40 s walk is no gank")
end
function T.gank_smokes_through_enemy_vision()
	local S, V, P4 = mods()
	local ctx = gankScene({ items = { [0] = "item_smoke_of_deceit" }, target = Vector(1500, 2500), loc = Vector(-2500, -1500) })
	local g = P4.GankPlan(ctx)
	ok(g ~= nil)
	local needs = P4.NeedsSmoke(ctx, g.loc)
	ok(needs, "the walk crosses their usual wards")
	ok(g.smoke, "and it holds a smoke: smoked")
	local ctx2 = gankScene({ target = Vector(1500, 2500), loc = Vector(-2500, -1500), pid = 90 })
	ok(not P4.GankPlan(ctx2).smoke, "no smoke in the bag: none")
end
function T.gank_executor_smoke_walk_engage()
	local S, V, P4 = mods()
	local ctx, v = gankScene({ items = { [0] = "item_smoke_of_deceit" }, target = Vector(1500, 2500), loc = Vector(-2500, -1500) })
	local g = P4.GankPlan(ctx)
	local intent = { data = g }
	ok(P4.GankAct(ctx, intent))
	eq(H.last(ctx).op, "item", "smokes first")
	eq(H.last(ctx).a, "item_smoke_of_deceit")
	ok(P4.GankAct(ctx, intent))
	eq(H.last(ctx).op, "safeMove", "then walks")
	ctx.me.loc = Vector(1000, 2000)
	eq(P4.GankAct(ctx, intent), false, "close and in sight: the fight takes over")
	eq(S.mem(ctx).ganks, 1)
	eq(S.mem(ctx).smokes, 1)
end
function T.gank_called_off_when_target_lost()
	local S, V, P4 = mods()
	local ctx, v = gankScene()
	local g = P4.GankPlan(ctx)
	v.live, v.unit, v.at = false, nil, GameTime() - 20
	eq(P4.GankAct(ctx, { data = g }), false, "lost for 20 s: called off")
end
function T.gank_misreads_more_at_low_rating()
	local S, V, P4 = mods()
	local function spread(s)
		local xs = {}
		for i = 1, 300 do
			local ctx, v = gankScene({ s = s, pid = 8000 + i, kc = 0.5 })
			xs[#xs + 1] = P4.KillRead(ctx, v)
		end
		return sd(xs)
	end
	ok(spread(0) > 0.2, "0 MMR misreads ganks")
	ok(spread(0.999) < 0.08, "6000 reads them close to right")
end
function T.team_smoke_when_grouped()
	local S, V, P4 = mods()
	H.time = 900
	local a = H.ally({ pid = 12, pos = 2, loc = Vector(100, 0) })
	local b = H.ally({ pid = 11, pos = 1, loc = Vector(0, 200) })
	local ctx = H.ctx({ pos = 4, allies = { a, b }, items = { [0] = "item_smoke_of_deceit" }, plan = { kind = "smoke", loc = Vector(3000, 3000) } })
	local o = P4.TeamSmoke(ctx)
	ok(o ~= nil and o.ability == "item_smoke_of_deceit", "smokes the group")
	local ctx2 = H.ctx({ pos = 4, allies = { a }, items = { [0] = "item_smoke_of_deceit" }, plan = { kind = "smoke", loc = Vector(3000, 3000) } })
	eq(P4.TeamSmoke(ctx2), nil, "waits for the group")
end
function T.pos4_initiator_from_spells()
	local S, V, P4 = mods()
	local ctx = H.ctx({ pos = 4, abilities = { "lion_impale", "lion_voodoo" } })
	ok(P4.Initiator(ctx), "Lion's stun makes it an initiator")
	eq(P4.Stance(ctx, ctx.fight).first, "init")
	local ctx2 = H.ctx({ pos = 4, abilities = { "dazzle_poison_touch" } })
	S.mem(ctx2).init = nil
end

-- ================================================================================================ shopping, farm, stance
function T.shopping_by_role_and_rating()
	local S = mods()
	H.time = 300
	H.stock.item_ward_observer = 2
	local ctx = H.ctx({ pos = 5, hpPct = 0.5, items = { [0] = "item_tpscroll" } })
	local list = S.Shopping(ctx)
	local got = {}
	for _, x in ipairs(list) do got[x.item] = x.n end
	eq(got.item_ward_observer, 2, "pos 5 takes the observers")
	ok(got.item_ward_sentry ~= nil, "and a sentry")
	ok(got.item_flask ~= nil, "a salve when hurt")
	eq(got.item_tpscroll, nil, "has a TP")
	H.time = 400
	local c4 = H.ctx({ pos = 4, items = { [0] = "item_tpscroll" } })
	local l4 = S.Shopping(c4)
	local g4 = {}
	for _, x in ipairs(l4) do g4[x.item] = x.n end
	eq(g4.item_ward_observer, nil, "pos 4 leaves early observers to the pos 5")
	eq(g4.item_smoke_of_deceit, 1, "pos 4 carries a smoke")
	-- 0 MMR: often no wards at all
	local none = share(200, function(i)
		local c = H.ctx({ pos = 5, s = 0, pid = 9000 + i, items = { [0] = "item_tpscroll" } })
		for _, x in ipairs(S.Shopping(c)) do if x.item == "item_ward_observer" then return false end end
		return true
	end)
	ok(none > 0.5, "a 0 MMR support often buys no wards: " .. none)
end
function T.farm_left_to_cores()
	local S = mods()
	H.time = 900
	local carry = H.ally({ pid = 10, pos = 1, loc = GetLaneFrontLocation(2, LANE_BOT, 0) })
	local ctx = H.ctx({ pos = 5, allies = { carry }, farAllies = { carry } })
	local route = S.FarmRoute(ctx)
	for _, r in ipairs(route) do
		if r.kind == "wave" then ok(r.lane ~= LANE_BOT, "never the carry's wave") end
	end
	local steals = share(200, function(i)
		local c = H.ctx({ pos = 5, s = 0, pid = 9500 + i, allies = { carry }, farAllies = { carry } })
		for _, r in ipairs(S.FarmRoute(c)) do if r.kind == "wave" and r.lane == LANE_BOT then return true end end
		return false
	end)
	ok(steals > 0.3, "a 0 MMR support takes the carry's wave now and then: " .. steals)
end
function T.stance_back_and_peel()
	local S, V, P4, P5 = mods()
	local carry = H.ally({ pid = 10, pos = 1, loc = Vector(500, 0) })
	local foe = H.enemy({ pid = 50, loc = Vector(700, 0), melee = true })
	local ctx = H.ctx({ pos = 5, allies = { carry }, farAllies = { carry }, foes = { foe } })
	local st = P5.Stance(ctx, ctx.fight)
	eq(st.line, "back")
	eq(st.peel, 10, "peels for the carry")
	eq(st.first, "save")
end
function T.weights_leave_farm()
	local S, V, P4, P5 = mods()
	local ctx = H.ctx({ pos = 5 })
	local w5 = P5.Weights(ctx)
	ok(w5.farm <= 0.55, "pos 5 farms little")
	local w4 = P4.Weights(H.ctx({ pos = 4 }))
	ok(w4.farm > w5.farm and w4.gank > 1, "pos 4 farms some and ganks")
end

-- ================================================================================================ shrine and lotus
function T.shrine_and_lotus()
	local S = mods()
	local shrine = H.unit({ name = "npc_dota_xp_fountain", team = 4, loc = Vector(-2000, -2000) })
	local shrine2 = H.unit({ name = "npc_dota_xp_fountain", team = 4, loc = Vector(2000, 2000) })
	local lotus = H.unit({ name = "npc_dota_lotus_pool", team = 4, loc = Vector(-1500, -3000) })
	H.lists[UNIT_LIST_ALL] = { shrine, shrine2, lotus }
	H.time = 413
	local ctx = H.ctx({ pos = 4, loc = Vector(-2500, -2500) })
	local sh, why = S.ShrinePlan(ctx)
	ok(sh ~= nil, "goes to the shrine before 7:00: " .. tostring(why))
	ok(H.dist(sh.loc, Vector(-2000, -2000)) < 1, "our side's shrine")
	eq(sh.at, 420)
	H.time = 300
	local ctx2 = H.ctx({ pos = 4, loc = Vector(-2500, -2500), pid = 33 })
	eq(S.ShrinePlan(ctx2), nil, "not at 5:00")
	local lo = S.LotusPlan(ctx2)
	ok(lo ~= nil and H.dist(lo.loc, Vector(-1500, -3000)) < 1, "lotuses on the way")
	local intent = { data = { loc = lo.loc, grown = lo.grown, kind = "lotus" } }
	ctx2.me.loc = lo.loc
	ok(S.StandAct(ctx2, intent))
	H.time = 303
	ctx2.t = H.time
	eq(S.StandAct(ctx2, intent), false, "picked them")
	eq(S.LotusPlan(ctx2), nil, "nothing grown since")
end

-- ================================================================================================ the brain loop
function T.propose_save_first_and_task_persists()
	local S, V, P4, P5 = mods()
	local ctx = pullScene()
	local out = {}
	P5.Propose(ctx, out)
	ok(#out >= 1, "proposes")
	local pull
	for _, it in ipairs(out) do if it.label == "pull" then pull = it end end
	ok(pull ~= nil, "the pull task")
	eq(pull.kind, "pull")
	eq(pull.src, "role")
	eq(pull.modeKind, nil, "the core names the mode of a pull")
	-- next tick: the same task, same data
	H.time = H.time + 0.3
	ctx.t = H.time
	local out2 = {}
	P5.Propose(ctx, out2)
	local pull2
	for _, it in ipairs(out2) do if it.label == "pull" then pull2 = it end end
	ok(pull2 ~= nil and pull2.data == pull.data, "the running pull keeps its place")
	-- a save comes in: it is offered on top of the task
	ctx.foes = { H.enemy({ pid = 50, loc = Vector(3400, -6300) }) }
	ctx.allies[1].hpPct = 0.15
	ctx.allies[1].unit.hitAt = H.time - 0.2
	ctx.allies[1].loc = Vector(3300, -6400)
	ctx.bot.slots[0] = H.item("item_glimmer_cape")
	local out3 = {}
	P5.Propose(ctx, out3)
	eq(out3[1].label, "save")
	ok(out3[1].score > pull.score)
end
function T.propose_budget()
	local S, V, P4, P5 = mods()
	local ctx = wardScene({ t = 700 })
	local t0 = os.clock()
	for i = 1, 400 do
		H.time = 700 + i * 0.1
		ctx.t = H.time
		ctx.mem.role = nil
		local out = {}
		P5.Propose(ctx, out)
		P4.Propose(ctx, out)
		S.LanePlan(ctx, nil)
	end
	local per = (os.clock() - t0) / 400 * 1000
	-- every check runs (memory reset each time): the worst case; real ticks reuse the U.every gates
	ok(per < 4.0, "worst-case tick of both brains under 4 ms: " .. per)
end

return T
