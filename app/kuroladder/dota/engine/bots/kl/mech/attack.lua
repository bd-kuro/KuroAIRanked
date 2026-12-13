-- KuroLadder engine: the right-click. One swing state machine for last hits, denies, harass and fights.
--   * a swing that has started is never interrupted before its attack point (no order of any kind is issued);
--   * after the attack point the backswing is cut by the next order, as far as the bot's hands allow (aaCancel);
--   * reach is edge to edge (attack range + both hulls);
--   * last hits and denies are timed from the creep's predicted health when the hit lands (attack point, turn,
--     projectile flight, the other attackers' swings and shots).
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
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
		s.nextStart = last - ctx.me.ap + ctx.me.aps        -- swings begin one attack time apart
	end
	if s.fired then return false end
	if not U.seen(s.target) then s.target = nil return false end
	if ctx.me.stunned or ctx.me.disarmed or ctx.me.hexed then s.target = nil return false end
	if s.animAt == nil then
		-- in reach with the attack (about) ready: from here the turn and the swing belong to the hit
		local tl = s.target:GetLocation()
		if U.dist(ctx.me.loc, tl) <= U.reach(ctx.bot, s.target) + 15 and t >= s.ready - 0.05 then
			s.animAt = max(t, s.ready) + U.turnTime(ctx.bot, tl, ctx.turnRate) * 1.5
			s.heldAt = t
		elseif t > s.startedAt + 3 then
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
	return M.Cooldown(ctx) + walk + U.turnTime(ctx.bot, tl, ctx.turnRate) + me.ap + fly, walk
end

-- Start a swing. Returns false when the bot is committed to another one.
function M.Start(ctx, target, kind)
	local s = sw(ctx)
	if M.Committed(ctx) then return s.target == target end
	local t = GameTime()
	if s.target == target and not s.fired and U.seen(target) and t - s.startedAt < 3 then return true end     -- already ordered
	local ready = max(t, s.nextStart)
	ctx.bot:Action_AttackUnit(target, true)
	s.target, s.kind = target, kind
	s.startedAt = t
	s.ready = ready
	s.animAt = nil
	s.fired = false
	ctx.acted = "attack"
	M.Committed(ctx)
	return true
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
	if s.target ~= nil and not s.fired then s.target, s.animAt = nil, nil end      -- the move replaced an attack order not yet begun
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
	local best, bestScore, bestKind
	local prep, prepWait
	local prepEnemy, prepEnemyWait
	local reachWalk = (me.melee and 350 or 250)
	if plan ~= nil and plan.noWalk then reachWalk = 0 end
	local denyShare = (plan and plan.deny) or 1
	local noLastHits = plan ~= nil and plan.lastHit ~= nil and plan.lastHit <= 0      -- a support leaves them to its core
	-- ... except the creeps its core cannot get: the core is dead or away, or the creep is out of the core's reach
	local core = nil
	if noLastHits and plan.protect ~= nil then
		local a = ctx.W.allies[plan.protect]
		if a ~= nil and a.alive and a.unit ~= nil then core = a.unit end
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
				allowed = core == nil or U.dist(core:GetLocation(), c:GetLocation()) > U.reach(core, c) + (core:GetAttackRange() > 300 and 100 or 300)
			end
			if allowed and enemy and safeOnly then
				for _, v in ipairs(ctx.foes) do
					if v.live and v.loc and U.dist(v.loc, c:GetLocation()) < (v.range or 150) + 250 and ctx.fight.odds < 0.5 then allowed = false end
				end
				if allowed and U.dist(me.loc, c:GetLocation()) > U.reach(bot, c) + 350 * plan.lastHit then allowed = false end
			end
			if allowed and take ~= nil then
				local okT, v = pcall(take, ctx, c, enemy)
				if okT and v == false then allowed = false end
			end
			if allowed then
				local d = U.dist(me.loc, c:GetLocation())
				if d <= U.reach(bot, c) + reachWalk then
					local id = idOf(c)
					local dmg = M.Damage(ctx, c)
					local delay = M.LandDelay(ctx, c)
					-- the bot's own estimate of when its hit lands is off by its timing error
					local err = Rating.Noise(bot, "lh" .. id, 4) * P.lhErr
					local w = Predict.Window(bot, c, dmg, max(0.02, delay + err), me.aps, 3.5)
					local skip = false
					if enemy then
						if Rating.Roll(bot, "lhl" .. id, P.lhLapse, 8) then skip = true end
					else
						if not Rating.Roll(bot, "dn" .. id, P.denyRate * denyShare, 8) then skip = true end
					end
					if (w.go or w.prime) and not seenSet[c] then
						seenSet[c] = true
						if enemy then stats.lhSeen = stats.lhSeen + 1 else stats.denySeen = stats.denySeen + 1 end
					end
					if not skip then
						if w.go then
							-- the creep worth most first; a last hit before a deny
							local score = (enemy and 100 or 40) + (c:GetAttackRange() > 300 and 20 or 0) - w.hp * 0.01 - d * 0.005
							if bestScore == nil or score > bestScore then best, bestScore, bestKind = c, score, enemy and "lh" or "deny" end
						elseif w.prime and enemy and P.s >= U.knob("kl_prime_from", 0.45) then
							local score = 10 - d * 0.005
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
	if best ~= nil then
		if M.InBackswing(ctx) then return "swing" end
		if s.target == best and not s.fired then return "swing" end       -- already on its way to this one
		M.Start(ctx, best, bestKind)
		s.fly = me.projSpeed > 0 and U.dist(me.loc, best:GetLocation()) / me.projSpeed or 0
		if bestKind == "lh" then stats.lhTried = stats.lhTried + 1 elseif bestKind == "deny" then stats.denyTried = stats.denyTried + 1 end
		return "swing"
	end
	-- walking up to a creep that is no longer there to take: drop it (the caller's next move replaces the order)
	if s.target ~= nil and not s.fired and (s.kind == "lh" or s.kind == "deny" or s.kind == "prime") then
		if M.Committed(ctx) then return "swing" end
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
