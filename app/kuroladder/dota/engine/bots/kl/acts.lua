-- KuroLadder engine: executors. An intent says what the bot is doing; the functions here do it, one order per
-- frame at most, always through the swing and cast layers.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Attack = require(GetScriptDirectory() .. "/kl/mech/attack")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local Items = require(GetScriptDirectory() .. "/kl/mech/items")
local Tp = require(GetScriptDirectory() .. "/kl/mech/tp")
local Move = require(GetScriptDirectory() .. "/kl/move")
local Threat = require(GetScriptDirectory() .. "/kl/threat")
local Fight = require(GetScriptDirectory() .. "/kl/fight")
local Heroes = require(GetScriptDirectory() .. "/kl/heroes/init")
local M = {}
local max, min = math.max, math.min

-- Spells and items for the situation. Returns true when an order took the frame (a cast, or walking into range).
function M.Spells(ctx)
	local okH, order = pcall(Heroes.Think, ctx, ctx.sit)
	if not okH then
		ctx.stats.errors = ctx.stats.errors + 1
		ctx.mem.lastError = tostring(order)
		order = nil
	end
	if ctx.mem.combo ~= nil then return Cast.RunCombo(ctx) end
	local item = Items.Think(ctx)
	if item ~= nil and (order == nil or (item.prio or 0.5) > (order.prio or 0.5)) then order = item end
	if order == nil then return false end
	local res = Cast.Issue(ctx, order)
	return res == "cast" or res == "walk"
end

local function nearestFoe(ctx, maxDist)
	local best, bd
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc and v.unit ~= nil and U.seen(v.unit) then
			local d = U.dist(ctx.me.loc, v.loc)
			if d <= (maxDist or 1e9) and (bd == nil or d < bd) then best, bd = v, d end
		end
	end
	return best, bd
end
M.NearestFoe = nearestFoe

-- ------------------------------------------------------------------------------------------------ lane
function M.lane(ctx, intent)
	local bot, me, P = ctx.bot, ctx.me, ctx.P
	local plan = ctx.role.Lane(ctx)
	if ctx.hero.Lane then
		local ok, p2 = pcall(ctx.hero.Lane, ctx, plan)
		if ok and type(p2) == "table" then plan = p2 end
	end
	ctx.lanePlan = plan
	-- not at the lane: go there (teleport when it is far and safe)
	local front = GetLaneFrontLocation(ctx.team, intent.lane or ctx.lane, 0)
	if #ctx.creeps.enemy == 0 and #ctx.creeps.ally == 0 and front ~= nil then
		local d = U.dist(me.loc, front)
		if d > 1500 then
			local tw = ctx.towers.ally
			if d > U.knob("kl_tp_min", 3500) and DotaTime() > 0 then
				local res = Tp.Use(ctx, Move.OutOfTower(ctx, U.toward(front, ctx.base or front, 600)), "lane")
				if res == "cast" then return true end
			end
			return Move.SafeTo(ctx, Move.OutOfTower(ctx, U.toward(front, ctx.base or front, 300)))
		end
	end
	if Move.LeaveTower(ctx) then return true end
	if M.Spells(ctx) then return true end
	-- overrun: their wave with little or none of ours left. A melee hero does not walk into it for a last hit.
	local nE, nA = 0, 0
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 900 then nE = nE + 1 end end
	for _, c in ipairs(ctx.creeps.ally) do if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 900 then nA = nA + 1 end end
	plan.overrun = (nA == 0 and nE >= 3) or (nA <= 1 and nE >= 5)
	plan.noWalk = plan.overrun and me.melee and Threat.Tower(ctx, ctx.towers.ally, me.loc) == 0 and not (ctx.towers.ally ~= nil and U.dist(ctx.towers.ally:GetLocation(), me.loc) < 900)
	-- the wave has turned on the bot: two or more creeps hitting it is a trade no last hit pays for. Walk out of
	-- their reach (they let go and go back to the creeps), unless it is healthy and only two are on it.
	local onMe = 0
	for _, c in ipairs(ctx.creeps.enemy) do
		if U.valid(c) and c:GetAttackTarget() == bot then onMe = onMe + 1 end
	end
	if not Attack.Busy(ctx) and (onMe >= 3 or (onMe >= 2 and me.hpPct < U.knob("kl_creep_aggro_hp", 0.75))) then
		local ec = Move.Centroid(ctx.creeps.enemy)
		ctx.mem.dragAt = GameTime()
		return Move.To(ctx, Move.OutOfTower(ctx, U.toward(me.loc, ctx.base or me.loc, 400)))
	end
	if ctx.mem.dragAt ~= nil and GameTime() - ctx.mem.dragAt < 1.2 and onMe >= 1 and not Attack.Busy(ctx) then
		return Move.To(ctx, Move.OutOfTower(ctx, U.toward(me.loc, ctx.base or me.loc, 400)))
	end
	local res, creep, wait = Attack.LastHit(ctx, plan)
	if res == "swing" then return true end
	local soon = res == "prep" and wait ~= nil and wait < me.aps + 0.25
	if plan.noWalk then soon = false end
	-- the wave is on the bot (its own creeps are gone or it drew them): walk them back toward its own side
	if not soon and bot:WasRecentlyDamagedByCreep(0.8) and not Attack.Busy(ctx) then
		local ec = Move.Centroid(ctx.creeps.enemy)
		if ec ~= nil then
			ctx.mem.dragAt = GameTime()
			return Move.To(ctx, Move.OutOfTower(ctx, U.toward(me.loc, ctx.base or me.loc, 350)))
		end
	end
	-- harass: a free hit on a hero in reach, when the trade is not a losing one and it does not cost a last hit
	if not soon and (plan.harass or 0) > 0 and Attack.Cooldown(ctx) <= 0.1 then
		local v, d = nearestFoe(ctx, me.range + me.hull + 24 + (me.melee and 80 or 140))
		if v ~= nil then
			local F = ctx.fight
			local free = v.melee and d > (v.range or 150) + 260
			local okTrade = F.odds > U.knob("kl_harass_odds", 0.42) or free
			local aggro = 0
			for _, c in ipairs(ctx.creeps.enemy) do
				if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 500 then aggro = aggro + 1 end
			end
			local okAggro = aggro <= 1 or F.odds > 0.65 or (not me.melee and aggro <= 3 and me.hpPct > 0.6)
			local tw = ctx.towers.enemy
			local okTower = Threat.Tower(ctx, tw, v.loc) < 0.4 or U.dist(me.loc, v.loc) > 0
			okTower = Threat.Tower(ctx, tw, me.loc) < 0.4 and (me.melee == false or Threat.Tower(ctx, tw, v.loc) < 0.4)
			if okTrade and okAggro and okTower and Rating.Roll(bot, "harass", min(0.95, plan.harass * 1.6), 2.0) then
				if Attack.Hit(ctx, v.unit, { kind = "harass" }) then
					if ctx.acted == "attack" then ctx.stats.harass = ctx.stats.harass + 1 end
					return true
				end
			end
		end
	end
	if plan.equilibrium == "push" and not soon then
		local low, lh
		for _, c in ipairs(ctx.creeps.enemy) do
			if U.valid(c) and (lh == nil or c:GetHealth() < lh) then low, lh = c, c:GetHealth() end
		end
		if low ~= nil then return Attack.Hit(ctx, low, { kind = "push" }) end
	end
	local spot = Move.LaneSpot(ctx, plan, soon and creep or nil)
	if spot ~= nil and U.dist(me.loc, spot) > U.knob("kl_lane_dead", 70) then return Move.To(ctx, spot) end
	return false
