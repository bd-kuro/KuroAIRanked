-- KuroLadder engine: the right-click. One swing state machine for last hits, denies, harass and fights.
--   * a swing that has started is never interrupted before its attack point (no order of any kind is issued);
--   * after the attack point the backswing is cut by the next order, as far as the bot's hands allow (aaCancel);
--   * reach is edge to edge (attack range + both hulls);
--   * last hits and denies are timed from the creep's predicted health when the hit lands (attack point, turn,
--     projectile flight, the other attackers' swings and shots).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Threat = require(GetScriptDirectory() .. "/kl/threat")
local Predict = require(GetScriptDirectory() .. "/kl/predict")
local M = {}
local max, min = math.max, math.min

local IDS = setmetatable({}, { __mode = "k" })
local nextId = 0
local function idOf(u)
	local id = IDS[u]
	if id == nil then nextId = nextId + 1 id = nextId IDS[u] = id end
	return id
end
M.IdOf = idOf

local function sw(ctx)
	local m = ctx.mem
	if m.sw == nil then m.sw = { startedAt = -99, firedAt = -99, nextStart = -99, ready = -99 } end
	return m.sw
end

-- seconds of the swing after the attack point that a move order can cut
local function backswing(ctx)
	return min(0.5, max(0.1, 0.3 * ctx.me.aps))
end

-- The game's own word on whether the bot is inside an attack animation before its attack point (activity 1503 /
-- 1504 with the cycle under the attack point: what the old base reads). nil = the game does not say.
function M.LiveSwing(ctx)
	local bot = ctx.bot
	local okA, act = pcall(bot.GetAnimActivity, bot)
	local okC, cyc = pcall(bot.GetAnimCycle, bot)
	if not okA or not okC or type(act) ~= "number" or type(cyc) ~= "number" then return nil end
	if act ~= 1503 and act ~= 1504 then return false end
	return cyc < bot:GetAttackPoint()
end

