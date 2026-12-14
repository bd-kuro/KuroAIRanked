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
-- Something flying at the bot that a player would step out of or answer: a tracking spell projectile, or a line
-- skill-shot whose path crosses it. Returns { kind = "tracking" | "linear", src, eta, loc, radius, dir } or nil.
-- Rating: nothing is seen before the bot's reaction time; under kl_dodge_from (0.3) lines are not side-stepped.
function M.Threatened(ctx)
	local bot, me = ctx.bot, ctx.me
	local t = GameTime()
	local okT, list = pcall(bot.GetIncomingTrackingProjectiles, bot)
	if okT and type(list) == "table" then
		for _, pr in ipairs(list) do
			if not pr.is_attack and pr.caster ~= nil and pr.location ~= nil and (pr.is_dodgeable ~= false) then
				local okC, team = pcall(pr.caster.GetTeam, pr.caster)
				if okC and team ~= ctx.team then
					local key = "trk" .. tostring(pr.ability and pr.ability:GetName() or "?")
					local m = ctx.mem
					m.dodgeSeen = m.dodgeSeen or {}
					if m.dodgeSeen[key] == nil or t - m.dodgeSeen[key] > 3 then m.dodgeSeen[key] = t end
					if Rating.Reacted(bot, key, m.dodgeSeen[key]) then
						local d = U.dist(pr.location, me.loc)
						return { kind = "tracking", src = pr.caster, ability = pr.ability, loc = pr.location, eta = d / 1000, dist = d }
					end
				end
			end
		end
	end
	if ctx.P.s < U.knob("kl_dodge_from", 0.3) then return nil end
	local okL, lines = pcall(GetLinearProjectiles)
	if okL and type(lines) == "table" then
		for _, pr in ipairs(lines) do
			local v = pr.velocity
			if pr.location ~= nil and v ~= nil and pr.caster ~= nil then
				local okC, team = pcall(pr.caster.GetTeam, pr.caster)
				local speed = math.sqrt(v.x * v.x + v.y * v.y)
				if okC and team ~= ctx.team and speed > 1 then
					local dx, dy = v.x / speed, v.y / speed
					local rx, ry = me.loc.x - pr.location.x, me.loc.y - pr.location.y
					local along = rx * dx + ry * dy
					local off = rx * dy - ry * dx
					local radius = (pr.radius or 100) + me.hull + 20
					if along > 0 and along < 1600 and math.abs(off) < radius then
						local key = "lin" .. tostring(pr.handle or pr.ability and pr.ability:GetName() or "?")
						local m = ctx.mem
						m.dodgeSeen = m.dodgeSeen or {}
						if m.dodgeSeen[key] == nil or t - m.dodgeSeen[key] > 3 then m.dodgeSeen[key] = t end
						if Rating.Reacted(bot, key, m.dodgeSeen[key]) then
							return { kind = "linear", src = pr.caster, ability = pr.ability, loc = pr.location, eta = along / speed, radius = radius,
								off = off, dir = { dx, dy } }
						end
					end
				end
			end
		end
	end
	-- (reviews 5 and L13a: Shadow Fiend stood in Firestorm for its whole 6 to 7 s five times of six; Nethertoxin the
	-- same.) An enemy's damaging ground area the bot stands in: the game lists them as avoidance zones.
	local gz = rawget(_G, "GetAvoidanceZones")
	if gz ~= nil then
		local okZ, zones = pcall(gz)
		if okZ and type(zones) == "table" then
			for _, z in ipairs(zones) do
				local zl, zr = z.location, z.radius
				if zl ~= nil and type(zr) == "number" and zr > 0 then
					local enemy = true
					if z.caster ~= nil then
						local okC, team = pcall(z.caster.GetTeam, z.caster)
						if okC and team == ctx.team then enemy = false end
					end
					local d = U.dist(me.loc, zl)
					if enemy and d < zr + me.hull then
						local okN, an = pcall(function() return z.ability ~= nil and (type(z.ability) == "string" and z.ability or z.ability:GetName()) or "?" end)
						local key = "zone" .. tostring(okN and an or "?") .. math.floor(zl.x / 200) .. "_" .. math.floor(zl.y / 200)
						local m = ctx.mem
						m.dodgeSeen = m.dodgeSeen or {}
						if m.dodgeSeen[key] == nil or t - m.dodgeSeen[key] > 8 then m.dodgeSeen[key] = t end
						if Rating.Reacted(bot, key, m.dodgeSeen[key]) then
							return { kind = "zone", loc = zl, radius = zr + me.hull, dist = d, ability = z.ability, src = z.caster }
						end
					end
				end
			end
		end
	end
	return nil