end

-- ------------------------------------------------------------------------------------------------ fight
function M.fight(ctx, intent)
	local me = ctx.me
	local F = ctx.fight
	local v = F.target
	if U.isRec(intent.target) and intent.target.enemy and intent.target.live then v = intent.target end
	if M.Spells(ctx) then return true end
	if v == nil or v.unit == nil or not U.seen(v.unit) then
		-- nobody to hit in sight: close on where the fight is
		if F.center ~= nil and intent.loc ~= nil then return Move.SafeTo(ctx, intent.loc) end
		return false
	end
	-- the tower: only for a kill or a fight that is clearly won
	local tw = ctx.towers.enemy
	if tw ~= nil and U.valid(tw) and tw:GetAttackTarget() == ctx.bot and F.odds < U.knob("kl_dive", 0.7) and F.targetWhy ~= "kill" then
		if Move.LeaveTower(ctx) then return true end
	end
	local opts = { kind = "fight" }
	if not me.melee then
		-- kite the nearest enemy that wants to stand on the bot
		local near, nd
		for _, e in ipairs(ctx.foes) do
			if e.live and e.loc and e.melee then
				local d = U.dist(me.loc, e.loc)
				if nd == nil or d < nd then near, nd = e, d end
			end
		end
		-- as far back as still leaves the target in reach when the next swing is ready
		if near ~= nil then
			local theirs = (near.range or 150) + 48
			opts.kite, opts.from = max(theirs + 220, min(me.range + me.hull - 40, theirs + 450)), near
		end
	else
		opts.chase = true
	end
	ctx.mem.focus = v.pid
	return Attack.Hit(ctx, v.unit, opts)
end

-- ------------------------------------------------------------------------------------------------ retreat / heal
function M.retreat(ctx, intent)
	if M.Spells(ctx) then return true end
	return Move.Retreat(ctx, intent.loc)
end
function M.heal(ctx, intent)
	if M.Spells(ctx) then return true end
	local f = ctx.fountain
	if f ~= nil and U.dist(ctx.me.loc, f) > 300 then return Move.Retreat(ctx, f) end
	return false
end