-- The swing in progress, if its animation has begun and its attack point has not passed. While this is true the
-- bot must not be given any order: any order during the attack point cancels the hit.
-- (Walking up to the target after the order is not a commitment: s.animAt is set once the bot stands in reach,
-- facing the target, with its attack ready.)
function M.Committed(ctx)
	local s = sw(ctx)
	if s.target == nil then return false end
	local t = GameTime()
	local last = ctx.bot:GetLastAttackTime() or -1
	if last >= s.startedAt - 0.001 and last > s.firedAt then
		s.firedAt = last                                   -- the attack went off
		s.fired = true
		-- how long this swing really took against what was expected, when it started from a standstill in reach:
		-- the bot learns its own delay (order lag, turn, the real attack point) and leads its next hits by it
		if s.expectFire ~= nil and s.clean then
			-- (two frames of that are the order reaching the game and the bot seeing the hit go out: the timing
			-- rules already live with those)
			-- (review 2: Sven's ran to +251 ms.) Only swings that started in reach and were not walked or
			-- re-ordered on the way count (s.clean), and the learned delay stays within +-0.12 s.
			local lim = U.knob("kl_swing_bias_max", 0.12)
			local e = U.clamp(last - s.expectFire - U.knob("kl_swing_frames", 0.06), -lim, lim)
			local m = ctx.mem
			m.swingBias = U.clamp((m.swingBias or 0) * 0.8 + e * 0.2, -lim, lim)
			m.swingN = (m.swingN or 0) + 1
		end
		s.nextStart = last - ctx.me.ap + ctx.me.aps        -- swings begin one attack time apart
	end
	if s.fired then return false end
	if not U.seen(s.target) then s.target = nil return false end
	if ctx.me.stunned or ctx.me.disarmed or ctx.me.hexed then
		if ctx.mem.try ~= nil then ctx.mem.dropWhy = (ctx.me.stunned and "stun") or (ctx.me.hexed and "hex") or "disarm" end
		s.target = nil
		return false
	end
	-- the animation itself says a swing is under way: committed whatever the bookkeeping thinks
	if M.LiveSwing(ctx) == true then
		if s.animAt == nil then s.animAt = t end
		return true
	end
	if s.animAt == nil then
		-- in reach with the attack (about) ready: from here the turn and the swing belong to the hit
		local tl = s.target:GetLocation()
		if U.dist(ctx.me.loc, tl) <= U.reach(ctx.bot, s.target) + 15 and t >= s.ready - 0.05 then
			s.animAt = max(t, s.ready) + U.turnTime(ctx.bot, tl, ctx.turnRate) * 1.5
			s.heldAt = t
		elseif t > s.startedAt + 3 then
			ctx.mem.dropWhy = "reach"
			M.Drop(ctx)
			return false
		else
			return false
		end
	end
	if t > s.animAt + ctx.me.ap + 0.25 then
		-- it should have fired by now
		if U.dist(ctx.me.loc, s.target:GetLocation()) > U.reach(ctx.bot, s.target) + 15 then
			s.animAt = nil                                  -- the target stepped out of reach: the bot is walking after it again
			return false
		end
		if t <= s.animAt + ctx.me.ap + 0.8 then return true end      -- still in reach: a slow turn, the swing is on its way
		ctx.mem.dropWhy = "slow"
		M.Drop(ctx)
		return false
	end
	return true
end
-- Give up an attack order that has not reached its attack point. The order is taken back with a stop, so it cannot
-- begin its swing later, unnoticed, and be cut by the next move. Never called inside a swing.
function M.Drop(ctx)
	local s = sw(ctx)
	if s.target ~= nil and not s.fired then
		ctx.bot:Action_ClearActions(true)
		ctx.acted = "stop"
	end
	s.target, s.animAt = nil, nil
end
-- A swing was ordered and the bot is still walking or turning to it.
function M.Approaching(ctx)
	local s = sw(ctx)
	return s.target ~= nil and not s.fired and U.seen(s.target) and not M.Committed(ctx)
end
-- Is the bot still held by the part of the backswing its hands do not cut?
function M.InBackswing(ctx)
	local s = sw(ctx)
	if not s.fired or s.target == nil then return false end
	local keep = backswing(ctx) * (1 - ctx.P.aaCancel)
	return GameTime() < s.firedAt + keep
end
function M.Busy(ctx) return M.Committed(ctx) or M.InBackswing(ctx) end
function M.Target(ctx) return sw(ctx).target end
-- seconds until the next swing can start
function M.Cooldown(ctx)
	return max(0, sw(ctx).nextStart - GameTime())
end
-- seconds from "attack now" to the damage landing on `target` (turn, attack point, projectile), from where the bot stands
function M.LandDelay(ctx, target)
	local me = ctx.me
	local tl = target:GetLocation()
	local d = U.dist(me.loc, tl)
	local walk = max(0, d - U.reach(ctx.bot, target)) / max(100, me.ms)
	local fly = 0
	if me.projSpeed > 0 then fly = max(0, min(d, U.reach(ctx.bot, target)) - U.hull(target)) / me.projSpeed end
	-- + what its swings have been taking beyond that (learned, see Committed), + a fixed lead (knob kl_lh_lead)
	local lag = ctx.mem.swingBias or 0
	if math.abs(lag) < U.knob("kl_swing_dead", 0.03) or (ctx.mem.swingN or 0) < 4 then lag = 0 end
	lag = max(-0.15, lag) + U.knob("kl_lh_lead", 0) + (ctx.mem.lhLead or 0)
	return M.Cooldown(ctx) + walk + U.turnTime(ctx.bot, tl, ctx.turnRate) + me.ap + fly + lag, walk
end

-- Start a swing. Returns false when the bot is committed to another one.
function M.Start(ctx, target, kind)
	local s = sw(ctx)
	if M.Committed(ctx) then return s.target == target end
	local t = GameTime()
	if s.target == target and not s.fired and U.seen(target) and t - s.startedAt < 3 then return true end     -- already ordered
	local ready = max(t, s.nextStart)
	local tl0 = target:GetLocation()
	-- "clean" = standing well inside reach, facing it, attack ready: nothing but the swing between order and hit
	s.clean = U.dist(ctx.me.loc, tl0) <= U.reach(ctx.bot, target) - 25 and U.angleTo(ctx.bot, tl0) <= 20 and ready <= t + 0.01
	s.expectFire = ready + U.turnTime(ctx.bot, tl0, ctx.turnRate) + ctx.me.ap
	ctx.bot:Action_AttackUnit(target, true)
	s.target, s.kind = target, kind
	s.startedAt = t
	s.ready = ready
	s.animAt = nil
	s.fired = false
	ctx.acted = "attack"
	if kind == "lh" or kind == "deny" then M.TryOpen(ctx, target, kind) end
	M.Committed(ctx)
	return true
end

-- ------------------------------------------------------------------------------------------- what became of each try
-- Every last-hit or deny swing ordered is followed to its end and counted once:
--   got      the bot's last-hit / deny count went up
--   early    the hit landed and the creep lived (swung too soon)
--   late     the swing went out but the creep was dead before the hit landed (someone else took it)
--   lost     the creep died before the swing went out
--   dropped  the bot took the order back (the picture changed) or was stopped
-- For late and lost, `err` gathers how long before the bot's expected landing time the creep died.
local OUT = { "got", "early", "late", "lost", "dropped" }
M.OUTCOMES = OUT
function M.TryOpen(ctx, target, kind)
	local m = ctx.mem
	if m.try ~= nil then
		if m.try.target == target and m.try.kind == kind then return end      -- the same try, ordered again
		m.dropWhy = "swap"
		M.TryClose(ctx, "dropped")
	end
	-- one try per creep: going at the same creep again within three seconds is the same try
	local again = m.tryLast ~= nil and m.tryLast[1] == target and m.tryLast[2] == kind and GameTime() - m.tryLast[3] < 3
	m.tryLast = { target, kind, GameTime() }
	if again then
		local key = (kind == "deny" and "dn_" or "lh_") .. "dropped"
		if (ctx.stats[key] or 0) > 0 and m.lastTry ~= nil and m.lastTry.outcome == "dropped" then
			ctx.stats[key] = ctx.stats[key] - 1
			-- (review 9: the reason count was not taken back with it: Bounty Hunter showed 24 "stun" for 1 drop)
			local wk = "drop_" .. tostring(m.lastTry.why or "other")
			if (ctx.stats[wk] or 0) > 0 then ctx.stats[wk] = ctx.stats[wk] - 1 end
		end
	elseif kind == "lh" then ctx.stats.lhTried = ctx.stats.lhTried + 1 else ctx.stats.denyTried = ctx.stats.denyTried + 1 end
	local fly = ctx.me.projSpeed > 0 and U.dist(ctx.me.loc, target:GetLocation()) / ctx.me.projSpeed or 0
	m.try = { target = target, kind = kind, at = GameTime(), land = GameTime() + (M.LandDelay(ctx, target)), fly = fly,
		lh = ctx.bot:GetLastHits(), dn = ctx.bot:GetDenies() }
end
function M.TryClose(ctx, outcome, diedAt, unsure)
	local m = ctx.mem
	local tr = m.try
	if tr == nil then return end
	m.try = nil
	local st = ctx.stats
	local key = (tr.kind == "deny" and "dn_" or "lh_") .. outcome
	st[key] = (st[key] or 0) + 1
	-- why a planned hit was given up: the intent changed / the plan no longer held / another target took the order /
	-- never got in reach / the swing never came / four seconds passed / other
	local why = nil
	if outcome == "dropped" then
		why = m.dropWhy or "other"
		st["drop_" .. why] = (st["drop_" .. why] or 0) + 1
	end
	m.dropWhy = nil
	if (outcome == "late" or outcome == "lost") and diedAt ~= nil then
		st.tryErrN = (st.tryErrN or 0) + 1
		st.tryErrSum = (st.tryErrSum or 0) + (tr.land - diedAt)
	end
	-- hitting late again and again, the bot starts its swings a little sooner; hitting early, a little later
	-- (what a player does by feel). Bounded, and only from swings that went out.
	if tr.kind == "lh" or tr.kind == "deny" then
		local step = U.knob("kl_lh_adapt", 0.012)
		if unsure then step = 0 end
		if outcome == "late" then m.lhLead = math.min(U.knob("kl_lh_adapt_max", 0.2), (m.lhLead or 0) + step)
		elseif outcome == "early" then m.lhLead = math.max(-0.1, (m.lhLead or 0) - step * 1.5) end
	end
	m.lastTry = { kind = tr.kind, outcome = outcome, err = diedAt and (tr.land - diedAt) or nil, at = GameTime(), why = why }
end
-- once a frame
function M.TryStep(ctx)
	local m = ctx.mem
	local tr = m.try
	if tr == nil then return end
	local t = GameTime()
	local s = sw(ctx)
	local bot = ctx.bot
	local credited = (tr.kind == "deny" and bot:GetDenies() > tr.dn) or (tr.kind == "lh" and bot:GetLastHits() > tr.lh)
	local gone = not U.seen(tr.target)
	if gone and tr.diedAt == nil then tr.diedAt = t end
	local mine = s.target == tr.target or tr.firedAt ~= nil
	if tr.firedAt == nil and s.target == tr.target and s.fired then tr.firedAt = s.firedAt end
	if credited then return M.TryClose(ctx, "got") end
	if tr.firedAt ~= nil then
		local landed = tr.firedAt + tr.fly
		if gone then
			-- give the scoreboard a moment to credit the kill before calling it someone else's
			if t - tr.diedAt > 0.25 then
				-- dead before the hit arrived = late; alive when it arrived and killed by someone after = early
				-- (L6 arena: a creep that died a frame or two AFTER the bot's hit was being called "late", which
				-- pushed the lead up, which made the hits earlier still.) Late only if it was dead before the hit
				-- arrived; within two frames either way nothing is learned from it.
				if tr.diedAt < landed - 0.04 then return M.TryClose(ctx, "late", tr.diedAt) end
				if tr.diedAt > landed + 0.04 then return M.TryClose(ctx, "early") end
				return M.TryClose(ctx, "late", tr.diedAt, true)
			end
		elseif t > landed + 0.2 then
			return M.TryClose(ctx, "early")
		end
		return
	end
	if gone then
		if t - tr.diedAt > 0.25 then return M.TryClose(ctx, "lost", tr.diedAt) end
		return
	end
	if not mine or t - tr.at > 4 then
		if mine then m.dropWhy = "time"
		elseif m.dropWhy == nil then
			local k = ctx.intent and ctx.intent.kind or "?"
			m.dropWhy = (k ~= "lane") and "intent" or (s.target ~= nil and "swap" or "other")
		end
		return M.TryClose(ctx, "dropped")
	end
end
-- A swing ordered by something else (an attack-modifier spell cast on the target): take it as ours.
function M.Note(ctx, target, kind)
	local s = sw(ctx)
	local t = GameTime()
	s.target, s.kind, s.startedAt, s.ready, s.animAt, s.fired = target, kind, t, math.max(t, s.nextStart), nil, false
	M.Committed(ctx)
end

-- A move that respects the swing: nothing during the attack point, and the uncut part of the backswing is waited out.
function M.Move(ctx, loc)
	if M.Busy(ctx) then return false end
	local m = ctx.mem
	-- do not spam the same move every frame (orders per minute are a human's)
	if m.moveLoc ~= nil and U.dist2(m.moveLoc, loc) < 30 * 30 and GameTime() - (m.moveAt or -9) < 0.25 then return true end
	ctx.bot:Action_MoveToLocation(loc)
	local s = sw(ctx)
	if s.target ~= nil and not s.fired then                                       -- the move replaced an attack order not yet begun
		if m.try ~= nil and m.dropWhy == nil then m.dropWhy = "move" end
		s.target, s.animAt = nil, nil
	end
	m.moveLoc, m.moveAt = loc, GameTime()
	ctx.acted = "move"
	return true
end

-- The damage one of this bot's hits does to `target` (the low end of its roll, so a "go" is a sure kill).
function M.Damage(ctx, target)
	local dmg = ctx.me.dmg
	local ok, var = pcall(ctx.bot.GetBaseDamageVariance, ctx.bot)
	if ok and type(var) == "number" and var > 0 then dmg = dmg - 0.4 * var end
	if ctx.hero and ctx.hero.AttackBonus then
		local okB, b = pcall(ctx.hero.AttackBonus, ctx, target)
		if okB and type(b) == "number" then dmg = dmg + b end
	end
	return Predict.Physical(target, dmg)
end

-- ------------------------------------------------------------------------------------------- last hits and denies
-- plan: the role's lane plan (deny share etc.). Returns
--   "swing"  a last hit or deny swing was started or is in progress
--   "prep", creep, seconds   the next chance is `seconds` away: stand ready for it
--   nil      nothing to take
function M.LastHit(ctx, plan)
	local bot, P, me = ctx.bot, ctx.P, ctx.me
	local s = sw(ctx)
	local stats = ctx.stats
	if M.Committed(ctx) then return "swing" end
	-- (L10a: Jugg opened tries inside Blade Fury, which disarms him.) No hit can be planned while it cannot attack.
	if me.disarmed or me.stunned or me.hexed then
		-- (review 9: which modifier disarms it, once per modifier, for the trace)
		if me.disarmed and not me.stunned and not me.hexed then
			local seen = ctx.mem.disarmSeen or {}
			ctx.mem.disarmSeen = seen
			local okN, n = pcall(bot.NumModifiers, bot)
			if okN and type(n) == "number" and not seen._done then
				for i = 0, n - 1 do
					local okM, name = pcall(bot.GetModifierName, bot, i)
					if okM and type(name) == "string" and not seen[name] and (name:find("disarm") or name:find("fury") or name:find("walk") or name:find("invis")) then
						seen[name] = true
						U.note(bot, "KLW disarmed by " .. name)
					end
				end
			end
		end
		return nil
	end
	-- how the last swing ended
	if s.fired and s.kind ~= nil and s.scored ~= s.startedAt and (s.kind == "lh" or s.kind == "deny") then
		local landBy = s.firedAt + (s.fly or 0) + 0.12
		if GameTime() >= landBy then
			s.scored = s.startedAt
			if s.target ~= nil and U.seen(s.target) then stats.lhMiss = stats.lhMiss + 1 end
		end
	end
	Predict.Observe(bot, 1200)
	local seenSet = ctx.mem.lhSet
	if seenSet == nil then seenSet = setmetatable({}, { __mode = "k" }) ctx.mem.lhSet = seenSet end
	-- why each enemy creep in view was not (yet) a try, for the trace (stats.lua counts it when the creep dies
	-- unseen): "plan" = the lane plan forbade it, "far" = outside the scan, "lapse", "walk" = too long a walk,
	-- "wait" = no moment came when one hit would kill it
	local why = ctx.mem.lhWhy
	if why == nil then why = setmetatable({}, { __mode = "k" }) ctx.mem.lhWhy = why end
	ctx.mem.lhScanAt = GameTime()
	local best, bestScore, bestKind
	local prep, prepWait
	local prepEnemy, prepEnemyWait
	local reachWalk = (me.melee and U.knob("kl_lh_walk_melee", 450) or U.knob("kl_lh_walk_ranged", 350)) * Rating.ByNerve(bot, 0.7, 1.15)
	if plan ~= nil and plan.noWalk then reachWalk = 0 end
	local denyShare = (plan and plan.deny) or 1
	-- supports deny one or two creeps in ten minutes in real games at every rank (benchmarks dn10, pos 4 and 5)
	-- (ceiling first: with perfect hands every deny that is there is played, by every position; what holds the
	-- real ranks back is their deny rate (rating.lua denyRate), and for supports the share below)
	if P.perfect then denyShare = 1
	elseif ctx.pos ~= nil and ctx.pos >= 4 then denyShare = denyShare * U.knob("kl_sup_deny", 0.2) end
	local noLastHits = plan ~= nil and plan.lastHit ~= nil and plan.lastHit <= 0      -- a support leaves them to its core
	-- ... except the creeps its core cannot get: the core is dead or away, or the creep is out of the core's reach
	local core = nil
	if noLastHits and plan.protect ~= nil then
		local a = ctx.W.allies[plan.protect]
		if a ~= nil and a.alive and a.unit ~= nil then core = a.unit end
	end
	-- whatever the plan says, a support (pos 4, 5) beside a living core of its team leaves the last hits to him
	-- (Review 2: the earlier exceptions let Crystal Maiden farm the safe lane for 21.) Now: with a core of its team
	-- alive within 2500 (he can walk to any creep here before it dies) a support takes no last hits at all; with
	-- no core about it takes a small share (kl_sup_alone_share), the rest it leaves to the creeps.
	local supShare = nil
	if ctx.pos ~= nil and ctx.pos >= 4 and U.knob("kl_sup_yield", 1) == 1 and not (plan ~= nil and plan.lastHitForce) then
		noLastHits, core, supShare = false, nil, U.knob("kl_sup_alone_share", 0.3)
		for _, a in pairs(ctx.W.allies) do
			if a.alive and a.unit ~= bot and (a.pos or 9) <= 3 and a.unit ~= nil and U.dist(a.loc, me.loc) < U.knob("kl_sup_core_near", 2500) then
				noLastHits, core, supShare = true, a.unit, nil
				break
			end
		end
	end
	-- lastHit between 0 and 1: only the safe ones (no walking toward a hero that wins the trade)
	local safeOnly = plan ~= nil and plan.lastHit ~= nil and plan.lastHit > 0 and plan.lastHit < 1
	local take = plan ~= nil and plan.take or nil
	for pass = 1, 2 do
		local enemy = pass == 1
		local list = enemy and ctx.creeps.enemy or ctx.creeps.ally
		for i = 1, #list do
			local c = list[i]
			local allowed = U.seen(c) and (enemy or c:GetHealth() < c:GetMaxHealth() * 0.5)
			if allowed and enemy and noLastHits then
				allowed = core == nil
				-- (root-cause review: a third of the lane creeps died to creeps with two heroes a side standing
				-- there.) A creep its core cannot get to (he is more than his reach + 400 from it) is gold for
				-- nobody: the support takes it. One he can reach stays his.
				if not allowed and U.knob("kl_sup_take", 1) == 1 and U.seen(core) then
					local okR, cr = pcall(U.reach, core, c)
					if okR and type(cr) == "number" and U.dist(core:GetLocation(), c:GetLocation()) > cr + U.knob("kl_sup_take_far", 600) then allowed = true end
				end
			end
			if allowed and enemy and safeOnly then
				for _, v in ipairs(ctx.foes) do
					-- (L6: Axe, 1 against 2, was allowed half the creeps that died beside him: a lane like that reads
					-- under 0.5 all day.) Only creeps right under a hero's nose, and only when the bot is hurt.
					if v.live and v.loc and U.dist(v.loc, c:GetLocation()) < (v.range or 150) + 100 and ctx.fight.odds < 0.35 and me.hpPct < 0.6 then allowed = false end
				end
				-- (review 13: the pos 3 "lane lost" plan stands 450 back (standOff) with lastHit 0.5, so its own
				-- spot was outside reach + 175 and Omniknight took no creep for nine minutes.) The plan's own
				-- stand-off is inside the allowance.
				if allowed and U.dist(me.loc, c:GetLocation()) > U.reach(bot, c) + 350 * plan.lastHit + (plan.standOff or 0) then allowed = false end
			end
			if allowed and enemy and supShare ~= nil and not Rating.Roll(bot, "suplh" .. idOf(c), supShare, 10) then allowed = false end
			if allowed and take ~= nil then
				local okT, v = pcall(take, ctx, c, enemy)
				if okT and v == false then allowed = false end
			end
			-- (L9: BB took 728 from towers, Sniper 682 and died under one at level 2.) In lane a creep is taken only
			-- from a place outside the enemy tower's range.
			if allowed and plan ~= nil and plan.noTower then
				local tw = ctx.towers.enemy
				if tw ~= nil and U.valid(tw) then
					local cl, tl = c:GetLocation(), tw:GetLocation()
					local stand = U.toward(cl, me.loc, math.min(U.reach(bot, c) - 10, U.dist(me.loc, cl)))
					-- (inside the range only under the tower-aggro rule: two of our creeps in it and the tower
					-- not on the bot; Threat.Tower is 0.15 then)
					if U.dist(stand, tl) < tw:GetAttackRange() + U.hull(tw) + me.hull + 40
						and Threat.Tower(ctx, tw, stand) > U.knob("kl_tower_farm", 0.15) then allowed = false end
				end
			end
			if enemy and not allowed then why[c] = "plan" end
			if allowed then
				local d = U.dist(me.loc, c:GetLocation())
				if enemy then why[c] = "far" end
				if d <= U.reach(bot, c) + reachWalk then
					if enemy then why[c] = "wait" end
					local id = idOf(c)
					local dmg = M.Damage(ctx, c)
					local delay = M.LandDelay(ctx, c)
					-- the bot's own estimate of when its hit lands is off by its timing error
					local err = Rating.Noise(bot, "lh" .. id, 4) * P.lhErr
					-- an enemy hero who can reach this creep will go for it too, and the race is decided by a few
					-- hundredths: the bot starts that much sooner on a contested creep (kl_contest_lead)
					local contest = 0
					for _, v in ipairs(ctx.foes) do
						if v.live and v.loc and U.dist(v.loc, c:GetLocation()) <= (v.range or 150) + 120 then contest = U.knob("kl_contest_lead", 0.05) break end
					end
					-- (+ the two frames between the order and the swing beginning, which the delay left out; and a
					-- hit has to land kl_lh_margin before the bot's own to be counted as landed)
					-- (a contested creep is taken on a thinner margin, not on a longer pretended delay)
					local w = Predict.Window(bot, c, dmg, max(0.02, delay + err + U.knob("kl_lh_latency", 0)), me.aps, 3.5,
						-- (waiting out a near-simultaneous hit is a skill: the margin shrinks with the bot's
						-- timing error, from all of it at the top to a fifth at 4000 and below)
						max(0.014, U.knob("kl_lh_margin", 0.07) * U.clamp(1.3 - (P.lhErr or 0) / U.knob("kl_lh_margin_err", 0.1), 0.35, 1) - contest * 0.4))
					local skip = false
					if enemy then
						if Rating.Roll(bot, "lhl" .. id, P.lhLapse, 8) then skip = true why[c] = "lapse" end
					else
						if not Rating.Roll(bot, "dn" .. id, P.denyRate * denyShare, 8) then skip = true end
					end
					-- a try already ordered on this creep stands through small swings of the prediction (L5: Axe took
					-- 14 of 36 tries back): it is dropped only if the creep will be dead first or clearly survives
					if c == s.target and not s.fired and not w.go and not w.lost and w.hp <= dmg * U.knob("kl_try_keep", 1.25) then
						w.go = true
					end
					if (w.go or w.prime) and not seenSet[c] then
						seenSet[c] = true
						if enemy then stats.lhSeen = stats.lhSeen + 1 else stats.denySeen = stats.denySeen + 1 end
					end
					if not skip then
						-- a hit that needs a long walk first is a guess (the creep moves, the path bends): not from afar
						local _, walkT = M.LandDelay(ctx, c)
						-- (nor one whose swing cannot begin for a while yet: with the attack still cooling the "go"
						-- is a forecast 1.5 s out, and a third of those creeps died to something else first)
						local cdLeft = M.Cooldown(ctx)
						if w.go and cdLeft > U.knob("kl_lh_max_cd", 0.3) and not (c == s.target and not s.fired) then
							w.go = false
							w.wait = cdLeft - U.knob("kl_lh_max_cd", 0.3)
						end
						if w.go and walkT > U.knob("kl_lh_max_walk", 0.45) then
							w.go = false
							w.wait = 0
							if enemy then why[c] = "walk" end
						end
						if w.go then
							-- the creep worth most first; a last hit before a deny
							local score = (enemy and 100 or 40) + (c:GetAttackRange() > 300 and 20 or 0) - w.hp * 0.01 - d * 0.005
							if bestScore == nil or score > bestScore then best, bestScore, bestKind = c, score, enemy and "lh" or "deny" end
						elseif w.prime and enemy and P.s >= U.knob("kl_prime_from", 0.45) then
							-- (review 14: in 9 of 24 real tower kills that needed a prime the core hit another
							-- creep.) A prime that is now or never (the creep dies within kl_prime_urgent s) goes
							-- before a deny; a last hit that is due still goes first.
							local score = 10 - d * 0.005
							if w.dies ~= nil and w.dies < U.knob("kl_prime_urgent", 1.5) then score = 70 - d * 0.005 end
							if bestScore == nil or score > bestScore then best, bestScore, bestKind = c, score, "prime" end
						elseif w.wait ~= nil then
							if enemy and (prepEnemyWait == nil or w.wait < prepEnemyWait) then prepEnemy, prepEnemyWait = c, w.wait end
							if (prepWait == nil or w.wait < prepWait) and (enemy or prep == nil) then prep, prepWait = c, w.wait end
						end
					end
				end
			end
		end
	end
	-- a deny or a prime hit must not cost the last hit that comes before the next swing would be ready
	if best ~= nil and bestKind ~= "lh" and prepEnemyWait ~= nil and prepEnemyWait < me.aps + 0.35 then
		best = nil
	end
	-- prime bookkeeping (review 13: nothing showed whether priming works): issued / then got / then lost
	do
		local m = ctx.mem
		if m.primeC ~= nil and not U.seen(m.primeC) then
			if bot:GetLastHits() > (m.primeLh or 0) and GameTime() - (m.primeGone or GameTime()) < 0.5 then stats.prime_got = (stats.prime_got or 0) + 1
			else stats.prime_lost = (stats.prime_lost or 0) + 1 end
			m.primeC = nil
		elseif m.primeC ~= nil then
			m.primeLh, m.primeGone = bot:GetLastHits(), GameTime()
		end
		if best ~= nil and bestKind == "prime" and m.primeC ~= best and not (s.target == best and not s.fired) then
			stats.prime = (stats.prime or 0) + 1
			m.primeC, m.primeLh, m.primeGone = best, bot:GetLastHits(), GameTime()
		end
	end
	if best ~= nil then
		if M.InBackswing(ctx) then return "swing" end
		if s.target == best and not s.fired then s.noGoAt = nil return "swing" end       -- already on its way to this one
		M.Start(ctx, best, bestKind)
		s.fly = me.projSpeed > 0 and U.dist(me.loc, best:GetLocation()) / me.projSpeed or 0

		return "swing"
	end
	-- walking up to a creep that is no longer there to take: drop it (the caller's next move replaces the order)
	if s.target ~= nil and not s.fired and (s.kind == "lh" or s.kind == "deny" or s.kind == "prime") then
		if M.Committed(ctx) then return "swing" end
		-- (review 6: Jugg tried 40 times at 26 chances. The window closed for a frame during the walk in, the
		-- order was taken back, and the next frame the same creep was a go again.) The plan has to be off for a
		-- quarter of a second before the order is taken back.
		local t = GameTime()
		if s.noGoAt == nil or s.noGoFor ~= s.target then s.noGoAt, s.noGoFor = t, s.target end
		if t - s.noGoAt < U.knob("kl_replan_hold", 0.25) and U.seen(s.target) then return "swing" end
		s.noGoAt, s.noGoFor = nil, nil
		ctx.mem.dropWhy = "replan"
		M.Drop(ctx)
	end
	if prepEnemy ~= nil then return "prep", prepEnemy, prepEnemyWait end
	if prep ~= nil then return "prep", prep, prepWait end
	return nil
end

-- ------------------------------------------------------------------------------------------- hitting a unit (orb-walk, kite)
-- opts.kite: keep this far from `opts.from` (a unit or E record) between swings; opts.chase: close in between swings.
-- Returns true when an order was issued or the bot is mid-swing.
function M.Hit(ctx, target, opts)
	local bot, me = ctx.bot, ctx.me
	if M.Committed(ctx) then return true end
	if not U.seen(target) then return false end
	local tl = target:GetLocation()
	local d = U.dist(me.loc, tl)
	local reach = U.reach(bot, target)
	local cd = M.Cooldown(ctx)
	local turn = U.turnTime(bot, tl, ctx.turnRate)
	if d <= reach and cd <= turn + 0.03 then
		if M.InBackswing(ctx) then return true end
		return M.Start(ctx, target, (opts and opts.kind) or "hit")
	end
	if M.InBackswing(ctx) then return true end
	if d > reach then
		-- close the gap: to just inside reach, leading a moving target
		local goal = tl
		local okE, ext = pcall(target.GetExtrapolatedLocation, target, 0.3)
		if okE and ext ~= nil then goal = ext end
		return M.Move(ctx, U.toward(me.loc, goal, max(40, U.dist(me.loc, goal) - reach + 40)))
	end
	-- in reach, the next swing is not ready yet
	if opts and opts.kite and opts.from ~= nil and opts.from.loc ~= nil and cd > 0.12 then
		local fl = opts.from.loc
		local fd = U.dist(me.loc, fl)
		if fd < opts.kite then
			-- step away, but only as far as keeps the target in reach when the swing is ready
			local step = min(opts.kite - fd, me.ms * max(0, cd - turn - 0.05))
			if step > 25 then return M.Move(ctx, U.away(me.loc, fl, step)) end
		end
	elseif opts and opts.chase and cd > 0.12 then
		local step = min(d - 60, me.ms * (cd - 0.05))
		if step > 30 then return M.Move(ctx, U.toward(me.loc, tl, step)) end
	end
	return true
end

return M