end
-- Dodge: the hero's own answer (H.Dodge: a blink, a spell shield ...), else a side-step out of a line's path.
-- Returns true when it took the frame.
function M.Dodge(ctx)
	if U.knob("kl_dodge", 1) ~= 1 then return false end
	local th = M.Threatened(ctx)
	if th == nil then return false end
	if ctx.hero.Dodge then
		local okD, o = pcall(ctx.hero.Dodge, ctx, th)
		if okD and type(o) == "table" then
			o.instant = true                       -- the reaction time was already served in M.Threatened
			local res = Cast.Issue(ctx, o)
			if res == "cast" then return true end
		end
	end
	if th.kind == "zone" then
		-- out by the nearest edge and a step more, unless it is in a fight it is winning
		local F = ctx.fight
		local winning = ctx.intent ~= nil and ctx.intent.kind == "fight" and F ~= nil and F.odds > U.knob("kl_zone_stay_odds", 0.6)
		if not winning and not Attack.Busy(ctx) then
			local out = th.dist > 5 and U.away(ctx.me.loc, th.loc, th.radius - th.dist + U.knob("kl_zone_out", 100))
				or U.toward(ctx.me.loc, ctx.base or ctx.me.loc, th.radius + 100)
			if Attack.Move(ctx, out) then
				ctx.stats.dodges = (ctx.stats.dodges or 0) + 1
				ctx.stats.zoneOut = (ctx.stats.zoneOut or 0) + 1
				return true
			end
		end
		return false
	end
	if th.kind == "linear" and th.eta > 0.08 then
		-- step across the line, to the side the bot is already on; only if there is time to get out
		local need = th.radius - math.abs(th.off)
		if need / math.max(100, ctx.me.ms) < th.eta + 0.1 then
			local side = th.off >= 0 and 1 or -1
			local loc = Vector(ctx.me.loc.x + th.dir[2] * side * (need + 60), ctx.me.loc.y - th.dir[1] * side * (need + 60), 0)
			if Attack.Move(ctx, loc) then
				ctx.stats.dodges = (ctx.stats.dodges or 0) + 1
				return true
			end
		end
	end
	return false
end