-- ------------------------------------------------------------------------------------------------ the old base's modes
-- intent.data.kind = the mode ("farm", "push_mid", ...); its own Think does the walking and hitting, the engine
-- adds spells and items for the situation and keeps the bot out of what it should not stand in.
function M.base(ctx, intent)
	local kind = intent.data.kind
	local rec = ctx.mem.base and ctx.mem.base[kind]
	if M.Spells(ctx) then return true end
	if rec == nil or rec.think == nil then return false end       -- a mode with Valve's own Think: it runs by itself
	local ok, err = pcall(rec.think)
	if not ok then
		ctx.stats.errors = ctx.stats.errors + 1
		ctx.mem.lastError = tostring(err)
	end
	ctx.acted = "base"
	return true
end

-- ------------------------------------------------------------------------------------------------ simple kinds for roles and team
local function goAndHit(ctx, loc, radius)
	local me = ctx.me
	if M.Spells(ctx) then return true end
	if loc ~= nil and U.dist(me.loc, loc) > (radius or 500) then return Move.SafeTo(ctx, loc) end
	-- at the place: last hits first, then whatever is there
	local res = Attack.LastHit(ctx, { deny = 0.2 })
	if res == "swing" then return true end
	local best, bh
	for _, list in ipairs({ ctx.creeps.enemy, ctx.creeps.neutral }) do
		for _, c in ipairs(list) do
			if U.valid(c) and (bh == nil or c:GetHealth() < bh) then best, bh = c, c:GetHealth() end
		end
	end
	if best ~= nil then return Attack.Hit(ctx, best, { kind = "farm" }) end
	return false
end
function M.farm(ctx, intent) return goAndHit(ctx, intent.loc, 400) end
function M.push(ctx, intent)
	local loc = intent.loc or GetLaneFrontLocation(ctx.team, intent.lane or ctx.lane, 0)
	if M.Spells(ctx) then return true end
	local tw = ctx.towers.enemy
	if tw ~= nil and U.valid(tw) and Threat.Tower(ctx, tw, tw:GetLocation()) <= 0.15 and #ctx.creeps.enemy == 0 then
		return Attack.Hit(ctx, tw, { kind = "push" })
	end
	return goAndHit(ctx, loc, 500)
end
function M.defend(ctx, intent)
	local loc = intent.loc or GetLaneFrontLocation(ctx.team, intent.lane or ctx.lane, 0)
	if loc ~= nil and U.dist(ctx.me.loc, loc) > U.knob("kl_tp_min", 3500) then
		local res = Tp.Use(ctx, loc, "defend")
		if res == "cast" then return true end
	end
	return goAndHit(ctx, loc, 600)
end
function M.tp(ctx, intent)
	local res = Tp.Use(ctx, intent.loc, intent.why)
	if res ~= nil then return true end
	if intent.loc ~= nil then return Move.SafeTo(ctx, intent.loc) end
	return false
end
function M.hold(ctx, intent)
	if M.Spells(ctx) then return true end
	if intent.loc ~= nil and U.dist(ctx.me.loc, intent.loc) > 150 then return Move.SafeTo(ctx, intent.loc) end
	return false
end
M.group = M.hold
function M.follow(ctx, intent)
	local a = intent.target
	local u = a
	if U.isRec(a) then u = a.unit end
	if u == nil or not U.valid(u) then return false end
	if M.Spells(ctx) then return true end
	local loc = u:GetLocation()
	if U.dist(ctx.me.loc, loc) > (intent.data and intent.data.dist or 350) then return Move.SafeTo(ctx, loc) end
	return false
end
function M.gank(ctx, intent)
	local v = intent.target
	if U.isRec(v) and v.live and v.unit ~= nil then return M.fight(ctx, intent) end
	local loc = intent.loc or (U.isRec(v) and v.loc) or nil
	if loc ~= nil then return Move.SafeTo(ctx, loc) end
	return false
end
function M.custom(ctx, intent)
	if intent.act == nil then return false end
	return intent.act(ctx, intent)
end

-- The order API handed to custom executors (ctx.act).
function M.Api(ctx)
	return {
		move = function(loc) return Move.To(ctx, loc) end,
		safeMove = function(loc) return Move.SafeTo(ctx, loc) end,
		attack = function(unit, opts) return Attack.Hit(ctx, unit, opts) end,
		amove = function(loc)
			if Attack.Busy(ctx) or Cast.Busy(ctx) then return false end
			ctx.bot:Action_AttackMove(loc)
			ctx.acted = "amove"
			return true
		end,
		cast = function(order) return Cast.Issue(ctx, order) end,
		item = function(name, fields)
			local o = fields or {}
			o.ability = name
			return Cast.Issue(ctx, o)
		end,
		lastHit = function(plan) return Attack.LastHit(ctx, plan) end,
		spells = function() return M.Spells(ctx) end,
		tp = function(loc, why) return Tp.Use(ctx, loc, why) end,
		stop = function()
			if Attack.Committed(ctx) or Cast.Busy(ctx) then return false end
			ctx.bot:Action_ClearActions(true)
			ctx.acted = "stop"
			return true
		end,
	}
end

return M
