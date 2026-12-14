-- KuroLadder engine: lane-phase rules from the pro notes (claude/team/engine/pro-carry-notes.md, pro-support-notes.md,
-- pro-coach-notes.md), built into the role brains. The role files (pos1..pos5) call these; nothing here issues an
-- order: rules return lane-plan changes and intents, the core executes them.
--
-- Rules (each has a test in tests/lua/prolane_tests.lua; each is switched by knob kl_pl_<name>, all by kl_prolane):
--   carry   PL-BIGBLOCK (bigblock)  their big camp by our safe lane blocked by the carry when the support has no sentry
--           PL-CARRYPULL (carrypull) the carry pulls our small camp itself when the support is away
--           PL-LVL6 (lvl6)           the last hits that make level 6 are taken on purpose (stays in the wave)
--           PL-RUNE6 (rune6)         the power rune at 6 when their mid is not heading there
--           PL-WEAK (weak)           a weak lane: farm under our tower, no fights until the spike (level 6 / core item)
--   support PL-EDGE (edge)           harass on a stat edge, hang back on a deficit
--           PL-PULLGATE (pullgate)   pull only when the enemy cannot contest; the pos 4 pulls too (pull4)
--           PL-AGGROPULL (aggropull) aggro their wave before the pull so it does not arrive early
--           PL-PULLHIT (pullhit)     hit the pulled camp so it dies fast and the wave comes back to our tower
--           PL-SENTRY (sentrybig)    a sentry in their big pull camp (the body-block of their small one is S.BlockPlan)
--           PL-CYCLE (cycle)         from 5:00: ward, stack (for the mid / carry), then the power rune
--           PL-MATCH (match)         their support stays in our lane: so do we; it leaves: we may
--           PL-TP (tpsave)           TP to an ally who is caught, when the fight there can be won
--           PL-WIN (wingank)         ganks go to the lane that is winning, not the lost one
--   mid     PL-BLOCK (block)         a light creep block (the meeting point moved at most kl_pl_block_shift toward us,
--                                    never within kl_pl_block_t1 of our tier 1); stops at once when theirs is unblocked
--           PL-AFTER (after)         after the wave is pushed: pressure (level / rune edge), rune (resources and the
--                                    key spell: runegate), rotate (level 6, mobile or a sure TP kill, 40 s: rotate),
--                                    else the two nearby camps
--           PL-NUKESTACK (nukestack) the small camp stacked with a long-range nuke at x:55
--           PL-SIEGE (siege)         the siege waves (5:00, 10:00, 15:00) pushed into their tower
--   offlane PL-RECOVER (recover)     losing lane: clear the wave, pull, hold by our tower until 6 or a gank, then push
--           PL-PULLFAIL (pull_cooldown) a pull that drew nothing stops pulls for 2 min; PL-PULLCAMP: the pull camp
--                                    is the one whose lead point is by our tier 1 (support.lua S.PullCamp)
--           PL-BUDGET (away_budget)  a core's role trips stop once it has spent kl_pl_away_budget s away
--           PL-LOST1V2               (pos3.lua) a 1v2 offlane is "lost" only under rc_p3_lose_1v2
--   all     PL-ITEMS (items)         the early slots by the lane: stronger = boots + an aggressive item, weaker = boots,
--                                    armour and regen; Quelling Blade for a melee mid (qb)
--   cores   PL-WAVEFIRST (wavefirst) before 10:00 a core's role intent leaves its wave only with the wave pushed
--                                    out and 15+ s to the next, or for a rune on its way; seconds away per rule are
--                                    counted (ctx.stats.plAway, KLL line at 5:00 and 10:00)
--           PL-SPIKE (spike)         before their spike (both laners at 3 first, or we a level behind both, or a
--                                    lane item; not a starting item such as Blood Grenade): skip the wave
--                                    (cores: experience only) or pull it (supports)
-- Rating: every rule goes through PL.does (a held roll from kl_pl_lo at nerve 0 to kl_pl_hi at nerve 1) and PL.late
-- (seconds late, 0 at nerve 1); nerve is the core's Rating.Nerve (INTERFACES rev 14). kl_perfect: always, on time.
-- Information: only what this bot's view holds (ctx.view through World.Enemies, ctx.foes, our own units and items).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local CC = require(GetScriptDirectory() .. "/kl/roles/cores")
local S = require(GetScriptDirectory() .. "/kl/roles/support")
local PL = {}
local max, min, floor, abs, log = math.max, math.min, math.floor, math.abs, math.log

-- ------------------------------------------------------------------------------------------------ switches, rating
function PL.on(name)
	return U.knob("kl_prolane", 1) == 1 and U.knob("kl_pl_" .. name, 1) == 1
end
function PL.perfect(ctx) return ctx.P ~= nil and ctx.P.perfect == true end
function PL.nerve(ctx)
	if PL.perfect(ctx) then return 1 end
	local ok, n = pcall(Rating.Nerve, ctx.bot)
	if ok and type(n) == "number" then return n end
	return U.clamp((((ctx.P and ctx.P.s) or 0.5) - 0.375) / 0.625, 0, 1)
end
-- Does it do it this time: reliably at the top, sometimes at the bottom (held `hold` s so it does not flicker).
function PL.does(ctx, key, lo, hi, hold)
	if PL.perfect(ctx) then return true end
	lo = lo or U.knob("kl_pl_lo", 0.3)
	hi = hi or U.knob("kl_pl_hi", 0.97)
	return Rating.Roll(ctx.bot, "pl_" .. key, lo + (hi - lo) * PL.nerve(ctx), hold or 10)
end
-- How many seconds late: 0 at the top, up to about `worst` at the bottom (held).
function PL.late(ctx, key, worst, hold)
	if PL.perfect(ctx) then return 0 end
	local n = abs(Rating.Noise(ctx.bot, "pll_" .. key, hold or 20))
	return (1 - PL.nerve(ctx)) * (worst or 4) * (0.5 + 0.5 * min(2, n))
end
function PL.mem(ctx)
	local m = ctx.mem.prolane
	if m == nil then m = { every = {} } ctx.mem.prolane = m end
	return m
end
function PL.note(ctx, key, text, every)
	local m = PL.mem(ctx)
	if not U.every(m, "n_" .. key, every or 8) then return end
	local line = "KLL p" .. tostring(ctx.pos or 0) .. " " .. text
	if #line > 99 then line = line:sub(1, 99) end
	U.note(ctx.bot, line)
end
local function laneEnd(ctx)
	local K = U.skill and U.skill()
	if K and K.LaneEnd then
		local ok, v = pcall(K.LaneEnd, ctx.bot)
		if ok and type(v) == "number" then return v end
	end
	return U.knob("kl_lane_end", 600)
end
PL.laneEnd = laneEnd
function PL.InLane(ctx) return (ctx.t or DotaTime()) < laneEnd(ctx) end

-- ------------------------------------------------------------------------------------------------ what it knows
local function fresh(v, s)
	if v == nil or v.loc == nil or v.alive == false then return false end
	if v.live then return true end
	local now = GameTime()
	return (v.at ~= nil and now - v.at < s) or (v.lostAt ~= nil and now - v.lostAt < s)
end
PL.fresh = fresh