function M.Spells(ctx)
	if M.Dodge(ctx) then return true end
	if (ctx.sit == "farm" or ctx.sit == "push") and ctx.hero.Farm ~= nil and #ctx.foes == 0 then
		local units = {}
		for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) then units[#units + 1] = c end end
		for _, c in ipairs(ctx.creeps.neutral) do if U.valid(c) then units[#units + 1] = c end end
		if #units > 0 then
			local hp = 0
			for _, c in ipairs(units) do hp = hp + c:GetHealth() end
			local okF, o = pcall(ctx.hero.Farm, ctx, { units = units, loc = Move.Centroid(units), hp = hp })
			if okF and type(o) == "table" then
				local res = Cast.Issue(ctx, o)
				if res == "cast" or res == "walk" then return true end
			end
		end
	end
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
	if plan.equilibrium == "freeze" then
		-- keep the wave where it is: last hits at the last moment only (that is "hold"), every deny, no harass from
		-- inside their creeps' reach (it would drag the wave)
		plan.deny = 1
		plan.freeze = true
	end
	if ctx.hero.Lane then
		local ok, p2 = pcall(ctx.hero.Lane, ctx, plan)
		if ok and type(p2) == "table" then plan = p2 end
	end
	-- The role layer's own stand-back rules (spike skip, weak-lane freeze spot, soak: a "safe" posture or a
	-- stand-off) book against the same safety budget; once it is spent and nobody can take the bot outright, they
	-- become the sideways spot too.
	do
		local Brain = require(GetScriptDirectory() .. "/kl/brain")
		local back = (plan.posture == "safe") or ((plan.standOff or 0) > 100)
		if back and (ctx.pos or 1) <= 3 then
			-- (arena at 6000: forcing a hurt 1v2 offlaner back onto the wave cost him a death more per lane;
			-- the role's stand-back is only overridden while the bot has over 60% of its health)
			-- (knob kl_away_role, OFF: with it on, four seeds at 6000 gave the offlaner 2.2 deaths against 1.5 and
			-- the carry 19% away against 12%. The role's seconds are booked and shown either way.)
			if U.knob("kl_away_role", 0) == 1 and Brain.AwayOver(ctx) and not ctx.mem.killable and me.hpPct > U.knob("kl_away_role_hp", 0.6) then
				if plan.posture == "safe" then plan.posture = "farm" end
				plan.standOff = 0
				if plan.lastHit ~= nil and plan.lastHit < 1 then plan.lastHit = 1 end
				ctx.mem.sideways = GameTime() + 1.0
			else
				Brain.AwaySpend(ctx, "role", ctx.dt)
			end
		end
	end
	if ctx.mem.laneCareful ~= nil and GameTime() < ctx.mem.laneCareful then
		plan.posture = "safe"
		-- a ranged hero still shoots from back there; a melee one stops trading only when it is really hurt
		-- (review 4: with harass at 0 Sven never hit back)
		if me.melee and me.hpPct < U.knob("kl_melee_trade_hp", 0.4) then plan.harass = 0 end
		plan.careful = true
	end
	ctx.lanePlan = plan
	-- not at the lane: go there (teleport when it is far and safe)
	local front = GetLaneFrontLocation(ctx.team, intent.lane or ctx.lane, 0)
	if #ctx.creeps.enemy == 0 and #ctx.creeps.ally == 0 and front ~= nil then
		local d = U.dist(me.loc, front)
		if d > 1500 then
			local tw = ctx.towers.ally
			-- (review 5: Jugg teleported to the front at 15% health and Sven at 31%; both died within ten seconds)
			-- (review 12: Sven waited at their tower for the next wave, the lane front jumped back when it met, and
			-- he teleported 3600 home at 2:57. A scroll is for a long way: from 4500.)
			if d > U.knob("kl_tp_lane_min", 4500) and DotaTime() > 0 and me.hpPct > U.knob("kl_safe_hp", 0.5) then
				local res = Tp.Use(ctx, Move.OutOfTower(ctx, U.toward(front, ctx.base or front, 600)), "lane")
				if res == "cast" then return true end
			end
			return Move.SafeTo(ctx, Move.OutOfTower(ctx, U.toward(front, ctx.base or front, 300)))
		end
	end
	-- (L9 / review 6: no walking into their tower's range in lane; a dive is the fight intent's business)
	if U.knob("kl_lane_tower", 0) ~= 1 then
		-- (root-cause review: with "no step inside their tower's range, wave or no wave" the attacker stood 970
		-- back and its own creeps killed theirs.) The rule is tower aggro: a creep inside their tower's range may
		-- be taken while the tower shoots a creep and two of ours stand in its range; no hero is attacked from
		-- there; the bot leaves when the tower turns on it or fewer than two of ours are left. A ranged hero may
		-- stand there under the same condition; a melee hero goes in for the creep it is hitting and out again.
		plan.noTower = true
		ctx.avoidTower = me.melee and true or nil
	end
	if Move.LeaveTower(ctx) then return true end
	-- (L9: Jugg dropped 22 planned last hits in five minutes; a cast or a step issued while the hit was on its way
	-- replaces the attack order.) With a last hit on its way only a dodge interrupts, unless the bot is hurt.
	local tryOn = ctx.mem.try ~= nil and Attack.Target(ctx) == ctx.mem.try.target and me.hpPct > 0.4
	if tryOn then
		if M.Dodge(ctx) then return true end
	elseif M.Spells(ctx) then return true end
	-- overrun: their wave with little or none of ours left. A melee hero does not walk into it for a last hit.
	local nE, nA = 0, 0
	for _, c in ipairs(ctx.creeps.enemy) do if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 900 then nE = nE + 1 end end
	for _, c in ipairs(ctx.creeps.ally) do if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 900 then nA = nA + 1 end end
	plan.overrun = (nA == 0 and nE >= 3) or (nA <= 1 and nE >= 5)
	local exposed = ctx.mem.exposed ~= nil and GameTime() < ctx.mem.exposed
	plan.exposed = exposed
	plan.noWalk = plan.overrun and me.melee and not (U.knob("kl_away_role", 0) == 1 and require(GetScriptDirectory() .. "/kl/brain").AwayOver(ctx) and not ctx.mem.killable) and Threat.Tower(ctx, ctx.towers.ally, me.loc) == 0 and not (ctx.towers.ally ~= nil and U.dist(ctx.towers.ally:GetLocation(), me.loc) < 900)
	-- the wave has turned on the bot: two or more creeps hitting it is a trade no last hit pays for. Walk out of
	-- their reach (they let go and go back to the creeps), unless it is healthy and only two are on it.
	local onMe = 0
	for _, c in ipairs(ctx.creeps.enemy) do
		if U.valid(c) and c:GetAttackTarget() == bot then onMe = onMe + 1 end
	end
	-- (the safety budget, brain.lua: time off the wave for these is booked, and once it is spent they stop)
	local Brain = require(GetScriptDirectory() .. "/kl/brain")
	local over = Brain.AwayOver(ctx)
	if ctx.dt ~= nil then
		if ctx.mem.exposed ~= nil and GameTime() < ctx.mem.exposed then Brain.AwaySpend(ctx, "exposed", ctx.dt)
		elseif plan.careful then Brain.AwaySpend(ctx, "careful", ctx.dt) end
	end
	if not Attack.Busy(ctx) and not (over and me.hpPct > 0.3) and (onMe >= 3 or (onMe >= 2 and me.hpPct < U.knob("kl_creep_aggro_hp", 0.75))) then
		Brain.AwaySpend(ctx, "drag", 1.2)
		local ec = Move.Centroid(ctx.creeps.enemy)
		ctx.mem.dragAt = GameTime()
		return Move.To(ctx, Move.OutOfTower(ctx, U.toward(me.loc, ctx.base or me.loc, 400)))
	end
	local reaggroed = ctx.mem.reaggroAt ~= nil and GameTime() - ctx.mem.reaggroAt > 0.15 and GameTime() - ctx.mem.reaggroAt < 1.6
	if ctx.mem.dragAt ~= nil and GameTime() - ctx.mem.dragAt < (reaggroed and 1.8 or 1.2) and (onMe >= 1 or reaggroed) and not Attack.Busy(ctx) then
		return Move.To(ctx, Move.OutOfTower(ctx, U.toward(me.loc, ctx.base or me.loc, 400)))
	end
	-- for the trace: how far the bot stands from their creeps while it lanes, and how much of that time it is
	-- careful / not walking in (overrun) / in a safe posture by its role's plan
	do
		local st, dt = ctx.stats, ctx.dt or 0
		if dt > 0 and dt < 1 then
			local ecT = Move.Centroid(ctx.creeps.enemy)
			if ecT ~= nil then
				ctx.mem.sawWave = true
				st.laneT = (st.laneT or 0) + dt
				st.laneDist = (st.laneDist or 0) + dt * U.dist(me.loc, ecT)
				if plan.careful then st.laneCarefulT = (st.laneCarefulT or 0) + dt end
				if plan.noWalk or plan.overrun then st.laneOverrunT = (st.laneOverrunT or 0) + dt end
				if plan.posture == "safe" and not plan.careful then st.laneSafeT = (st.laneSafeT or 0) + dt end
			else
				st.laneEmptyT = (st.laneEmptyT or 0) + dt
				-- (review 3) of which: on the way to the lane (more than 1500 from its front, or behind its own
				-- tower on the base side) / before the first wave has come / a real gap at the lane
				local ta = ctx.towers.ally
				local behind = ta ~= nil and U.valid(ta) and ctx.base ~= nil and #ctx.creeps.ally == 0
					and U.dist(me.loc, ctx.base) + 100 < U.dist(ta:GetLocation(), ctx.base)
				if (front ~= nil and U.dist(me.loc, front) > 1500) or behind then st.laneTravelT = (st.laneTravelT or 0) + dt
				elseif not ctx.mem.sawWave then st.lanePreT = (st.lanePreT or 0) + dt
				else st.laneGapT = (st.laneGapT or 0) + dt end
			end
		end
	end
	-- exposed: only the creeps that do not take it into a hero's reach
	if exposed then
		plan.harass = 0
		local safe = true
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc and U.dist(v.loc, me.loc) < max((v.range or 150) + 60, (v.power and v.power.lockRange) or 0) + 150 then safe = false end
		end
		local due = false
		if not ctx.mem.killable then
			local r0, c0, w0 = Attack.LastHit(ctx, plan)
			if r0 == "swing" then return true end
			due = r0 == "prep" and w0 ~= nil and w0 < (me.melee and 1.5 or me.aps + 0.25)
		end
		if not safe and not due and not Attack.Busy(ctx) and not tryOn then
			local spot = Move.LaneSpot(ctx, plan, nil)
			if spot ~= nil and U.dist(me.loc, spot) > U.knob("kl_lane_dead", 70) then return Move.To(ctx, spot) end
		end
		-- (L11: a careful core still walks in for a last hit that is due; only one they can take outright stays out)
		if me.melee and ctx.mem.killable then plan.noWalk = true end
	end
	local res, creep, wait = Attack.LastHit(ctx, plan)
	if res == "swing" then return true end
	-- (a melee hero has to be standing at the creep when its moment comes: it goes there two seconds ahead)
	local soon = res == "prep" and wait ~= nil and wait < (me.melee and U.knob("kl_melee_prep_s", 2.0) or me.aps + 0.25)
	if plan.noWalk then soon = false end
	-- a last hit the right-click will not get (out of reach, or the attack still cooling): the hero's spell for it
	if res == "prep" and ctx.hero.LastHit ~= nil and wait ~= nil and wait < 0.5 and U.seen(creep)
		and (Attack.Cooldown(ctx) > wait + 0.2 or U.dist(me.loc, creep:GetLocation()) > U.reach(bot, creep) + 150) then
		local okL, o = pcall(ctx.hero.LastHit, ctx, creep, creep:GetHealth())
		if okL and type(o) == "table" then
			local r2 = Cast.Issue(ctx, o)
			if r2 == "cast" or r2 == "walk" then return true end
		end
	end

	-- harass: a free hit on a hero in reach, when the trade is not a losing one and it does not cost a last hit
	-- (pro carry notes, lane.) Re-aggro: in an even or losing lane with the wave on their half, the carry orders an
	-- attack on an enemy hero from outside that hero's spell range, their creeps turn on it, and it walks back
	-- toward its own tower with them (the step back is the "wave has turned on the bot" rule above). The wave
	-- then meets nearer our tower. Not while exposed, hurt, or with a last hit coming.
	if not soon and ctx.mem.try == nil and (ctx.pos or 1) <= 3 and not exposed and me.hpPct > U.knob("kl_reaggro_hp", 0.6)
		and U.knob("kl_reaggro", 1) == 1 and not Attack.Busy(ctx) and onMe == 0 and nE >= 2 then
		local m = ctx.mem
		local ta, te = ctx.towers.ally, ctx.towers.enemy
		local ecR = Move.Centroid(ctx.creeps.enemy)
		local pushed = ecR ~= nil and ta ~= nil and te ~= nil and U.valid(ta) and U.valid(te)
			and U.dist(ecR, te:GetLocation()) + 300 < U.dist(ecR, ta:GetLocation())
		if pushed and ctx.fight ~= nil and ctx.fight.odds < U.knob("kl_reaggro_odds", 0.58) and (m.reaggroAt == nil or GameTime() - m.reaggroAt > U.knob("kl_reaggro_cd", 9))
			and Rating.Roll(bot, "reaggro", Rating.ByNerve(bot, 0.15, 0.9), 3.0) then
			local best, bd
			for _, v in ipairs(ctx.foes) do
				if v.live and v.loc and v.unit ~= nil and U.seen(v.unit) then
					local d = U.dist(v.loc, me.loc)
					local keep = max((v.range or 150) + 60, (v.power and v.power.lockRange) or 0) + 100
					if d > keep and d < 1400 and (bd == nil or d < bd) then best, bd = v, d end
				end
			end
			if best ~= nil then
				m.reaggroAt = GameTime()
				m.dragAt = GameTime()                           -- the walk back starts next frame
				bot:Action_AttackUnit(best.unit, true)
				ctx.acted = "reaggro"
				ctx.stats.reaggro = (ctx.stats.reaggro or 0) + 1
				return true
			end
		end
	end
	-- peel (review 8: the carries were punching bags while their own supports dealt plenty, to somebody else). A
	-- support whose core has been hit by a hero in the last three seconds hits the hero that is on him.
	if not soon and ctx.pos ~= nil and ctx.pos >= 4 and not exposed and Attack.Cooldown(ctx) <= 0.1 and U.knob("kl_peel", 1) == 1 then
		local core
		for _, a in pairs(ctx.W.allies) do
			if a.alive and a.unit ~= nil and a.unit ~= bot and (a.pos or 9) <= 3 and a.loc ~= nil and U.dist(a.loc, me.loc) < 1400 then
				local okH, hit = pcall(a.unit.WasRecentlyDamagedByAnyHero, a.unit, 3.0)
				if okH and hit == true and (core == nil or (a.pos or 9) < (core.pos or 9)) then core = a end
			end
		end
		if core ~= nil then
			local best, bd
			for _, v in ipairs(ctx.foes) do
				if v.live and v.loc and v.unit ~= nil and U.seen(v.unit) then
					local okT, tg = pcall(v.unit.GetAttackTarget, v.unit)
					local d = U.dist(v.loc, core.loc)
					local onHim = (okT and tg == core.unit) or d < (v.range or 150) + 150
					if onHim and (bd == nil or d < bd) then best, bd = v, d end
				end
			end
			local tw = ctx.towers.enemy
			if best ~= nil and U.dist(best.loc, me.loc) < me.range + me.hull + 24 + U.knob("kl_peel_walk", 350)
				and Threat.Tower(ctx, tw, best.loc) <= (me.melee and 0 or 0.39) and Threat.Tower(ctx, tw, me.loc) == 0
				and ctx.fight ~= nil and ctx.fight.odds >= U.knob("kl_peel_odds", 0.4) and Rating.Reacted(bot, "peel", math.floor(GameTime() / 3)) then
				ctx.mem.peel = { pid = best.pid, at = GameTime(), core = core.pid, loc = best.loc, coreLoc = core.loc }
				-- a disable of its own on him first, when the trade is at least even (the hero module's own rules
				-- aim at whoever the read picked; this one is for the hero on the core)
				if ctx.fight.odds >= U.knob("kl_peel_disable_odds", 0.5) and not Cast.Busy(ctx) then
					for slot = 0, 5 do
						local ab = bot:GetAbilityInSlot(slot)
						if ab ~= nil and not ab:IsPassive() and ab:GetLevel() > 0 and ab:IsFullyCastable() and not ab:IsHidden() then
							local name = ab:GetName()
							local okS, spec = pcall(Cast.Spec, ctx, name)
							local e = okS and type(spec) == "table" and spec.effect or nil
							if e ~= nil and not spec.ult and (e.stun or e.hex or e.root or e.slow) and (spec.behavior == "target" or spec.behavior == "point") then
								local range = Cast.Range(ctx, name)
								if range > 0 and U.dist(me.loc, best.loc) <= range + 100 then
									local r2 = Cast.Issue(ctx, { ability = name, target = best, on = spec.behavior, loc = best.loc, why = "peel", walk = true })
									if r2 == "cast" or r2 == "walk" then return true end
								end
							end
						end
					end
				end
				if Attack.Hit(ctx, best.unit, { kind = "harass" }) then
					if ctx.acted == "attack" then ctx.stats.harass = ctx.stats.harass + 1 end
					return true
				end
			end
		end
	end
	-- answer: a hero that has just hit the bot and stands in reach gets hit back when the trade is at least even
	-- (review 4). Not a roll on the harass rate: a player who is hit knows it.
	if not soon and ctx.mem.try == nil and not exposed and me.hpPct >= U.knob("kl_trade_min_hp", 0.5) and Attack.Cooldown(ctx) <= 0.1 and ctx.mem.hitBy ~= nil
		and ctx.fight ~= nil and ctx.fight.odds >= U.knob("kl_answer_odds", 0.5) and not plan.freeze then
		local v, d = nearestFoe(ctx, me.range + me.hull + 24 + (me.melee and 120 or 140))
		local at = v ~= nil and v.pid ~= nil and ctx.mem.hitBy[v.pid] or nil
		if at ~= nil and GameTime() - at < U.knob("kl_hit_mem", 3) then
			local tw = ctx.towers.enemy
			if Threat.Tower(ctx, tw, me.loc) <= (plan.noTower and 0 or 0.39) and Threat.Tower(ctx, tw, v.loc) < 0.4 and Rating.Reacted(bot, "answer", at) then
				if Attack.Hit(ctx, v.unit, { kind = "harass" }) then
					if ctx.acted == "attack" then ctx.stats.harass = ctx.stats.harass + 1 end
					return true
				end
			end
		end
	end
	-- (pro carry notes, lane.) Level-up windows: just after reaching level 2, 3 or 6 with their laners still a level
	-- behind, the carry trades; and with the lane ahead it hits whoever steps up. Both raise the plan's rate; how
	-- surely the window is used is the rating's (Rating.ByNerve below).
	do
		local lvl = bot:GetLevel()
		local m = ctx.mem
		if m.lvlSeen ~= lvl then
			if m.lvlSeen ~= nil and (lvl == 2 or lvl == 3 or lvl == 6) then m.lvlUpAt = GameTime() end
			m.lvlSeen = lvl
		end
		local top = 0
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc and U.dist(v.loc, me.loc) < 1400 then top = max(top, v.level or 1) end
		end
		local window = m.lvlUpAt ~= nil and GameTime() - m.lvlUpAt < U.knob("kl_lvl_window", 25) and top > 0 and lvl > top
		local ahead = ctx.fight ~= nil and ctx.fight.odds > U.knob("kl_punish_odds", 0.62)
		-- (pro coach notes, offlane.) Ahead in the offlane: deny everything, and stand on their side of the wave
		-- (the zone posture), no re-aggro (it would let them pull the lane away).
		if ahead and ctx.pos == 3 and not exposed then
			plan.deny = 1
			if plan.posture == "farm" then plan.posture = "zone" end
			ctx.mem.reaggroAt = GameTime()
		end
		if (window or ahead) and not exposed and me.hpPct > 0.5 and (ctx.pos or 1) <= 3 then
			plan.harass = max(plan.harass or 0, U.knob("kl_window_harass", 0.45))
			plan.window = window and "level" or "ahead"
		end
	end
	-- (review of L13a: Sven traded at 24% health, hit Omniknight while Zeus stood at 200, and started trades into
	-- two heroes.) A core trades only above half health, picks the hero in reach with the least health left, and
	-- not when more enemy heroes than friends stand within reach + 300 (unless the read is clearly its way).
	local tradeOk = true
	if (ctx.pos or 1) <= 3 then
		if me.hpPct < U.knob("kl_trade_min_hp", 0.5) then tradeOk = false end
		local nFoe, nFriend = 0, 1
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc and U.dist(v.loc, me.loc) < me.range + me.hull + 324 then nFoe = nFoe + 1 end
		end
		for _, a in pairs(ctx.W.allies) do
			-- (a friend within 1000 is in the trade a second later: at 700 the 2v2 arena's carry almost never had one)
			if a.alive and a.unit ~= bot and a.loc ~= nil and U.dist(a.loc, me.loc) < U.knob("kl_trade_friend", 1000) then nFriend = nFriend + 1 end
		end
		if nFoe > nFriend and not (ctx.fight ~= nil and ctx.fight.odds > 0.62) then tradeOk = false end
		-- Health economy (PM, L18: a top player takes no trade that costs a trip home). What a trade brings
		-- back in the next 2.5 s (the heroes in whose reach it stands, the creeps that turn on it) must leave it
		-- above the go-home line, with what it carries to heal counted.
		if tradeOk then
			local back = 0
			for _, v in ipairs(ctx.foes) do
				if v.live and v.loc and U.dist(v.loc, me.loc) < (v.range or 150) + 150 then
					local pw = v.power
					back = back + ((pw and pw.dps) or 40) * 2.5
				end
			end
			local near = 0
			for _, c in ipairs(ctx.creeps.enemy) do
				if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 500 then near = near + 1 end
			end
			back = back + math.min(near, 4) * 19 * 2
			local line = Rating.ByNerve(bot, 0.22, U.knob("kl_heal_top", 0.30)) * me.maxHp
			local regen = 0
			for _, n in ipairs({ "item_flask", "item_tango", "item_bottle" }) do
				local okS, slot = pcall(bot.FindItemSlot, bot, n)
				if okS and type(slot) == "number" and slot >= 0 and slot <= 8 then regen = regen + 0.12 * me.maxHp end
			end
			if me.hp - back * U.knob("kl_trade_back", 1.0) < line + 0.1 * me.maxHp - regen then tradeOk = false end
		end
	end
	if tradeOk and not soon and ctx.mem.try == nil and (plan.harass or 0) > 0 and Attack.Cooldown(ctx) <= 0.1 then
		local v, d = nearestFoe(ctx, me.range + me.hull + 24 + (me.melee and 80 or 140))
		-- the one with the least health left among those in reach
		if v ~= nil then
			local lim = me.range + me.hull + 24 + (me.melee and 80 or 140)
			local low = v.hp or 1e9
			for _, o in ipairs(ctx.foes) do
				if o ~= v and o.live and o.loc and o.unit ~= nil and U.seen(o.unit) and o.hp ~= nil and o.hp < low then
					local od = U.dist(o.loc, me.loc)
					if od <= lim then v, d, low = o, od, o.hp end
				end
			end
		end
		if v ~= nil then
			local F = ctx.fight
			local free = v.melee and d > (v.range or 150) + 260
			local okTrade = F.odds > U.knob("kl_harass_odds", 0.42) or free
			local aggro = 0
			for _, c in ipairs(ctx.creeps.enemy) do
				if U.valid(c) and U.dist(c:GetLocation(), me.loc) < 500 then aggro = aggro + 1 end
			end
			-- (L10 to L12: carries took about five times the hero damage they dealt. With two creeps within 500,
			-- which a lane always has, a melee hero was never allowed a hit on a hero.) A hero that stands in
			-- its reach already gets hit between last hits while the bot is healthy; the creeps' answer is a
			-- price a trade pays.
			local inReach = d <= U.reach(bot, v.unit) + 40
			local okAggro = aggro <= 1 or F.odds > 0.65 or (not me.melee and aggro <= 3 and me.hpPct > 0.6)
				or (inReach and aggro <= 4 and me.hpPct > U.knob("kl_trade_hp", 0.55) and F.odds > 0.45)
			if plan.freeze and aggro > 0 then okAggro = false end
			local tw = ctx.towers.enemy
			local okTower = Threat.Tower(ctx, tw, me.loc) <= (plan.noTower and 0 or 0.39) and (me.melee == false or Threat.Tower(ctx, tw, v.loc) <= (plan.noTower and 0 or 0.39))
			-- (how often: the plan's rate, more with the rating; a hero already in reach is a chance each second)
			local rate = min(0.95, plan.harass * 1.6 * Rating.ByNerve(bot, 0.8, 1.5) * (inReach and 2 or 1))
			if okTrade and okAggro and okTower and Rating.Roll(bot, "harass", rate, inReach and 1.0 or 2.0) then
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
	-- (review 6: Sven stood beside a ranged creep for 32 s while it shot him, waiting for a last hit nobody was
	-- setting up.) No creep of ours near and a creep of theirs on the bot: kill it.
	if not soon and nA == 0 and nE >= 1 and nE <= 3 and not exposed and not Attack.Busy(ctx) then
		local on, oh
		for _, c in ipairs(ctx.creeps.enemy) do
			if U.valid(c) and c:GetAttackTarget() == bot and (oh == nil or c:GetHealth() < oh) then on, oh = c, c:GetHealth() end
		end
		if on ~= nil and Threat.Tower(ctx, ctx.towers.enemy, on:GetLocation()) < 0.4 then return Attack.Hit(ctx, on, { kind = "push" }) end
	end
	-- a melee hero stands where the next creep will die: beside the enemy creep that is furthest gone (under 60%),
	-- so the last hit starts from a standstill in reach instead of from a walk whose length it has to guess
	local focus = soon and creep or nil
	if focus == nil and me.melee and not plan.noWalk and (plan.lastHit == nil or plan.lastHit > 0) then
		local low, lp
		for _, c in ipairs(ctx.creeps.enemy) do
			if U.valid(c) then
				local hpP = c:GetHealth() / math.max(1, c:GetMaxHealth())
				if hpP < U.knob("kl_melee_focus_hp", 0.6) and (lp == nil or hpP < lp) and U.dist(c:GetLocation(), me.loc) < 900 then low, lp = c, hpP end
			end
		end
		focus = low
	end
	local spot = Move.LaneSpot(ctx, plan, focus)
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
	-- Their base (review 15: F19a's Radiant won a fight at 39:50, ran five heroes past the tier 3 into the tier 4s
	-- and the fountain after Bristleback and lost all five; at 45:00 four of them hit the mid tier 3 from inside tier
	-- 4 range with no wave). The fountain is never entered; a tier 4 is entered only with a creep of ours in its range
	-- to take its shots; a tier 3 or lower only for a kill or a fight that is clearly won (above).
	if U.knob("kl_base_guard", 1) == 1 and v.loc ~= nil then
		local stop = false
		local fl = Fight.Fountain(GetOpposingTeam())
		if fl ~= nil and U.dist(v.loc, fl) < U.knob("kl_fountain_r", 1500) then stop = true end
		if not stop then
			for _, tw in ipairs(ctx.bot:GetNearbyTowers(1600, true)) do
				if U.valid(tw) and string.find(tw:GetUnitName() or "", "tower4", 1, true) ~= nil then
					local r = U.reach(tw, ctx.bot) + 60
					if U.dist(tw:GetLocation(), v.loc) < r then
						local tank = false
						for _, c in ipairs(ctx.creeps.ally) do
							if U.valid(c) and U.dist(c:GetLocation(), tw:GetLocation()) < r then tank = true break end
						end
						if not tank then stop = true end
					end
				end
			end
		end
		if stop then
			ctx.stats.baseStop = (ctx.stats.baseStop or 0) + 1
			if ctx.mem.baseStopNote == nil or GameTime() - ctx.mem.baseStopNote > 10 then
				ctx.mem.baseStopNote = GameTime()
				U.note(ctx.bot, "KLW base guard: not following into their base")
			end
			return Move.To(ctx, U.away(me.loc, v.loc, 500))
		end
	end
	-- stance: the team's call (focus, who goes first), then the role's (line)
	local stance = nil
	if ctx.teamMod ~= nil and ctx.teamMod.Stance then
		local okS, st = pcall(ctx.teamMod.Stance, ctx, F)
		if okS and type(st) == "table" then stance = st end
	end
	local rst = nil
	if ctx.role.Stance then
		local okR, st = pcall(ctx.role.Stance, ctx, F)
		if okR and type(st) == "table" then rst = st end
	end
	if stance ~= nil and U.isRec(stance.focus) and stance.focus.live and stance.focus.unit ~= nil and U.seen(stance.focus.unit) then
		v = stance.focus
	end
	local first = (stance and stance.first) or (rst and rst.first)
	local line = (stance and stance.line) or (rst and rst.line)
	-- not the one to open: wait at the edge of the fight until someone of ours is in it (unless it is a kill or
	-- they are already on the bot)
	if first ~= "init" and (line == "back" or first == "follow" or first == "save") and F.targetWhy ~= "kill" and me.lastHitByHero > 1.5 then
		local engaged = false
		for _, a in ipairs(ctx.allies) do
			if a.alive and a.unit:WasRecentlyDamagedByAnyHero(2.0) then engaged = true end
			local it = a.intent
			if a.alive and it ~= nil and it.kind == "fight" and U.dist(a.loc, v.loc) < 700 then engaged = true end
		end
		-- only with someone of ours close enough to open, only while they are not walking onto the bot, and not for long
		local opener = false
		for _, a in ipairs(ctx.allies) do
			if a.alive and U.dist(a.loc, me.loc) < 1000 then opener = true end
		end
		local d0 = U.dist(me.loc, v.loc)
		local m = ctx.mem
		if not engaged and opener and d0 > (v.range or 150) + 300 then
			if m.waitSince == nil or GameTime() - m.waitSince > 8 then m.waitSince = GameTime() end
		else
			m.waitSince = nil
		end
		if m.waitSince ~= nil and GameTime() - m.waitSince < U.knob("kl_wait_opener", 3) then
			local hold = (v.range or 150) + (line == "back" and 550 or 350)
			local d = d0
			if d < hold - 80 then return Move.To(ctx, U.away(me.loc, v.loc, hold - d)) end
			if d > me.range + me.hull + 24 then
				if d > hold + 150 then return Move.SafeTo(ctx, U.toward(me.loc, v.loc, d - hold)) end
				return true
			end
		end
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
	-- at the fountain by the game's own measure: there
	local okD, df = pcall(ctx.bot.DistanceFromFountain, ctx.bot)
	if okD and type(df) == "number" and df < 350 then return false end
	-- (review 13: a heal trip was a walk, 35 s from a tier-1 tower; Shadow Fiend walked 11 000 units four times.)
	-- Far from home with nobody near: the scroll (knob kl_tp_home, OFF: the scroll's 80 s cooldown means a
	-- teleport home is a walk back to lane instead of a walk home and a teleport back, the same trip).
	if f ~= nil and U.dist(ctx.me.loc, f) > U.knob("kl_tp_home_min", 5000) and U.knob("kl_tp_home", 0) == 1 then
		local res = Tp.Use(ctx, f, "home")
		if res == "cast" then return true end
	end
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
-- Runes: walk to the spot; when the rune is there, pick it up. data.rune = the rune's id (RUNE_*).
function M.rune(ctx, intent)
	local d = intent.data or {}
	if M.Spells(ctx) then return true end
	local loc = intent.loc
	if loc == nil and d.rune ~= nil then
		local okL, l = pcall(GetRuneSpawnLocation, d.rune)
		if okL then loc = l end
	end
	if loc == nil then return false end
	if U.dist(ctx.me.loc, loc) > 180 then return Move.SafeTo(ctx, loc) end
	if d.rune ~= nil and not Attack.Busy(ctx) and not Cast.Busy(ctx) then
		local okS, st = pcall(GetRuneStatus, d.rune)
		if okS and st == RUNE_STATUS_AVAILABLE then
			if U.every(ctx.mem, "runePick", 0.3) then
				ctx.bot:Action_PickUpRune(d.rune)
				ctx.acted = "rune"
				ctx.stats.runes = (ctx.stats.runes or 0) + 1
			end
			return true
		end
		if okS and st == RUNE_STATUS_MISSING and ctx.t > (d.at or 0) + 1.5 then return false end       -- taken: nothing to wait for
	end
	return true
end

-- Stack a camp: be there before the minute, hit one creep at data.hitAt (second of the minute; default 53.5 melee,
-- 54.5 ranged), then walk data.lead (default 1100) away (data.away, else toward our base) so the camp follows.
function M.stack(ctx, intent)
	local d = intent.data or {}
	local camp = d.camp
	local loc = intent.loc or (camp and (camp.loc or camp.location))
	if loc == nil then return false end
	local sec = ctx.t % 60
	local hitAt = d.hitAt or (ctx.me.melee and 53.5 or 54.5)
	if d.pulled == nil then
		local wait = U.toward(loc, ctx.base or ctx.me.loc, ctx.me.melee and 250 or math.min(500, ctx.me.range))
		if sec < hitAt - 0.1 or sec > 59.5 then
			if U.dist(ctx.me.loc, wait) > 80 then return Move.SafeTo(ctx, wait) end
			return true
		end
		local best, bd
		for _, u in ipairs(ctx.creeps.neutral) do
			local du = U.valid(u) and U.dist(u:GetLocation(), ctx.me.loc) or nil
			if du ~= nil and (bd == nil or du < bd) then best, bd = u, du end
		end
		if best == nil then return false end
		if Attack.Hit(ctx, best, { kind = "stack" }) and Attack.Committed(ctx) == false and ctx.mem.sw.fired and ctx.mem.sw.target == best then
			d.pulled = GameTime()
			ctx.stats.stacks = (ctx.stats.stacks or 0) + 1
		end
		return true
	end
	if GameTime() - d.pulled < (d.leadTime or 4.5) then
		local away = d.away or U.toward(loc, ctx.base or ctx.me.loc, d.lead or 1100)
		return Move.To(ctx, away)
	end
	return false
end

-- Pull a camp into our wave: hit a creep of the camp at data.hitAt (second of the half minute the role picked;
-- absent = at once), then lead it to data.to (the lane) for data.leadTime (default 6) seconds.
function M.pull(ctx, intent)
	local d = intent.data or {}
	local loc = intent.loc or (d.camp and (d.camp.loc or d.camp.location))
	if loc == nil then return false end
	if d.pulled == nil then
		if U.dist(ctx.me.loc, loc) > 550 then return Move.SafeTo(ctx, loc) end
		if d.hitAt ~= nil then
			local sec = ctx.t % 30
			if sec < d.hitAt - 0.1 or sec > d.hitAt + 3 then return true end
		end
		local best, bd
		for _, u in ipairs(ctx.creeps.neutral) do
			local du = U.valid(u) and U.dist(u:GetLocation(), loc) or nil
			if du ~= nil and du < 700 and (bd == nil or du < bd) then best, bd = u, du end
		end
		if best == nil then return Move.SafeTo(ctx, loc) end
		if Attack.Hit(ctx, best, { kind = "pull" }) and ctx.mem.sw.fired and ctx.mem.sw.target == best then
			d.pulled = GameTime()
			d.hitAt_ = d.pulled
			ctx.stats.pulls = (ctx.stats.pulls or 0) + 1
		end
		return true
	end
	if d.to ~= nil and GameTime() - d.pulled < (d.leadTime or 6) then return Move.To(ctx, d.to) end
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
		say = function(text, all) pcall(ctx.bot.ActionImmediate_Chat, ctx.bot, tostring(text), all == true) return true end,
		dodge = function() return M.Dodge(ctx) end,
		stop = function()
			if Attack.Committed(ctx) or Cast.Busy(ctx) then return false end
			ctx.bot:Action_ClearActions(true)
			ctx.acted = "stop"
			return true
		end,
	}
end

return M