-- Enemy heroes in our lane as this bot knows them (seen in the last `s` seconds near our lane front or near it).
function PL.LaneFoes(ctx, s)
	local out = {}
	local front = CC.Front(ctx, ctx.lane)
	local r = U.knob("kl_pl_lane_r", 2500)
	for _, v in ipairs(CC.Enemies(ctx)) do
		if fresh(v, s or 20) and ((front ~= nil and U.dist(v.loc, front) < r) or U.dist(v.loc, ctx.me.loc) < 1600) then out[#out + 1] = v end
	end
	return out
end
-- Their support in our lane: of two or more laners the lower level (the game's own role table breaks a tie).
function PL.TheirSupport(ctx, foes)
	foes = foes or PL.LaneFoes(ctx, 20)
	if #foes < 2 then return nil end
	local HD = CC.HeroData()
	local best, bk
	for _, v in ipairs(foes) do
		local roles = HD[v.name or ""] and HD[v.name].roles or {}
		local k = (v.level or 1) * 10 - (roles.support or 0) - (v.pos and v.pos >= 4 and 5 or 0)
		if bk == nil or k < bk then best, bk = v, k end
	end
	return best
end
-- Their mid: the enemy record of position 2 when the view knows it, else the one seen nearest the mid lane.
function PL.TheirMid(ctx)
	local mid = CC.Front(ctx, LANE_MID)
	local best, bd
	for _, v in ipairs(CC.Enemies(ctx)) do
		if v.loc ~= nil and v.alive ~= false then
			if v.pos == 2 then return v end
			local d = mid ~= nil and U.dist(v.loc, mid) or 1e9
			if d < U.knob("kl_pl_mid_r", 2500) and (bd == nil or d < bd) then best, bd = v, d end
		end
	end
	return best
end

local function armorMul(a) a = a or 0 return 1 - (0.06 * a) / (1 + 0.06 * abs(a)) end
local SPIKE_ITEMS = { item_orb_of_venom = 0.12, item_orb_of_corrosion = 0.15, item_blight_stone = 0.06, item_phase_boots = 0.1,
	item_urn_of_shadows = 0.08, item_maelstrom = 0.15, item_power_treads = 0.06, item_wind_lace = 0.03 }
PL.SPIKE_ITEMS = SPIKE_ITEMS
-- Stat and item edge of this bot against one enemy as last seen: log of (damage x health) against theirs, the
-- level gap, and the lane items seen on it. > 0: stronger.
function PL.Edge(ctx, v)
	local me = ctx.me
	local myDps = (me.dmg or 50) / max(0.4, me.aps or 1.5) * armorMul(v.armor)
	local vDps = (v.dmg or 50) / max(0.4, v.aps or 1.5) * armorMul(me.armor)
	local e = 0.5 * log(max(1, myDps * (me.maxHp or 600)) / max(1, vDps * (v.maxHp or 600)))
	e = e + U.knob("kl_pl_edge_lvl", 0.12) * ((me.level or 1) - (v.level or 1))
	for name, w in pairs(SPIKE_ITEMS) do if v.items and v.items[name] then e = e - w end end
	return e
end
-- The lane's strength for this bot: fight odds with the lane's heroes in sight and the stat edge, smoothed over
-- the seconds it has seen them. Returns value (> 0 stronger), samples.
function PL.Strength(ctx)
	local m = PL.mem(ctx)
	local foes = PL.LaneFoes(ctx, 4)
	local sec = floor(GameTime())
	if #foes > 0 and m.strAt ~= sec then
		m.strAt = sec
		local e = 0
		for _, v in ipairs(foes) do e = e + PL.Edge(ctx, v) end
		e = e / #foes
		local odds = (ctx.fight and ctx.fight.odds) or 0.5
		local val = (odds - 0.5) + 0.5 * e
		local n = m.strN or 0
		local k = 1 / min(n + 1, U.knob("kl_pl_str_n", 20))
		m.str = (m.str or 0) * (1 - k) + val * k
		m.strN = n + 1
	end
	return m.str or 0, m.strN or 0
end

-- abilities of our own hero (handles; our own cooldowns may be read)
local function ownAbilities(ctx)
	local out = {}
	local AD = CC.AbilityData()
	for i = 0, 5 do
		local ab = CC.call(ctx.bot, "GetAbilityInSlot", i)
		if ab ~= nil then
			local name = CC.call(ab, "GetName")
			local lvl = CC.call(ab, "GetLevel") or 0
			if name ~= nil and lvl > 0 then out[#out + 1] = { h = ab, name = name, spec = AD[name] or {}, level = lvl } end
		end
	end
	return out
end
PL.OwnAbilities = ownAbilities
local function tagged(spec, ...)
	local want = {}
	for _, k in ipairs({ ... }) do want[k] = true end
	for _, tg in ipairs(spec.tags or {}) do if want[tg] then return true end end
	return false
end
-- The hero's key spell (a disable, a nuke or an escape, not the ultimate) is ready. nil when it has none trained.
function PL.KeySpellReady(ctx)
	local any = false
	for _, a in ipairs(ownAbilities(ctx)) do
		local sp = a.spec
		if sp.behavior ~= "passive" and not sp.ult and (tagged(sp, "stun", "root", "silence", "hex", "nuke", "escape", "gapclose")) then
			any = true
			if S.ready(a.h) then return true end
		end
	end
	if not any then return nil end
	return false
end
-- Can it rotate and get back fast: a blink or movement spell, a blink / force / travel item, or a haste rune.
function PL.Mobile(ctx)
	if CC.HasMod(ctx, "modifier_rune_haste") then return true, "haste" end
	for _, n in ipairs({ "item_blink", "item_force_staff", "item_travel_boots", "item_travel_boots_2", "item_hurricane_pike" }) do
		if CC.HasItem(ctx, n) then return true, n end
	end
	for _, a in ipairs(ownAbilities(ctx)) do
		if tagged(a.spec, "escape", "gapclose") or (a.spec.effect and a.spec.effect.blink) then return true, a.name end
	end
	return false
end

-- ------------------------------------------------------------------------------------------------ camps by the lane
-- The enemy's camp of the given tiers nearest our lane (by the lane path, else the lane front), within reach.
function PL.TheirCamp(ctx, lane, tiers)
	local enemy = ctx.enemyTeam or GetOpposingTeam()
	local want = {}
	for _, t in ipairs(tiers) do want[t] = true end
	local front = CC.Front(ctx, lane)
	local best, bd
	for _, c in ipairs(S.Camps(ctx)) do
		if c.team == enemy and want[c.type] then
			local _, d = S.nearestOnLane(lane, c.loc)
			if d == nil then d = front and U.dist(front, c.loc) or 1e9 end
			if d < U.knob("kl_pl_camp_reach", 2600) and (bd == nil or d < bd) then best, bd = c, d end
		end
	end
	return best, bd
end
-- a live sentry of ours in that camp (team memory of placed wards)
function PL.SentryIn(ctx, camp)
	local T = S.team(ctx)
	local t = GameTime()
	for _, w in ipairs(T.placed or {}) do
		if w.kind == "sen" and t - w.at < 420 and U.dist(w.loc, camp.loc) < U.knob("kl_pl_sen_in", 320) then return true end
	end
	return false
end

-- A pull of our pull camp at the next x:15 / x:45 (data for S.PullAct), or nil, why.
function PL.PullData(ctx, lane, key)
	local t = ctx.t or DotaTime()
	if PL.PullBlocked(ctx) then return nil, "failed lately" end
	local pc = S.PullCamp(ctx, lane or ctx.lane)
	if pc == nil then return nil, "no camp" end
	local camp = pc.camp
	local minute = floor(t / 60)
	local sec = t - minute * 60
	local at = U.knob("sup_pull_at", 15)
	local window = minute * 60 + ((sec < 30) and 0 or 30) + at
	if t > window + 1 then window = window + 30 end
	local spawnMinute = floor(window / 60)
	if S.team(ctx).used[camp.key] == spawnMinute then return nil, "used" end
	if S.campEmpty(ctx, camp) == true and floor(t / 60) == spawnMinute then return nil, "empty" end
	local walk = U.dist(ctx.me.loc, camp.loc) / max(200, ctx.me.ms or 300)
	local lead = window - t
	if lead > walk + U.knob("sup_pull_lead", 6) then return nil, "early" end
	if lead < walk - 1.5 then return nil, "late" end
	return { camp = camp, to = pc.to, hitAt = window + PL.late(ctx, key or "pull", 2.5), minute = spawnMinute }, "pull"
end

-- A pull a core runs (carry, offlaner) is kept across decision ticks so the executor keeps its place (waiting, hit,
-- leading, finishing): the same data is proposed again until the executor ends it or `maxT` passes.
-- (review 13) A pull that did not draw the camp in its window failed: no pull for kl_pl_pull_cooldown (120) s.
function PL.PullFailed(ctx, d, why)
	local m = PL.mem(ctx)
	if d ~= nil then
		if d.failNoted then return end
		d.failNoted = true
	end
	m.pullFailAt = GameTime()
	m.pullFails = (m.pullFails or 0) + 1
	if ctx.stats then ctx.stats.plPullFail = (ctx.stats.plPullFail or 0) + 1 end
	PL.note(ctx, "pullfail", "pull failed (" .. tostring(why) .. "): none for 2 min", 10)
end
function PL.PullBlocked(ctx)
	local at = PL.mem(ctx).pullFailAt
	return at ~= nil and GameTime() - at < U.knob("kl_pl_pull_cooldown", 120) and GameTime() >= at
end
-- the pull drew the camp: a neutral was hit (the core executor's own record, or the support layer's)
local function drew(d) return (d.core ~= nil and d.core.pulled ~= nil) or (type(d.hit) == "number") end
function PL.KeepPull(ctx, key, d, score, why, maxT)
	local m = PL.mem(ctx)
	local t = GameTime()
	local k = m[key]
	if k ~= nil and not k.data.done and t > k.untilT and not drew(k.data) then PL.PullFailed(ctx, k.data, "timed out") end
	if k ~= nil and (k.data.done or t > k.untilT) then m[key] = nil k = nil end
	if k == nil and d ~= nil then
		k = { data = d, untilT = t + (maxT or 25), why = why }
		m[key] = k
	end
	if k == nil then return nil end
	return { kind = "pull", score = score, src = "role", ttl = 1.5, lanePlay = true, loc = k.data.camp.loc, data = k.data, why = k.why, rule = key,
		act = function(c2, it)
			local r = PL.PullAct(c2, it)
			if not r then it.data.done = true it.till = GameTime() end
			return r
		end }
end

-- ------------------------------------------------------------------------------------------------ spikes (all)
-- PL-SPIKE: their lane is about to spike (both laners reach 3 before ours, or a lane item seen on one of them):
-- act before it happens for one wave. Returns why or nil.
function PL.SpikeSoon(ctx)
	if not PL.on("spike") then return nil end
	local m = PL.mem(ctx)
	local t = ctx.t or DotaTime()
	if m.spikeUntil ~= nil and t < m.spikeUntil then return m.spikeWhy end
	if t > laneEnd(ctx) or t < 60 then return nil end
	local foes = PL.LaneFoes(ctx, 15)
	if #foes == 0 then return nil end
	local mine = ctx.me.level or 1
	local lo, item = 99, nil
	for _, v in ipairs(foes) do
		lo = min(lo, v.level or 1)
		for name in pairs(SPIKE_ITEMS) do
			if v.items and v.items[name] and SPIKE_ITEMS[name] >= 0.08 then item = name end
		end
	end
	local why
	if #foes >= 2 and lo >= 3 and mine < 3 then why = "both at 3"
	elseif #foes >= 2 and lo >= 2 and mine <= 1 and t > U.knob("kl_pl_spike_l2", 140) then why = "a level behind both"
	elseif item ~= nil and not (m.spikeSeen and m.spikeSeen[item]) then why = item:gsub("item_", "") end
	if why == nil then return nil end
	if item ~= nil then m.spikeSeen = m.spikeSeen or {} m.spikeSeen[item] = true end
	-- one reaction per minute at most
	if m.spikeLast ~= nil and t - m.spikeLast < 60 then return nil end
	if not PL.does(ctx, "spike" .. floor(t / 30), 0.15, 0.95, 30) then return nil end
	m.spikeLast = t
	m.spikeUntil = t + U.knob("kl_pl_spike_s", 28)
	m.spikeWhy = why
	PL.note(ctx, "spike", "their spike coming (" .. why .. "): skip this wave", 10)
	return why
end
-- cores: experience only for a wave (out of their reach, inside the experience range)
function PL.SpikeLane(ctx, plan)
	if ctx.pos >= 4 or not PL.InLane(ctx) then return plan end
	if PL.SpikeSoon(ctx) == nil then return plan end
	plan.posture = "safe"
	plan.harass = 0
	plan.lastHit = min(plan.lastHit or 1, 0.5)
	plan.standOff = max(plan.standOff or 0, U.knob("kl_pl_spike_off", 380))
	plan.spike = true
	return plan
end

-- ------------------------------------------------------------------------------------------------ carry (pos 1)
PL.PUSHERS = { npc_dota_hero_gyrocopter = true, npc_dota_hero_alchemist = true, npc_dota_hero_warlock = true,
	npc_dota_hero_mirana = true, npc_dota_hero_pudge = true }
-- PL-WEAK: a lane read as lost (held losing reads, or the strength well under even) before the first spike: the
-- wave stays at our tower, no trades, no fights, until level 6 or a core item.
function PL.CarryWeak(ctx)
	if not PL.on("weak") then return false end
	local m = PL.mem(ctx)
	local since = CC.Spike(ctx)
	if since ~= nil then
		if m.weak then PL.note(ctx, "weakend", "spike: the weak lane is over", 30) end
		m.weak = nil
		return false
	end
	if m.weak then return true end
	local L = CC.mem(ctx).lane or {}
	local str, n = PL.Strength(ctx)
	local lost = (L.pressure or 0) > U.knob("kl_pl_weak_pressure", 20) or (n >= U.knob("kl_pl_weak_n", 6) and str < U.knob("kl_pl_weak_str", -0.15))
	if lost and PL.does(ctx, "weak", 0.2, 0.95, 20) then
		m.weak = true
		PL.note(ctx, "weak", string.format("weak lane (%.2f): farm under the tower until the spike", str), 30)
		return true
	end
	return false
end
-- PL-LVL6: a few creeps from 6 (with the rune or a window coming): stay in the wave and take every last hit.
function PL.NearSix(ctx)
	if not PL.on("lvl6") then return false end
	if (ctx.me.level or 1) ~= 5 then return false end
	local need = CC.call(ctx.bot, "GetXPNeededToLevel")
	-- (review 12) once per game: what the API answers, so a real game tells a missed roll from a nil
	local m = PL.mem(ctx)
	if not m.xpNoted then
		m.xpNoted = true
		PL.note(ctx, "xp", "level 5: GetXPNeededToLevel = " .. tostring(need), 1)
	end
	if type(need) ~= "number" or need > U.knob("kl_pl_six_xp", 160) then return false end
	local t = ctx.t or DotaTime()
	local kind, at = CC.NextRune(t, 0)
	local runeSoon = kind == "power" and at - t < U.knob("kl_pl_six_rune", 45)
	local behind = true
	for _, v in ipairs(PL.LaneFoes(ctx, 20)) do if (v.level or 1) >= 6 then behind = false end end
	if not (runeSoon or behind) then return false end
	return PL.does(ctx, "six", 0.2, 0.95, 20)
end
function PL.CarryLane(ctx, plan)
	if not PL.InLane(ctx) then return plan end
	if PL.CarryWeak(ctx) then
		plan.equilibrium = "freeze"
		plan.posture = (plan.posture == "safe") and "safe" or "farm"
		plan.harass = 0
		plan.deny = 1
		plan.standOff = max(plan.standOff or 0, min(U.knob("kl_pl_weak_off", 120), CC.MaxStandOff(ctx)))
		plan.weak = true
	end
	if PL.NearSix(ctx) then
		plan.lastHit = 1
		plan.lastHitForce = true
		plan.standOff = min(plan.standOff or 0, 0)
		if plan.posture == "safe" and (ctx.me.hpPct or 1) > 0.5 then plan.posture = "farm" end
		plan.six = true
		PL.note(ctx, "six", "a few creeps from 6: taking them", 15)
	end
	return PL.SpikeLane(ctx, plan)
end
-- PL-BIGBLOCK: their big camp by our lane, body-blocked at the minute when the support has no sentry in it.
function PL.BigBlock(ctx)
	if not PL.on("bigblock") or PL.PUSHERS[ctx.name or ""] then return nil end
	local t = ctx.t or DotaTime()
	if t < U.knob("kl_pl_bigblock_from", 50) or t > laneEnd(ctx) then return nil end
	local minute = floor(t / 60)
	local sec = t - minute * 60
	if sec < U.knob("kl_pl_bigblock_s", 53) or sec > 59.4 then return nil end
	local camp = PL.TheirCamp(ctx, ctx.lane, { "large" })
	if camp == nil or PL.SentryIn(ctx, camp) then return nil end
	local T = S.team(ctx)
	T.bigBlock = T.bigBlock or {}
	local claim = T.bigBlock[camp.key]
	if claim ~= nil and claim.minute == minute and claim.pid ~= ctx.pid then return nil end
	local d = U.dist(ctx.me.loc, camp.loc)
	if d > U.knob("kl_pl_bigblock_r", 1500) or d / max(200, ctx.me.ms or 300) > 60 - sec - 0.3 then return nil end
	if t >= 60 and S.campEmpty(ctx, camp) ~= true then return nil end
	if S.foesWithin(ctx, 1100, camp.loc) > 0 or (ctx.me.hpPct or 1) < 0.4 then return nil end
	if not PL.does(ctx, "bigblock" .. minute, 0.1, U.knob("kl_pl_bigblock_rate", 0.85), 30) then return nil end
	T.bigBlock[camp.key] = { pid = ctx.pid, minute = minute }
	return { kind = "custom", score = U.knob("kl_pl_bigblock_score", 0.62), src = "role", ttl = 1.5, lanePlay = true, modeKind = "laning", rule = "bigblock",
		loc = camp.loc, act = function(c2, it)
			local r = S.BlockAct(c2, it)
			if r == false then PL.mem(c2).blocked = floor((c2.t or DotaTime()) / 60) end
			return r
		end, data = { camp = camp, minute = minute }, why = "pos" .. ctx.pos .. " block their big camp" }
end
-- PL-CARRYPULL: the support is away (dead or far): the carry pulls our small camp to bring the wave back, when the
-- enemy cannot answer with their big camp (blocked, or none there).
function PL.CarryPull(ctx)
	if not PL.on("carrypull") or not PL.InLane(ctx) then return nil end
	local t = ctx.t or DotaTime()
	local run = PL.KeepPull(ctx, "carryPull", nil, U.knob("kl_pl_carrypull_score", 0.6))
	if run ~= nil then return run end
	if t < U.knob("sup_pull_from", 75) then return nil end
	local sup = S.allyByPos(ctx, 5)
	local front = CC.Front(ctx, ctx.lane)
	local away = sup == nil or sup.alive == false or sup.loc == nil or (front ~= nil and U.dist(sup.loc, front) > U.knob("kl_pl_sup_away", 2600))
	if not away then return nil end
	if CC.FrontAmount(ctx, ctx.lane) < U.knob("kl_pl_carrypull_front", 0.45) then return nil end
	local big = PL.TheirCamp(ctx, ctx.lane, { "large" })
	if big ~= nil and not PL.SentryIn(ctx, big) and PL.mem(ctx).blocked ~= floor(t / 60) and S.campEmpty(ctx, big) ~= true then return nil end
	if (ctx.me.hpPct or 1) < 0.45 then return nil end
	local d, why = PL.PullData(ctx, ctx.lane, "carrypull")
	if d == nil or not PL.CanPull(ctx, d) then return nil end
	if not PL.does(ctx, "cpull" .. d.minute .. floor(d.hitAt), 0.1, 0.9, 30) then return nil end
	return PL.KeepPull(ctx, "carryPull", d, U.knob("kl_pl_carrypull_score", 0.6), "pos1 pull: support away")
end
local function runeSpots()
	local out = {}
	local f = CC.api("GetRuneSpawnLocation")
	if f == nil then return out end
	for _, id in ipairs({ CC.api("RUNE_POWERUP_1") or 0, CC.api("RUNE_POWERUP_2") or 1 }) do
		local ok, loc = pcall(f, id)
		if ok and loc ~= nil then out[#out + 1] = { id = id, loc = loc } end
	end
	return out
end
PL.RuneSpots = runeSpots
-- an ally already on its way to (or at) that rune
local function allyOnRune(ctx, loc)
	for _, a in pairs((ctx.W and ctx.W.allies) or {}) do
		if a.alive and a.unit ~= ctx.bot and a.intent ~= nil and a.intent.kind == "rune" and a.intent.loc ~= nil and U.dist(a.intent.loc, loc) < 600 then return true end
	end
	return false
end
-- PL-RUNE6: level 6 and a power rune due: go when their mid is seen and not heading there (a player checks the map;
-- with their mid out of sight it does not gamble).
function PL.Rune6(ctx)
	if not PL.on("rune6") or not PL.InLane(ctx) or (ctx.me.level or 1) < 6 then return nil end
	local t = ctx.t or DotaTime()
	local kind, at = CC.NextRune(t, U.knob("kl_pl_rune_grace", 8))
	if kind ~= "power" then return nil end
	local best, bd
	for _, s in ipairs(runeSpots()) do
		local d = U.dist(ctx.me.loc, s.loc)
		if bd == nil or d < bd then best, bd = s, d end
	end
	if best == nil or bd > U.knob("kl_pl_rune6_r", 4200) then return nil end
	local ms = max(250, ctx.me.ms or 300)
	local travel = bd / ms
	if t < at - travel - U.knob("kl_pl_rune_lead", 3) + PL.late(ctx, "rune6", 6) or t > at + U.knob("kl_pl_rune_grace", 8) then return nil end
	if (ctx.me.hpPct or 1) < 0.5 or allyOnRune(ctx, best.loc) then return nil end
	local mid = PL.TheirMid(ctx)
	if mid == nil or not fresh(mid, U.knob("kl_pl_mid_fresh", 6)) then return nil end
	local theirs = U.dist(mid.loc, best.loc) / max(250, mid.ms or 300)
	if theirs < travel + U.knob("kl_pl_rune_margin", 3) then return nil end
	if CC.Risk(ctx, best.loc, 1200) > U.knob("kl_pl_rune6_risk", 0.8) then return nil end
	if not PL.does(ctx, "rune6" .. at, 0.15, 0.95, 60) then return nil end
	local fb = CC.GoHold(60)
	return { kind = "rune", loc = best.loc, score = U.knob("kl_pl_rune6_score", 0.62), src = "role", ttl = 2, lanePlay = true, rule = "rune6",
		data = { rune = best.id, at = at, runeKind = "power" }, act = CC.Exec("rune", fb),
		why = string.format("pos%d rune at 6 %d:%02d", ctx.pos, floor(at / 60), at % 60) }
end
function PL.CarryPropose(ctx, out)
	if not PL.InLane(ctx) then return end
	local list = { PL.BigBlock(ctx), PL.CarryPull(ctx), PL.Rune6(ctx) }
	for i = 1, 3 do if list[i] ~= nil then out[#out + 1] = list[i] end end
end

-- ------------------------------------------------------------------------------------------------ pulls (executor)
-- PL-AGGROPULL / PL-PULLHIT around the support layer's S.PullAct: before walking to the camp, one hit on an enemy
-- hero standing with their creeps (the creeps follow it toward our side, so the wave does not arrive before the
-- pull); after the lead, the pulled neutrals are hit until dead (or kl_pl_pullhit_s) so our wave walks back and
-- meets theirs just in front of our tower.
function PL.PullAct(ctx, intent)
	local d = intent.data
	local t = ctx.t or DotaTime()
	if d.stage == "finish" then
		if t > d.finishUntil then return false end
		local best, bh
		for _, c in ipairs(ctx.creeps.neutral or {}) do
			if U.valid(c) and d.to ~= nil and U.dist(c:GetLocation(), d.to) < U.knob("kl_pl_pullhit_r", 1100) then
				local hp = c:GetHealth()
				if bh == nil or hp < bh then best, bh = c, hp end
			end
		end
		if best == nil then return false end
		return ctx.act.attack(best, { kind = "farm" })
	end
	if d.hit == nil and not d.aggroDone and PL.on("aggropull") and (ctx.pos or 5) >= 4 then
		local walk = U.dist(ctx.me.loc, d.camp.loc) / max(200, ctx.me.ms or 300)
		if d.hitAt - t > walk + U.knob("kl_pl_aggro_spare", 3) then
			local foe
			for _, v in ipairs(ctx.foes or {}) do
				if v.live and v.unit ~= nil and v.loc and U.dist(v.loc, ctx.me.loc) < (ctx.me.range or 150) + 200 then foe = v break end
			end
			local near = 0
			for _, c in ipairs(ctx.creeps.enemy or {}) do
				if U.valid(c) and U.dist(c:GetLocation(), ctx.me.loc) < 600 then near = near + 1 end
			end
			local tw = ctx.towers and ctx.towers.enemy
			local underTower = tw ~= nil and U.valid(tw) and foe ~= nil and U.dist(tw:GetLocation(), foe.loc) < 900
			if foe ~= nil and near >= 2 and not underTower and (ctx.me.hpPct or 1) > 0.5 then
				d.aggroDone = true
				d.aggroed = t
				PL.note(ctx, "aggro", "aggro their wave before the pull", 10)
				return ctx.act.attack(foe.unit, { kind = "harass" })
			end
		else
			d.aggroDone = true
		end
	end
	local r
	local Acts = CC.mod("/kl/acts")
	if (ctx.pos or 5) <= 3 and Acts and Acts.pull then
		-- a core: the core's pull executor (it waits for its own swing to land before leading; the support layer's
		-- leads as soon as the order is given, which a melee carry walking in cannot afford)
		d.core = d.core or { camp = d.camp, to = d.to, hitAt = d.hitAt - floor(d.hitAt / 30) * 30, leadTime = U.knob("kl_pl_lead_s", 5) }
		if t > d.hitAt + 4 and d.core.pulled == nil then PL.PullFailed(ctx, d, "no neutral hit") return false end
		r = Acts.pull(ctx, { loc = d.camp.loc, data = d.core })
		if d.core.pulled ~= nil then d.hit = d.core.pulled end
	else
		r = S.PullAct(ctx, intent)
		if r == false and d.hit ~= nil and type(d.hit) ~= "number" then PL.PullFailed(ctx, d, "no neutral hit") end
	end
	if r == false and d.hit and d.stage == nil and PL.on("pullhit") and (ctx.me.hpPct or 1) > 0.4 then
		d.stage = "finish"
		d.finishUntil = t + U.knob("kl_pl_pullhit_s", 10)
		return true
	end
	return r
end

-- ------------------------------------------------------------------------------------------------ supports (4, 5)
-- PL-EDGE: the lane plan follows the stat edge against their support (or the laner beside it).
function PL.SupportLane(ctx, plan)
	if not PL.InLane(ctx) or not PL.on("edge") then return plan end
	local foes = PL.LaneFoes(ctx, 6)
	local v = PL.TheirSupport(ctx, foes) or foes[1]
	if v == nil then return plan end
	local e = PL.Edge(ctx, v)
	if not PL.does(ctx, "edge", 0.2, 0.95, 15) then return plan end
	local hi = U.knob("kl_pl_edge", 0.12)
	if e > hi and (ctx.me.hpPct or 1) > 0.5 then
		plan.harass = max(plan.harass or 0, U.clamp(U.knob("kl_pl_edge_harass", 0.55) + 0.3 * min(1, e), 0, 0.9))
		if plan.posture == "safe" and (ctx.me.hpPct or 1) > 0.6 then plan.posture = "trade" end
		plan.edge = e
	elseif e < -hi then
		plan.harass = min(plan.harass or 0, 0.1)
		plan.standOff = (plan.standOff or 0) + U.knob("kl_pl_edge_back", 100)
		plan.edge = e
	end
	if PL.SpikeSoon(ctx) ~= nil then plan.standOff = (plan.standOff or 0) + 150 plan.harass = min(plan.harass or 0, 0.1) end
	return plan
end
-- PL-PULLGATE: the pull goes only when nobody of theirs can contest it: no enemy hero seen near the camp or the way
-- to it, and their support is not stronger and close.
function PL.CanPull(ctx, p)
	if not PL.on("pullgate") then return true end
	local camp = p.camp
	for _, v in ipairs(CC.Enemies(ctx)) do
		if fresh(v, 3) then
			if U.dist(v.loc, camp.loc) < U.knob("kl_pl_contest_r", 1000) then return false, "contested" end
			if p.to ~= nil and U.dist(v.loc, p.to) < 700 then return false, "contested" end
		end
	end
	local sup = PL.TheirSupport(ctx)
	if sup ~= nil and fresh(sup, 4) and U.dist(sup.loc, camp.loc) < 2200 and PL.Edge(ctx, sup) < -U.knob("kl_pl_edge", 0.12) then return false, "their support stronger" end
	return true
end
-- PL-SENTRY: a sentry in their big pull camp (the spawn box), once while it lives.
function PL.SentryBig(ctx)
	if not PL.on("sentrybig") or not PL.InLane(ctx) then return nil end
	local t = ctx.t or DotaTime()
	if t < U.knob("kl_pl_sentry_from", 20) then return nil end
	local item, toggle = S.wardItem(ctx, "sen")
	if item == nil then return nil end
	local camp = PL.TheirCamp(ctx, ctx.lane, { "large" })
	if camp == nil or PL.SentryIn(ctx, camp) then return nil end
	local T = S.team(ctx)
	if T.senBig ~= nil and T.senBig.key == camp.key and t - T.senBig.at < 40 and T.senBig.pid ~= ctx.pid then return nil end
	if U.dist(ctx.me.loc, camp.loc) > U.knob("kl_pl_sentry_r", 2600) then return nil end
	if not S.calm(ctx, 0.4) or S.danger(ctx, camp.loc, 1000) > 0.5 then return nil end
	if not PL.does(ctx, "senbig" .. floor(t / 60), 0.15, 0.95, 60) then return nil end
	T.senBig = { key = camp.key, at = t, pid = ctx.pid }
	return { loc = camp.loc, item = item, toggle = toggle, kind = "sen", obj = "bigcamp", score = U.knob("kl_pl_sentry_score", 0.62) }
end
-- PL-MATCH: "stay" while their support is in our lane, "free" once it has gone (seen far, or long unseen after
-- laning with us), nil when unknown.
function PL.Match(ctx)
	if not PL.on("match") or not PL.InLane(ctx) then return nil end
	local m = PL.mem(ctx)
	local foes = PL.LaneFoes(ctx, 12)
	local sup = PL.TheirSupport(ctx, foes)
	local now = GameTime()
	if sup ~= nil then m.theirSup, m.theirSupAt = sup.pid, now end
	if m.theirSup == nil then return nil end
	local v = (ctx.view or {})[m.theirSup]
	if v == nil then return nil end
	local front = CC.Front(ctx, ctx.lane)
	local inLane = fresh(v, 12) and front ~= nil and U.dist(v.loc, front) < U.knob("kl_pl_lane_r", 2500)
	if not PL.does(ctx, "match", 0.2, 0.95, 20) then return nil end
	if inLane then return "stay" end
	if fresh(v, 15) or (m.theirSupAt ~= nil and now - m.theirSupAt > U.knob("kl_pl_match_gone", 25)) then return "free" end
	return nil
end
-- PL-TP: an ally caught (hit by heroes, enemies on it, not dying alone in a lost fight) far away: TP to it.
function PL.TpSave(ctx)
	if not PL.on("tpsave") then return nil end
	if (ctx.me.hpPct or 1) < U.knob("kl_pl_tp_hp", 0.5) or not CC.TPReady(ctx) then return nil end
	local m = PL.mem(ctx)
	m.caught = m.caught or {}
	local now = GameTime()
	local best, bv
	for pid, a in pairs((ctx.W and ctx.W.allies) or {}) do
		if pid ~= ctx.pid and a.alive and a.unit ~= nil and a.loc ~= nil then
			local d = U.dist(a.loc, ctx.me.loc)
			local okH, hit = pcall(a.unit.WasRecentlyDamagedByAnyHero, a.unit, 2.0)
			local on = 0
			for _, v in ipairs(CC.Enemies(ctx)) do
				if fresh(v, 2) and U.dist(v.loc, a.loc) < 900 then on = on + 1 end
			end
			if d > U.knob("kl_pl_tp_min", 3500) and okH and hit == true and on > 0 and (a.hpPct or 1) < U.knob("kl_pl_tp_ally_hp", 0.75) and (a.hpPct or 1) > 0.15 then
				m.caught[pid] = m.caught[pid] or now
				local v = (a.pos or 5) <= 3 and 1 or 0.7
				if bv == nil or v > bv then best, bv = a, v end
			else
				m.caught[pid] = nil
			end
		end
	end
	if best == nil then return nil end
	local wait = (ctx.P and ctx.P.react or 0.3) + PL.late(ctx, "tp", U.knob("kl_pl_tp_late", 4))
	if PL.perfect(ctx) then wait = 0 end
	if now - m.caught[best.pid] < wait then return nil end
	local gain, with = CC.JoinValue(ctx, { loc = best.loc, dist = U.dist(best.loc, ctx.me.loc) })
	if (with or 0.5) < U.knob("kl_pl_tp_odds", 0.45) then return nil end
	if not PL.does(ctx, "tp" .. best.pid, 0.2, 0.95, 10) then return nil end
	PL.note(ctx, "tp", "tp to " .. tostring(best.pid) .. ": caught", 10)
	return { kind = "tp", loc = U.toward(best.loc, ctx.base or best.loc, U.knob("kl_pl_tp_back", 350)), score = U.knob("kl_pl_tp_score", 0.8),
		src = "role", ttl = 4, why = "p" .. ctx.pos .. " tp: " .. tostring(best.pid) .. " caught" }
end
-- PL-WIN: how much a gank on this enemy is helped by the lane it stands in: our core there ahead in levels makes it
-- worth more, a lane already lost (our core two or more behind) worth less. The weight follows the nerve.
function PL.WinBonus(ctx, v)
	if not PL.on("wingank") or v == nil or v.loc == nil then return 0 end
	local best
	for pid, a in pairs((ctx.W and ctx.W.allies) or {}) do
		if pid ~= ctx.pid and a.alive and (a.pos or 9) <= 3 and a.loc ~= nil and U.dist(a.loc, v.loc) < U.knob("kl_pl_win_r", 1800) then
			local lead = (a.level or 1) - (v.level or 1)
			if best == nil or lead > best then best = lead end
		end
	end
	if best == nil then return 0 end
	local w = U.knob("kl_pl_win_w", 0.06) * (0.3 + 0.7 * PL.nerve(ctx))
	local b = w * U.clamp(best, -3, 3)
	if best <= -2 then b = b - U.knob("kl_pl_lost_pen", 0.1) * PL.nerve(ctx) end
	return b
end
-- PL-CYCLE: from 5:00 the support's rune trip after the stack (the stack itself is the support layer's StackPlan
-- with the cycle's rate; see pos4 / pos5). The power rune at the nearer spot, unless an ally is on it.
function PL.CycleRune(ctx)
	if not PL.on("cycle") then return nil end
	local t = ctx.t or DotaTime()
	if t < U.knob("kl_pl_cycle_from", 300) or t > U.knob("kl_pl_cycle_until", 900) then return nil end
	if PL.Match(ctx) == "stay" then return nil end
	local kind, at = CC.NextRune(t, 6)
	if kind ~= "power" then return nil end
	local best, bd
	for _, s in ipairs(runeSpots()) do
		local d = U.dist(ctx.me.loc, s.loc)
		if bd == nil or d < bd then best, bd = s, d end
	end
	if best == nil or bd > U.knob("kl_pl_cycle_rune_r", 4500) or allyOnRune(ctx, best.loc) then return nil end
	local travel = bd / max(200, ctx.me.ms or 300)
	if t < at - travel - 2 + PL.late(ctx, "cycrune", 6) or t > at + 6 then return nil end
	if not S.calm(ctx, 0.4) then return nil end
	if not PL.does(ctx, "cycle" .. at, 0.25, 0.95, 60) then return nil end
	return { rune = best.id, loc = best.loc, at = at }
end
-- the rune executor for a task (the task's intent is rebuilt each tick: the place travels in data.loc)
local runeHold = CC.GoHold(60)
function PL.RuneAct(ctx, intent)
	intent.loc = intent.loc or (intent.data and intent.data.loc)
	return CC.Exec("rune", runeHold)(ctx, intent)
end
function PL.CycleStackOpts(ctx, opts)
	if not PL.on("cycle") then return opts end
	local t = ctx.t or DotaTime()
	if t < U.knob("kl_pl_cycle_from", 300) or not PL.InLane(ctx) then return opts end
	if PL.Match(ctx) == "stay" then return opts end
	opts = opts or {}
	opts.rate = max(opts.rate or 0, U.knob("kl_pl_cycle_stack", 0.9))
	-- the pos 4 stacks for the mid, the pos 5 near its carry
	local who = S.allyByPos(ctx, ctx.pos == 4 and 2 or 1)
	opts.near = (who and who.loc) or opts.near
	opts.cycle = true
	return opts
end

-- ------------------------------------------------------------------------------------------------ mid (pos 2)
local function towerLoc(ctx, team, name)
	local g, id = CC.api("GetTower"), CC.api(name)
	if g == nil or id == nil then return nil end
	local ok, tw = pcall(g, team, id)
	if ok and tw ~= nil then return CC.call(tw, "GetLocation") end
	return nil
end
-- where the block ends: our mid tier 1 (on our high ground), moved by kl_pl_block_past toward the river
function PL.BlockStop(ctx)
	local loc = towerLoc(ctx, ctx.team, "TOWER_MID_1")
	if loc == nil and ctx.base ~= nil and ctx.enemyBase ~= nil then
		loc = U.toward(ctx.base, ctx.enemyBase, U.dist(ctx.base, ctx.enemyBase) * U.knob("kl_pl_block_amt", 0.4))
	end
	if loc == nil then return nil end
	if ctx.enemyBase ~= nil then loc = U.toward(loc, ctx.enemyBase, U.knob("kl_pl_block_past", 0)) end
	return loc
end
local function laneCreep(c)
	local n = CC.call(c, "GetUnitName") or ""
	return n:find("creep", 1, true) ~= nil or n:find("siege", 1, true) ~= nil
end
-- PL-BLOCK: the first mid wave walked to our high ground behind the hero (in front of the lead creep, a little to
-- the side). Stops at once when their wave comes unblocked (seen near our tower early), at our tower, or at 0:32.
-- The most lag the block may put on our wave: twice the shift of the meeting point it may cause, the shift light
-- (kl_pl_block_shift) and never bringing the meeting point within kl_pl_block_t1 of our tier 1 (`d.stop`). The meeting
-- point of two unblocked waves is taken as the middle between the two bases.
function PL.BlockLagCap(ctx, d)
	if d.lagCap ~= nil then return d.lagCap end
	local shift = U.knob("kl_pl_block_shift", 300)
	if ctx.base ~= nil and ctx.enemyBase ~= nil and d.stop ~= nil then
		local mid = Vector((ctx.base.x + ctx.enemyBase.x) / 2, (ctx.base.y + ctx.enemyBase.y) / 2, 0)
		shift = min(shift, U.dist(mid, d.stop) - U.knob("kl_pl_block_t1", 1200))
	end
	d.lagCap = max(0, 2 * shift)
	return d.lagCap
end
function PL.BlockOrder(ctx, d)
	local t = ctx.t or DotaTime()
	local stop = d.stop
	if t > U.knob("kl_pl_block_until", 32) then return nil, "time" end
	for _, c in ipairs(ctx.creeps.enemy or {}) do
		if U.valid(c) and laneCreep(c) and t < U.knob("kl_pl_block_unblocked", 24) and U.dist(c:GetLocation(), stop) < U.knob("kl_pl_block_seen", 1600) then
			return nil, "theirs unblocked"
		end
	end
	local lead, ld
	for _, c in ipairs(ctx.creeps.ally or {}) do
		if U.valid(c) and laneCreep(c) then
			local dd = U.dist(c:GetLocation(), stop)
			if ld == nil or dd < ld then lead, ld = c, dd end
		end
	end
	if lead == nil then
		if t > U.knob("kl_pl_block_wait", 14) then return nil, "no wave" end
		return { move = d.start }, "wait"
	end
	if ld < U.knob("kl_pl_block_done", 150) then return nil, "high ground" end
	local cl = lead:GetLocation()
	local dx, dy = U.dir(cl, stop)
	-- (review 14: OD's block held our wave to 220/s against their 316/s; the waves met 600 from his own tier 1, which
	-- then killed 23 creeps.) The lag the block has put on our lead creep (what an unblocked creep would have walked,
	-- less what it did) moves the meeting point toward us by half of it, against an unblocked wave of theirs. A light
	-- block only: the lag stops at 2 x kl_pl_block_shift, and earlier if the meeting point would come within
	-- kl_pl_block_t1 of our tier 1.
	if d.prevLead == lead and d.prevLoc ~= nil and d.prevT ~= nil and t > d.prevT then
		local walked = (cl.x - d.prevLoc.x) * dx + (cl.y - d.prevLoc.y) * dy
		d.lag = (d.lag or 0) + max(0, U.knob("kl_pl_creep_ms", 325) * (t - d.prevT) - walked)
	end
	d.prevLead, d.prevLoc, d.prevT = lead, cl, t
	if (d.lag or 0) >= PL.BlockLagCap(ctx, d) then return nil, string.format("enough (%d lag)", floor(d.lag or 0)) end
	d.side = d.side or 1
	local ahead = U.knob("kl_pl_block_ahead", 110) + (1 - PL.nerve(ctx)) * 60 * (PL.perfect(ctx) and 0 or Rating.Noise(ctx.bot, "plblk", 3))
	local side = U.knob("kl_pl_block_side", 35) * d.side
	local to = Vector(cl.x + dx * ahead - dy * side, cl.y + dy * ahead + dx * side, 0)
	-- swap sides when the creep is level with the hero (it walks round the side it is on)
	if U.dist(ctx.me.loc, cl) < 60 then d.side = -d.side end
	return { move = to, lead = lead }, "block"
end
function PL.Block(ctx)
	if not PL.on("block") or ctx.pos ~= 2 then return nil end
	local t = ctx.t or DotaTime()
	local m = PL.mem(ctx)
	if m.blockDone or t < U.knob("kl_pl_block_start", -25) or t > U.knob("kl_pl_block_until", 32) then return nil end
	if m.blockData == nil then
		local stop = PL.BlockStop(ctx)
		if stop == nil then m.blockDone = true return nil end
		if not PL.does(ctx, "block", 0.15, 0.95, 600) then m.blockDone = true PL.note(ctx, "noblock", "no creep block (rating)", 60) return nil end
		m.blockData = { stop = stop, start = U.toward(stop, ctx.base or stop, U.knob("kl_pl_block_from_d", 1700)) }
	end
	return { kind = "custom", score = U.knob("kl_pl_block_score", 0.6), src = "role", ttl = 0.6, lanePlay = true, modeKind = "laning", rule = "block", atWave = true,
		data = m.blockData, why = "pos2 creep block",
		act = function(c2, it)
			local o, why = PL.BlockOrder(c2, it.data)
			if o == nil then
				PL.mem(c2).blockDone = true
				PL.note(c2, "blockend", "block over: " .. why, 30)
				return false
			end
			return c2.act.move(o.move)
		end }
end
-- seconds until the next waves meet (they spawn every 30 s and meet about kl_pl_meet s later in mid,
-- kl_pl_meet_side in a side lane)
function PL.FreeSeconds(t, lane)
	local meet = (lane == nil or lane == LANE_MID) and U.knob("kl_pl_meet", 18) or U.knob("kl_pl_meet_side", 24)
	local nextMeet = math.ceil((t - meet) / 30) * 30 + meet
	if nextMeet <= t then nextMeet = nextMeet + 30 end
	return nextMeet - t
end
-- the wave is pushed: none of their creeps near, our front past the middle
function PL.Pushed(ctx)
	for _, c in ipairs(ctx.creeps.enemy or {}) do
		if U.valid(c) and U.dist(c:GetLocation(), ctx.me.loc) < U.knob("kl_pl_pushed_r", 1000) then return false end
	end
	return CC.FrontAmount(ctx, LANE_MID) > U.knob("kl_pl_pushed_front", 0.52)
end
-- the two camps of ours nearest the bot that it can take now
function PL.NearCamps(ctx, n)
	local list = {}
	for _, c in ipairs(CC.Camps()) do
		if c.team == ctx.team and c.tier ~= "ancient" then
			local d = U.dist(c.loc, ctx.me.loc)
			if d < U.knob("kl_pl_camps_r", 2800) and CC.CampState(ctx, c) and CC.CanFarm(ctx, c.tier) then list[#list + 1] = { c = c, d = d } end
		end
	end
	table.sort(list, function(a, b) return a.d < b.d end)
	local out = {}
	for i = 1, min(n or 2, #list) do out[#out + 1] = list[i].c end
	return out
end
-- PL-AFTER: the wave is pushed and there are seconds to spare: pressure with an edge, else the camps nearby (the rune
-- and the rotation are pos2's own intents, gated by PL.RuneOk and PL.RotateOk).
function PL.After(ctx)
	if not PL.on("after") or ctx.pos ~= 2 or not PL.InLane(ctx) then return nil end
	local t = ctx.t or DotaTime()
	if t < U.knob("kl_pl_after_from", 150) or not PL.Pushed(ctx) then return nil end
	local free = PL.FreeSeconds(t, LANE_MID)
	if free < U.knob("kl_pl_after_min", 8) then return nil end
	local win = floor((t + free) / 30)
	if not PL.does(ctx, "after" .. win, 0.25, 0.95, 30) then return nil end
	local m = PL.mem(ctx)
	-- pressure: a level or a rune over their mid, who is in sight
	local mid = PL.TheirMid(ctx)
	local rune = CC.RuneBuff(ctx)
	if mid ~= nil and fresh(mid, 5) and ((ctx.me.level or 1) > (mid.level or 1) or rune ~= nil) and (ctx.me.hpPct or 1) > 0.5 and PL.on("pressure") then
		local tw = towerLoc(ctx, ctx.enemyTeam or GetOpposingTeam(), "TOWER_MID_1")
		m.after = "pressure"
		return { kind = "push", lane = LANE_MID, rule = "pressure", loc = tw and U.toward(tw, ctx.base or tw, 300) or CC.Front(ctx, LANE_MID), score = U.knob("kl_pl_pressure_score", 0.6),
			src = "role", ttl = 1.5, lanePlay = true,
			why = string.format("pos2 pressure: lvl %d vs %d%s", ctx.me.level or 1, mid.level or 1, rune and " rune" or "") }
	end
	-- the camps: only with time for the walk and a clear
	local camps = PL.NearCamps(ctx, 2)
	if #camps > 0 then
		local c = camps[1]
		local need = U.dist(ctx.me.loc, c.loc) / max(250, ctx.me.ms or 300) * 2 + CC.ClearTime(ctx, c.tier)
		if need <= free + U.knob("kl_pl_after_slack", 6) then
			local route = {}
			for _, cc in ipairs(camps) do route[#route + 1] = { kind = "camp", loc = cc.loc, camp = cc } end
			m.after = "camps"
			return { kind = "farm", loc = c.loc, score = U.knob("kl_pl_camps_score", 0.6), src = "role", ttl = 1.5, lanePlay = true, rule = "camps",
				data = { route = route, camp = c }, why = string.format("pos2 wave pushed: %d camps, %ds free", #camps, floor(free)) }
		end
	end
	return nil
end
-- the power rune is worth contesting: health, mana and the key spell
function PL.RuneOk(ctx, kind)
	if not PL.on("runegate") or kind ~= "power" then return true end
	if (ctx.me.hpPct or 1) < U.knob("kl_pl_rune_hp", 0.5) or (ctx.me.manaPct or 1) < U.knob("kl_pl_rune_mana", 0.35) then return false end
	return PL.KeySpellReady(ctx) ~= false
end
-- a rotation (pos2's GankIntent shoves the wave first): level 6, a way back in time (mobile, haste, travels) or a TP for a sure kill; away
-- from mid at most kl_pl_rotate_s seconds
function PL.RotateOk(ctx, kc)
	if not PL.on("rotate") then return true end
	local t = ctx.t or DotaTime()
	local m = PL.mem(ctx)
	if (ctx.me.level or 1) < 6 then return false, "under 6" end
	local mid = CC.Front(ctx, LANE_MID)
	if m.awaySince ~= nil and t - m.awaySince > U.knob("kl_pl_rotate_s", 40) then
		if mid ~= nil and U.dist(ctx.me.loc, mid) < 1500 then m.awaySince = nil else return false, "away too long" end
	end
	local mobile = PL.Mobile(ctx)
	if not mobile and not (CC.TPReady(ctx) and (kc or 0) >= U.knob("kl_pl_rotate_kc", 0.85)) then return false, "immobile" end
	if (ctx.me.manaPct or 1) < 0.35 then return false, "mana" end
	return true
end
-- the clock for a rotation in progress (called on each pos2 tick)
function PL.RotateClock(ctx, ganking)
	local m = PL.mem(ctx)
	local t = ctx.t or DotaTime()
	local mid = CC.Front(ctx, LANE_MID)
	if ganking and m.awaySince == nil then m.awaySince = t end
	if not ganking and m.awaySince ~= nil and mid ~= nil and U.dist(ctx.me.loc, mid) < 1500 then m.awaySince = nil end
end
-- PL-NUKESTACK: a long-range nuke on the small camp at x:55 from the lane side; the lane is not left for long.
function PL.Nuke(ctx)
	for _, a in ipairs(ownAbilities(ctx)) do
		local sp = a.spec
		local r = sp.castRange
		if type(r) == "table" then r = r[min(#r, a.level)] end
		if not sp.ult and tagged(sp, "nuke") and (sp.behavior == "target" or sp.behavior == "point") and (tonumber(r) or 0) >= U.knob("kl_pl_nuke_range", 450) then
			return a, tonumber(r)
		end
	end
	return nil
end
function PL.NukeStack(ctx)
	if not PL.on("nukestack") or ctx.pos ~= 2 or not PL.InLane(ctx) then return nil end
	local t = ctx.t or DotaTime()
	if t < 60 then return nil end
	local minute = floor(t / 60)
	local sec = t - minute * 60
	if sec < U.knob("kl_pl_nuke_from", 48) or sec > 57 then return nil end
	local m = PL.mem(ctx)
	if m.nukeMinute == minute then return nil end
	local a, range = PL.Nuke(ctx)
	if a == nil or not S.ready(a.h) or (ctx.me.manaPct or 1) < U.knob("kl_pl_nuke_mana", 0.45) then return nil end
	local camp, cd
	for _, c in ipairs(CC.Camps()) do
		if c.team == ctx.team and c.tier == "small" then
			local d = U.dist(c.loc, ctx.me.loc)
			if d < U.knob("kl_pl_nuke_camp_r", 2000) and (cd == nil or d < cd) then camp, cd = c, d end
		end
	end
	if camp == nil or not CC.CampState(ctx, camp) then return nil end
	-- (C1a) only from the lane: the spot it casts from is by its wave, never a walk into the jungle
	local front = CC.Front(ctx, LANE_MID) or ctx.me.loc
	local stand = U.toward(camp.loc, front, max(200, (range or 500) - U.knob("kl_pl_nuke_pad", 80)))
	if U.dist(stand, front) > U.knob("kl_pl_nuke_lane", 700) then return nil end
	if not (PL.Pushed(ctx) or #(ctx.creeps.enemy or {}) == 0) then return nil end
	if S.foesWithin(ctx, 1200) > 0 and not PL.perfect(ctx) and PL.nerve(ctx) < 0.5 then return nil end
	if not PL.does(ctx, "nstack" .. minute, 0.15, 0.9, 30) then return nil end
	local castAt = U.knob("kl_pl_nuke_at", 55) + PL.late(ctx, "nstack", 2.5)
	return { kind = "custom", score = U.knob("kl_pl_nuke_score", 0.62), src = "role", ttl = 1, lanePlay = true, modeKind = "farm", loc = stand,
		rule = "nukestack", atWave = true,
		data = { camp = camp, ability = a.name, range = range or 500, minute = minute, castAt = castAt, behavior = a.spec.behavior, stand = stand },
		why = "pos2 nuke stack " .. U.short(a.name), act = PL.NukeStackAct }
end
function PL.NukeStackAct(ctx, intent)
	local d = intent.data
	local t = ctx.t or DotaTime()
	local minute = floor(t / 60)
	local sec = t - minute * 60
	if minute ~= d.minute or sec > 58.5 then return false end
	local stand = d.stand or U.toward(d.camp.loc, ctx.me.loc, max(200, d.range - U.knob("kl_pl_nuke_pad", 80)))
	if sec < d.castAt then
		if U.dist(ctx.me.loc, stand) > 60 then return ctx.act.move(stand) end
		return true
	end
	local target
	for _, c in ipairs(ctx.creeps.neutral or {}) do
		if U.valid(c) and U.dist(c:GetLocation(), d.camp.loc) < 500 then target = c break end
	end
	if target == nil then PL.mem(ctx).nukeMinute = minute return false end
	local o = { ability = d.ability, on = (d.behavior == "point") and "point" or "target", target = target, loc = target:GetLocation(), why = "nuke stack", walk = true, prio = 0.6 }
	local r = ctx.act.cast(o)
	if r == "cast" or r == true then
		PL.mem(ctx).nukeMinute = minute
		PL.note(ctx, "nstack", "nuke-stacked the small camp", 20)
		return false
	end
	return r ~= false and r ~= nil
end
-- PL-SIEGE: a siege creep in our wave at 5:00 / 10:00 / 15:00: push it into their tower.
function PL.SiegeLane(ctx, plan)
	if not PL.on("siege") then return plan end
	local t = ctx.t or DotaTime()
	if t < 290 or t > U.knob("kl_pl_siege_until", 960) then return plan end
	local into = t - floor(t / 300) * 300
	if into > U.knob("kl_pl_siege_s", 80) then return plan end
	local siege = false
	for _, c in ipairs(ctx.creeps.ally or {}) do
		local n = U.valid(c) and CC.call(c, "GetUnitName") or ""
		if n:find("siege", 1, true) and U.dist(c:GetLocation(), ctx.me.loc) < 1500 then siege = true break end
	end
	if not siege or plan.posture == "safe" or plan.weak or (ctx.me.hpPct or 1) < 0.5 then return plan end
	if not PL.does(ctx, "siege" .. floor(t / 300), 0.15, 0.95, 60) then return plan end
	plan.equilibrium = "push"
	plan.siege = true
	PL.note(ctx, "siege", "siege wave: pushing it into their tower", 60)
	return plan
end
function PL.MidLane(ctx, plan)
	if not PL.InLane(ctx) then return plan end
	plan = PL.SiegeLane(ctx, plan)
	return PL.SpikeLane(ctx, plan)
end
function PL.MidPropose(ctx, out)
	if not PL.InLane(ctx) then return end
	local list = { PL.Block(ctx), PL.NukeStack(ctx), PL.After(ctx) }
	for i = 1, 3 do if list[i] ~= nil then out[#out + 1] = list[i] end end
end

-- ------------------------------------------------------------------------------------------------ offlane (pos 3)
-- PL-RECOVER: a lane that cannot be won (held losing reads): clear the wave by our tower, pull, take no trades, wait
-- for level 6 or a team-mate's gank; then push their tower for a while.
function PL.OffState(ctx, st)
	local m = PL.mem(ctx)
	local t = ctx.t or DotaTime()
	if not PL.on("recover") or not PL.InLane(ctx) then m.recover = nil return nil end
	local last = m.offAt or t
	local dt = min(1, max(0, t - last))
	m.offAt = t
	m.loseT = (m.loseT or 0) * math.exp(-dt / 60) + ((st == "lose") and dt or 0)
	if st == "lose" then m.notLoseSince = nil elseif m.notLoseSince == nil then m.notLoseSince = t end
	if m.recover and m.notLoseSince ~= nil and t - m.notLoseSince >= U.knob("kl_pl_recover_clear", 8) then
		-- (review 13) the lane is no longer lost: back to the normal lane
		m.recover = nil
		m.loseT = 0
		PL.note(ctx, "recoverend", "lane no longer lost: recovery over", 20)
		return nil
	end
	if m.recover then
		-- the way out: level 6, or a team-mate (not the lane's own support) come to gank
		local gank = false
		for pid, a in pairs((ctx.W and ctx.W.allies) or {}) do
			if pid ~= ctx.pid and a.alive and a.loc ~= nil and a.pos ~= 4 and (a.pos or 9) ~= 3 and U.dist(a.loc, ctx.me.loc) < U.knob("kl_pl_gank_r", 1600) then gank = true end
		end
		if (ctx.me.level or 1) >= 6 or gank then
			m.recover = nil
			m.loseT = 0
			m.pushUntil = t + U.knob("kl_pl_recover_push", 35)
			PL.note(ctx, "recoverend", gank and "help came: push their tower" or "level 6: push their tower", 20)
			return "push"
		end
		return "recover"
	end
	if m.pushUntil ~= nil and t < m.pushUntil then return "push" end
	if t >= U.knob("kl_pl_recover_from", 180) and m.loseT > U.knob("kl_pl_recover_s", 15) and (ctx.me.level or 1) < 6 and PL.does(ctx, "recover", 0.2, 0.95, 30) then
		m.recover = true
		PL.note(ctx, "recover", "lane can't be won: recovery plan", 30)
		return "recover"
	end
	return nil
end
function PL.OffLane(ctx, plan, st)
	if not PL.InLane(ctx) then return plan end
	local s = PL.OffState(ctx, st)
	if s == "recover" then
		plan.posture = (plan.posture == "safe" and (ctx.me.hpPct or 1) < 0.5) and "safe" or "farm"
		plan.harass = min(plan.harass or 0, 0.05)
		plan.lastHit = 1
		plan.deny = 1
		plan.standOff = max(plan.standOff or 0, min(U.knob("kl_pl_recover_off", 100), CC.MaxStandOff(ctx)))
		-- the wave on our half is cleared (it resets near our tower); further out it is held
		plan.equilibrium = (CC.FrontAmount(ctx, ctx.lane) < U.knob("kl_pl_recover_front", 0.45)) and "push" or "hold"
		plan.recover = true
	end
	return PL.SpikeLane(ctx, plan)
end
function PL.OffPropose(ctx, out)
	if not PL.InLane(ctx) then return end
	local m = PL.mem(ctx)
	local t = ctx.t or DotaTime()
	if not m.recover and m.offPull ~= nil then m.offPull = nil end       -- (review 13) no pull left over after the plan
	if m.recover and PL.on("recoverpull") then
		local run = PL.KeepPull(ctx, "offPull", nil, U.knob("kl_pl_offpull_score", 0.6))
		if run == nil then
			local d = PL.PullData(ctx, ctx.lane, "offpull")
			if d ~= nil and PL.CanPull(ctx, d) and PL.does(ctx, "opull" .. d.minute .. floor(d.hitAt), 0.1, 0.9, 30) then
				run = PL.KeepPull(ctx, "offPull", d, U.knob("kl_pl_offpull_score", 0.6), "pos3 recovery pull")
			end
		end
		if run ~= nil then out[#out + 1] = run end
	end
	if m.pushUntil ~= nil and t < m.pushUntil and (ctx.me.hpPct or 1) > 0.5 then
		local tw = ctx.towers and ctx.towers.enemy
		local odds = (ctx.fight and ctx.fight.odds) or 0.5
		if tw ~= nil and U.valid(tw) and odds >= U.knob("kl_pl_push_odds", 0.45) then
			out[#out + 1] = { kind = "push", lane = ctx.lane, loc = tw:GetLocation(), score = U.knob("kl_pl_offpush_score", 0.6), src = "role", ttl = 1.5, rule = "recoverpush",
				lanePlay = true, why = "pos3 push their tower after the recovery" }
		end
	end
end

-- ------------------------------------------------------------------------------------------------ the wave first (cores)
-- (C1a, rootcause-creeps.md) A core's job in the first 10 minutes is its wave. Before kl_pl_wave_until a role intent of
-- a pos 1-3 that takes it away from its wave (its place more than kl_pl_wave_r from the lane front and from the bot
-- standing at its creeps) runs only:
--   * when the wave is pushed out (none of their creeps within 1000, the bot at its lane) and the next waves meet more
--     than kl_pl_wave_free (15) s from now: the trip may last until then; or
--   * for a rune within kl_pl_rune_path (600) of its way to the lane front, from the moment it has to leave for it.
-- Everything else of the role is dropped from the proposals (knob kl_pl_wavefirst 0: as before). Supports are free.
local function segDist(p, a, b)
	local abx, aby = b.x - a.x, b.y - a.y
	local l2 = abx * abx + aby * aby
	local f = 0
	if l2 > 1 then f = U.clamp(((p.x - a.x) * abx + (p.y - a.y) * aby) / l2, 0, 1) end
	local px, py = a.x + abx * f, a.y + aby * f
	return math.sqrt((p.x - px) ^ 2 + (p.y - py) ^ 2)
end
PL.SegDist = segDist
-- the rule name an intent is counted under
function PL.RuleOf(it)
	if it == nil then return "?" end
	return it.rule or ((it.why or ""):match("^pos%d ([%a%d]+)")) or it.kind or "?"
end
-- Does this intent leave the wave, and if so may it? Returns ok, why.
function PL.WaveOk(ctx, it)
	local t = ctx.t or DotaTime()
	if (ctx.pos or 5) >= 4 or t >= U.knob("kl_pl_wave_until", 600) or not PL.on("wavefirst") then return true, "free" end
	if it.src ~= "role" or it.urgent or it.kind == "lane" or it.kind == "fight" or it.kind == "retreat" or it.kind == "heal" then return true, "not a trip" end
	local front = CC.Front(ctx, ctx.lane)
	if front == nil then return true, "no front" end
	local loc = it.loc or (U.isRec(it.target) and it.target.loc) or nil
	if loc == nil or it.atWave then return true, "at the wave" end
	local r = U.knob("kl_pl_wave_r", 900)
	if U.dist(loc, front) <= r then return true, "at the wave" end
	local m = PL.mem(ctx)
	m.pass = m.pass or {}
	local key = PL.RuleOf(it)
	-- (review 13) the budget: once a core has spent kl_pl_away_budget s away from its wave on role trips, no more
	local spent = 0
	for _, v in pairs((ctx.stats and ctx.stats.plAway) or {}) do spent = spent + v end
	if spent >= U.knob("kl_pl_away_budget", 48) then return false, string.format("away budget spent (%ds)", floor(spent)) end
	if m.pass[key] ~= nil and t < m.pass[key] then return true, "trip on" end
	-- a rune on the way, at its moment
	if it.kind == "rune" and it.data and it.data.at then
		local at = it.data.at
		local travel = U.dist(ctx.me.loc, loc) / max(250, ctx.me.ms or 300)
		if segDist(loc, ctx.me.loc, front) <= U.knob("kl_pl_rune_path", 600) and t >= at - travel - U.knob("kl_pl_rune_lead_w", 4) then
			m.pass[key] = at + U.knob("kl_pl_rune_wait_w", 6)
			return true, "rune on the way"
		end
	end
	-- the wave pushed out, the next one far enough
	local atLane = U.dist(ctx.me.loc, front) < U.knob("kl_pl_wave_at", 1600)
	local creeps = false
	for _, c in ipairs(ctx.creeps.enemy or {}) do
		if U.valid(c) and U.dist(c:GetLocation(), ctx.me.loc) < 1000 then creeps = true break end
	end
	local free = PL.FreeSeconds(t, ctx.lane)
	if atLane and not creeps and free > U.knob("kl_pl_wave_free", 15) then
		m.pass[key] = t + free - U.knob("kl_pl_wave_back", 4)
		return true, "wave pushed"
	end
	return false, creeps and "wave here" or (atLane and string.format("next wave in %ds", floor(free)) or "away from the lane")
end
-- Drops a core's role intents (from index n0 + 1) that would leave the wave, and counts what was refused.
function PL.WaveFilter(ctx, out, n0)
	PL.AwayClock(ctx)
	if (ctx.pos or 5) >= 4 then return end
	local m = PL.mem(ctx)
	local i = (n0 or 0) + 1
	while i <= #out do
		local it = out[i]
		local ok, why = PL.WaveOk(ctx, it)
		if ok then i = i + 1
		else
			table.remove(out, i)
			m.refused = m.refused or {}
			local key = PL.RuleOf(it)
			m.refused[key] = (m.refused[key] or 0) + 1
			PL.note(ctx, "wf" .. key, "stays at the wave: no " .. key .. " (" .. why .. ")", 20)
		end
	end
end
-- Seconds away from the wave per rule (the running role intent, the bot more than kl_pl_away_r from its lane front),
-- for a core before 10:00. Kept in ctx.stats.plAway; a KLL line at 5:00 and 10:00.
function PL.AwayClock(ctx)
	if (ctx.pos or 5) >= 4 then return end
	local m = PL.mem(ctx)
	local t = ctx.t or DotaTime()
	local last = m.awayAt
	m.awayAt = t
	local st = ctx.stats
	if st == nil then return end
	st.plAway = st.plAway or {}
	if last ~= nil and t > last and t < U.knob("kl_pl_wave_until", 600) + 1 then
		local dt = min(1, t - last)
		local it = ctx.mem.intent
		local front = CC.Front(ctx, ctx.lane)
		if it ~= nil and it.src == "role" and front ~= nil and U.dist(ctx.me.loc, front) > U.knob("kl_pl_away_r", 1000) then
			local key = PL.RuleOf(it)
			st.plAway[key] = (st.plAway[key] or 0) + dt
		end
	end
	for _, mark in ipairs({ 300, 600 }) do
		if t >= mark and (m.awayMark or 0) < mark then
			m.awayMark = mark
			local parts, total = {}, 0
			for k, v in pairs(st.plAway) do parts[#parts + 1] = string.format("%s=%d", k, floor(v + 0.5)) total = total + v end
			table.sort(parts)
			U.note(ctx.bot, string.format("KLL p%d away %d:00 %ds %s", ctx.pos or 0, mark / 60, floor(total + 0.5), table.concat(parts, " ")):sub(1, 99))
		end
	end
end

-- ------------------------------------------------------------------------------------------------ items (all)
-- PL-ITEMS: the early slots by the lane, once the lane has been read for kl_pl_items_n seconds (between
-- kl_pl_items_from and kl_pl_items_until). Only parts ahead of the first big item move; the pro build stays the base.
-- Strong: boots, then Orb of Venom (melee) / Blight Stone (ranged); a support: Blood Grenade. Weak: boots, Ring of
-- Protection, a salve. A melee mid: Quelling Blade before anything else.
local function shopQueue(ctx)
	if ctx.mem.shopQ ~= nil then return ctx.mem.shopQ end
	local ok, Shop = pcall(require, GetScriptDirectory() .. "/kl/own/shop")
	if ok and type(Shop) == "table" and Shop.Queue then
		local okQ, q = pcall(Shop.Queue, ctx)
		if okQ and type(q) == "table" then return q end
	end
	return nil
end
PL.ShopQueue = shopQueue
local function itemExists(name)
	local D = CC.ItemData()
	if next(D) == nil then return true end
	return D[name] ~= nil
end
-- index of the first queue entry at or after `from` whose part (or item) is `name`, or nil
local function findIn(q, from, name)
	for i = from, #q do if q[i].part == name or q[i].of == name then return i end end
	return nil
end
-- put `name` (a one-part item) at position `at`: moved up when it is further back, inserted when it is not there
local function bringUp(q, at, name, ofName)
	local i = findIn(q, at, name)
	if i ~= nil and q[i].part == name then
		if i ~= at then
			local e = table.remove(q, i)
			table.insert(q, at, e)
		end
		return true
	end
	if not itemExists(name) then return false end
	table.insert(q, at, { part = name, of = ofName or name, pl = true })
	return true
end
PL.BringUp = bringUp
function PL.Itemize(ctx)
	if not PL.on("items") then return nil end
	local m = PL.mem(ctx)
	local t = ctx.t or DotaTime()
	if m.itemsDone and (m.qbDone or ctx.pos ~= 2) then return nil end
	if not U.every(m, "items", 1) then return nil end
	local q = shopQueue(ctx)
	if q == nil then return nil end
	local at = max(1, ctx.mem.shopI or 1)
	-- a melee mid: Quelling Blade
	if ctx.pos == 2 and not m.qbDone and PL.on("qb") then
		m.qbDone = true
		if ctx.me.melee and not CC.HasItem(ctx, "item_quelling_blade") and findIn(q, 1, "item_quelling_blade") == nil then
			bringUp(q, at, "item_quelling_blade")
			at = at + 1
			PL.note(ctx, "qb", "melee mid: Quelling Blade", 600)
		end
	end
	if m.itemsDone then return nil end
	if t < U.knob("kl_pl_items_from", 75) then return nil end
	if t > U.knob("kl_pl_items_until", 330) then m.itemsDone = true return nil end
	local str, n = PL.Strength(ctx)
	if n < U.knob("kl_pl_items_n", 10) then return nil end
	m.itemsDone = true
	local hi = U.knob("kl_pl_items_str", 0.08)
	local kind = (str > hi and "strong") or (str < -hi and "weak") or nil
	if kind == nil then return nil end
	-- a weak player does not adapt the build
	if not PL.does(ctx, "items", 0.15, 0.95, 600) then return nil end
	local list
	if kind == "strong" then
		if (ctx.pos or 1) >= 4 then list = { "item_boots", "item_blood_grenade" }
		elseif ctx.me.melee then list = { "item_boots", "item_orb_of_venom" }
		else list = { "item_boots", "item_blight_stone" } end
	else
		list = { "item_boots", "item_ring_of_protection", "item_flask" }
	end
	local added = {}
	for _, name in ipairs(list) do
		local have = CC.HasItem(ctx, name) or (name == "item_boots" and (CC.HasItem(ctx, "item_phase_boots") or CC.HasItem(ctx, "item_power_treads")
			or CC.HasItem(ctx, "item_arcane_boots") or CC.HasItem(ctx, "item_tranquil_boots")))
		if not have and bringUp(q, at, name) then
			at = at + 1
			added[#added + 1] = name:gsub("item_", "")
		end
	end
	m.itemized = kind
	PL.note(ctx, "items", string.format("%s lane (%.2f): %s first", kind, str, table.concat(added, ", ")), 600)
	return kind, added
end

return PL
