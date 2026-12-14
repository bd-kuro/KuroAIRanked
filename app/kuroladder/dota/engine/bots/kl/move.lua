-- KuroLadder engine: movement and safety. Where to stand in lane, how to walk somewhere without crossing an enemy
-- tower, where to run, stepping out of tower aggro. Every move goes through Attack.Move, so a swing or a cast is
-- never cut short by a step.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local Attack = require(GetScriptDirectory() .. "/kl/mech/attack")
local Threat = require(GetScriptDirectory() .. "/kl/threat")
local M = {}
local max, min = math.max, math.min

-- Push a point out of the enemy tower's range (unless our wave is under it).
function M.OutOfTower(ctx, loc, margin)
	local tw = ctx.towers.enemy
	if tw == nil or not U.valid(tw) then return loc end
	local tl = tw:GetLocation()
	local range = tw:GetAttackRange() + U.hull(tw) + ctx.me.hull + (margin or 140)
	if U.dist(loc, tl) >= range then return loc end
	if Threat.Tower(ctx, tw, loc) <= 0.15 and not ctx.avoidTower then return loc end
	local from = ctx.base or ctx.me.loc
	-- out on the side of our own base
	local out = U.toward(tl, from, range)
	return out
end

function M.To(ctx, loc)
	if ctx.avoidTower then return M.SafeTo(ctx, loc) end       -- in lane every walk keeps out of their tower's range
	return Attack.Move(ctx, loc)
end

-- A neutral camp on the way (reviews 4 and 5: walks home and back pulled camps; Sven took 246 from them): the next
-- leg passes the neutral creeps it sees at kl_neutral_gap (500) or more, on the side the bot is already on.
-- Returns the leg's end, or nil when the straight way is clear.
function M.RoundNeutrals(ctx, me, goal)
	local list = ctx.creeps and ctx.creeps.neutral
	if list == nil or #list == 0 then return nil end
	-- (review 6: Jugg stood still for 56 s on a heal trip with a neutral on him: a detour into a wall.) No detour
	-- after the watchdog fired, and none round a creep that is already on the bot: that one is outrun.
	local m = ctx.mem
	if m.noDetour ~= nil and GameTime() < m.noDetour then return nil end
	local dx, dy, l = U.dir(me, goal)
	if l < 200 then return nil end
	local gap = U.knob("kl_neutral_gap", 500)
	local best, bestAlong, bestSide
	for _, c in ipairs(list) do
		if U.seen(c) then
			local cl = c:GetLocation()
			local rx, ry = cl.x - me.x, cl.y - me.y
			local along = rx * dx + ry * dy
			local side = rx * -dy + ry * dx             -- > 0: the creep is on the left of the way
			local okT, tg = pcall(c.GetAttackTarget, c)
			if okT and tg == ctx.bot then return nil end
			if along > 150 and along < math.min(l, 900) and math.abs(side) < gap and (best == nil or along < bestAlong) then
				best, bestAlong, bestSide = cl, along, side
			end
		end
	end
	if best == nil then return nil end
	local s = bestSide > 0 and -1 or 1                  -- pass on the other side from the creep
	local px, py = -dy * s, dx * s
	local via = Vector(best.x + px * (gap + 60), best.y + py * (gap + 60), 0)
	local vx, vy, vl = U.dir(me, via)
	if vl < 60 then return nil end
	m.detourAt = GameTime()
	return Vector(me.x + vx * math.min(vl, 450), me.y + vy * math.min(vl, 450), 0)
end

-- Walk somewhere without passing under an enemy tower: the next leg of the walk is bent around the tower's range.
function M.SafeTo(ctx, loc)
	local me = ctx.me.loc
	local tw = ctx.towers.enemy
	if tw ~= nil and U.valid(tw) then
		local tl = tw:GetLocation()
		-- (review 7: Sniper walked a straight line to a lane spot on the far side of their mid tower, alone, and
		-- died under it: only the destination was checked.) The whole leg is checked against the tower's range
		-- (+ the leash when the lane says keep out); a leg that crosses it goes round, and a destination inside
		-- it is pulled to its edge.
		local avoid = ctx.avoidTower
		local range = tw:GetAttackRange() + U.hull(tw) + ctx.me.hull + (avoid and U.knob("kl_tower_pass", 200) or 80)
		local function hot(p) return avoid or Threat.Tower(ctx, tw, p) > 0.15 end
		if U.dist(loc, tl) < range and hot(loc) then
			local ox, oy, ol = U.dir(tl, loc)
			if ol < 1 then ox, oy = U.dir(tl, ctx.base or me) end
			loc = Vector(tl.x + ox * (range + 20), tl.y + oy * (range + 20), 0)
		end
		local dx, dy, d = U.dir(me, loc)
		if d > 1 and U.dist(me, tl) >= range - 30 then
			local along = U.clamp((tl.x - me.x) * dx + (tl.y - me.y) * dy, 0, math.min(d, 1600))
			local px, py = me.x + dx * along, me.y + dy * along
			local off = math.sqrt((px - tl.x) ^ 2 + (py - tl.y) ^ 2)
			if off < range and hot(Vector(px, py, 0)) then
				-- round it on the side the leg already passes (or the base side when it goes straight through)
				local ox, oy
				if off > 5 then ox, oy = (px - tl.x) / off, (py - tl.y) / off
				else
					ox, oy = -dy, dx
					local b = ctx.base
					if b ~= nil and (b.x - tl.x) * ox + (b.y - tl.y) * oy < 0 then ox, oy = dy, -dx end
				end
				local via = Vector(tl.x + ox * (range + 120), tl.y + oy * (range + 120), 0)
				loc = U.toward(me, via, math.min(U.dist(me, via), 500))
			end
		end
	end
	-- (review 15: in their base the nearest tower is not the only one: F19a's Radiant hit the mid tier 3 from inside
	-- tier 4 range with no wave.) The destination is also kept out of every other enemy tower that would shoot it.
	if U.knob("kl_safe_all_towers", 1) == 1 then
		local okT, list = pcall(ctx.bot.GetNearbyTowers, ctx.bot, 1600, true)
		if okT and type(list) == "table" then
			for _, t2 in ipairs(list) do
				if t2 ~= tw and U.valid(t2) then
					local tl = t2:GetLocation()
					local range = t2:GetAttackRange() + U.hull(t2) + ctx.me.hull + 80
					if U.dist(loc, tl) < range and Threat.Tower(ctx, t2, loc) > 0.15 then
						local ox, oy, ol = U.dir(tl, loc)
						if ol < 1 then ox, oy = U.dir(tl, ctx.base or me) end
						loc = Vector(tl.x + ox * (range + 20), tl.y + oy * (range + 20), 0)
					end
				end
			end
		end
	end
	loc = M.RoundNeutrals(ctx, me, loc) or loc
	return Attack.Move(ctx, loc)
end

-- Where safety is: our nearest standing tower that is closer to our base than the bot is, else the fountain.
function M.SafeSpot(ctx)
	local base = ctx.fountain or ctx.base
	local me = ctx.me.loc
	local tw = ctx.towers.ally
	if tw ~= nil and U.valid(tw) and base ~= nil then
		local tl = tw:GetLocation()
		if U.dist(tl, base) < U.dist(me, base) - 200 then
			return U.toward(tl, base, 250), tw
		end
	end
	return base, nil
end

-- Run: toward safety, bending away from enemies that stand in the way.
function M.Retreat(ctx, to)
	local me = ctx.me.loc
	local goal = to or M.SafeSpot(ctx)
	if goal == nil then return false end
	local dx, dy, l = U.dir(me, goal)
	if l < 120 then return Attack.Move(ctx, goal) end
	-- (L11c: Underlord's walk home fired the watchdog 31 times. The walk was a chain of 500-unit steps on the
	-- straight line to the fountain; a step that ends on a cliff or in trees gives the game's pathfinder a point
	-- it cannot reach, and the bot stops.) With no enemy hero within 1200 the order is the goal itself and the
	-- game finds the way; the short bent steps are only for running from someone.
	local chased = false
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc and U.dist(v.loc, me) < 1200 then chased = true break end
	end
	if not chased or (ctx.mem.directHome ~= nil and GameTime() < ctx.mem.directHome) then
		local via = (ctx.mem.directHome == nil or GameTime() >= ctx.mem.directHome) and M.RoundNeutrals(ctx, me, goal) or nil
		return Attack.Move(ctx, via or goal)
	end
	-- an enemy between the bot and safety: lean away from it
	local px, py = 0, 0
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc then
			local ex, ey, el = U.dir(me, v.loc)
			if el < 900 and ex * dx + ey * dy > 0.3 then
				local w = (900 - el) / 900
				px, py = px - ex * w, py - ey * w
			end
		end
	end
	do
		local via = M.RoundNeutrals(ctx, me, goal)
		if via ~= nil then return Attack.Move(ctx, via) end
	end
	local gx, gy = dx + px * 0.9, dy + py * 0.9
	local gl = math.sqrt(gx * gx + gy * gy)
	if gl < 0.01 then gx, gy, gl = dx, dy, 1 end
	local step = Vector(me.x + gx / gl * 500, me.y + gy / gl * 500, 0)
	step = M.OutOfTower(ctx, step)
	return Attack.Move(ctx, step)
end

-- The enemy tower is on the bot and it is not there to dive: step out. Returns true when it issued the step.
function M.LeaveTower(ctx)
	local tw = ctx.towers.enemy
	if tw == nil or not U.valid(tw) then return false end
	local hit = tw:GetAttackTarget() == ctx.bot or ctx.bot:WasRecentlyDamagedByTower(0.6)
	local th = Threat.Tower(ctx, tw, ctx.me.loc)
	if not hit and th < 0.4 and not ctx.avoidTower then return false end
	-- a melee hero inside for the creep it is hitting stays until the hit is out (the tower is on a creep and two
	-- of ours are in its range)
	if not hit and ctx.avoidTower and th <= 0.15 and (ctx.mem.try ~= nil or Attack.Busy(ctx)) then return false end
	local tl = tw:GetLocation()
	-- (review 5: a tower keeps a target it has until that is about 250 past its range; at + 120 Axe took 1263
	-- tower damage before 10:00.) Shot at: out to range + 250. Not shot at yet: + 120 is enough.
	local range = tw:GetAttackRange() + U.hull(tw) + ctx.me.hull + (hit and U.knob("kl_tower_leash", 270) or 120)
	if U.dist(ctx.me.loc, tl) > range then return false end
	local out = U.toward(tl, ctx.base or ctx.me.loc, range + 40)
	-- the shortest way out if the base side is far
	local direct = U.away(ctx.me.loc, tl, range + 40 - U.dist(ctx.me.loc, tl))
	if U.dist(ctx.me.loc, direct) < U.dist(ctx.me.loc, out) * 0.6 then out = direct end
	return Attack.Move(ctx, out)
end

local function centroid(list)
	local x, y, n = 0, 0, 0
	for i = 1, #list do
		if U.valid(list[i]) then
			local p = list[i]:GetLocation()
			x, y, n = x + p.x, y + p.y, n + 1
		end
	end
	if n == 0 then return nil, 0 end
	return Vector(x / n, y / n, 0), n
end
M.Centroid = centroid

-- Where to stand in lane between hits. plan: the role's lane plan. focus: a creep the bot is about to take (stand
-- in reach of it). A ranged hero stands at its range from the enemy creeps on our side of the wave; a melee hero
-- beside our front creeps; both further back the more the enemy heroes threaten.
-- Enemy lane creeps the bot can see between 1200 and 1600 away (the engine's lists stop at 1200): their centre.
function M.FarCreeps(ctx)
	local ok, list = pcall(ctx.bot.GetNearbyLaneCreeps, ctx.bot, 1600, true)
	if not ok or type(list) ~= "table" then return nil end
	local x, y, n = 0, 0, 0
	for _, c in ipairs(list) do
		if U.seen(c) then
			local l = c:GetLocation()
			x, y, n = x + l.x, y + l.y, n + 1
		end
	end
	if n == 0 then return nil end
	return Vector(x / n, y / n, 0), n
end

function M.LaneSpot(ctx, plan, focus)
	local me, bot = ctx.me, ctx.bot
	local ec, en = centroid(ctx.creeps.enemy)
	local ac, an = centroid(ctx.creeps.ally)
	local base = ctx.base
	local spot
	if focus ~= nil and U.valid(focus) then
		-- in reach of the creep, on the side away from the enemy heroes / toward our base
		local fl = focus:GetLocation()
		local reach = U.reach(bot, focus) - (me.melee and 25 or 60)
		local from = ac or base or me.loc
		if U.dist(me.loc, fl) <= reach then return nil end          -- already there: hold still (no needless steps)
		spot = U.toward(fl, me.loc, reach)
		if U.dist(spot, from) > U.dist(fl, from) + 80 then spot = U.toward(fl, from, reach) end
		return M.OutOfTower(ctx, spot)
	end
	if ec ~= nil then
		local from = ac or base or me.loc
		local back = me.melee and 230 or max(300, me.range - 60)
		if an == 0 or (plan and plan.overrun) then back = max(back, 650) end      -- no wave of ours: out of the creeps' reach
		back = back + ((plan and plan.standOff) or 0)
		spot = U.toward(ec, from, back)
		-- a little to the side so the wave does not body-block (stable per bot)
		local dx, dy = U.dir(ec, from)
		local side = ((ctx.pid % 2) * 2 - 1) * (me.melee and 90 or 140)
		-- Cover (PM, L18: a top carry answers harass by where it stands). With a ranged enemy hero about, the side
		-- is the one away from him, and the spot is pulled behind our own creeps as he sees them, so that to reach
		-- the bot he has to step into our creeps' range. Never further from their creeps than the bot can still
		-- last-hit from. Sideways too when the safety budget is spent (brain: mem.sideways).
		local har, hd
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc and (not v.melee or (ctx.mem.sideways ~= nil and GameTime() < ctx.mem.sideways)) then
				local d = U.dist(v.loc, ec)
				if d < 1300 and (hd == nil or d < hd) then har, hd = v, d end
			end
		end
		if har ~= nil and U.knob("kl_cover", 1) == 1 and not (plan and plan.posture == "zone") then
			local hx, hy = har.loc.x - ec.x, har.loc.y - ec.y
			local lat = hx * -dy + hy * dx                -- which side of the lane axis he is on
			local mag = (me.melee and 90 or 140) + ((ctx.mem.sideways ~= nil and GameTime() < ctx.mem.sideways) and U.knob("kl_side_shift", 160) or 0)
			side = (lat > 0 and -1 or 1) * mag
			if ac ~= nil and an >= 2 then
				local cover = U.away(ac, har.loc, U.knob("kl_cover_behind", 170))
				local lim = me.melee and U.knob("kl_cover_max_melee", 330) or (me.range + 60)
				if U.dist(cover, ec) > lim then cover = U.toward(ec, cover, lim) end
				-- between the plain spot and full cover by nerve: the better the player, the more exactly
				local k = Rating.ByNerve(bot, 0.3, 1.0)
				spot = Vector(spot.x + (cover.x - spot.x) * k, spot.y + (cover.y - spot.y) * k, 0)
				side = side * 0.4
			end
		end
		spot = Vector(spot.x - dy * side, spot.y + dx * side, 0)
	else
		-- no enemy creep within 1200. (Review 3: Sniper stood at his own tower with their wave 1270 to 1500 in
		-- front of him; Sven and Axe followed their own wave up to the enemy tower and waited there.)
		local fc = M.FarCreeps(ctx)
		local et = ctx.towers.enemy
		if fc ~= nil then
			-- their wave is in sight further out: go and stand at it, as far back as with the wave at hand
			local from = ac or base or me.loc
			local back = me.melee and 230 or max(300, me.range - 60)
			if an == 0 then back = max(back, 650) end
			ec = fc
			spot = U.toward(fc, from, back)
		elseif ac ~= nil and et ~= nil and U.valid(et) and U.dist(ac, et:GetLocation()) < U.knob("kl_wait_tower", 1000) then
			-- our wave is at their tower and theirs has not come yet: wait where the next waves will meet
			spot = U.toward(ac, base or me.loc, U.knob("kl_wait_back", 600))
		elseif ac ~= nil then
			spot = U.toward(ac, base or me.loc, 150)
		else
			spot = GetLaneFrontLocation(ctx.team, ctx.lane, -250)
			-- (review 12: with his wave dead at their tower Sven stood 1200 from it for 35 s, 1200 to 1500 from any
			-- creep.) No creep of either side in sight: walk back to where the next waves meet, about half way
			-- between the two towers, rather than wait at the old front.
			local at, et2 = ctx.towers.ally, ctx.towers.enemy
			if at ~= nil and et2 ~= nil and U.valid(at) and U.valid(et2) and spot ~= nil then
				local al, el = at:GetLocation(), et2:GetLocation()
				local mid = Vector((al.x + el.x) / 2, (al.y + el.y) / 2, 0)
				if U.dist(al, el) < 7000 and U.dist(spot, el) < U.dist(mid, el) - 300 then spot = mid end
			end
		end
	end
	if spot == nil then return nil end
	-- zone: stand between their hero and the wave when the trade is ours, so it cannot walk up to the creeps
	if plan and plan.posture == "zone" and ec ~= nil and ctx.fight ~= nil and ctx.fight.odds > U.knob("kl_zone_odds", 0.55) then
		local near, nd
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc then
				local d = U.dist(v.loc, ec)
				if nd == nil or d < nd then near, nd = v, d end
			end
		end
		if near ~= nil and nd < 1100 and nd > 250 then
			spot = U.toward(ec, near.loc, math.min(nd - 200, 280))
			return M.OutOfTower(ctx, spot)
		end
	end
	-- stay out of the reach of an enemy hero that wins the trade
	-- (review 1: this used to keep range+180, +250 when losing, from every enemy hero: 980 from a Sniper, outside
	-- any last-hit reach. Now only when the lane is really lost or the bot is hurt or the plan says safe, and never
	-- further from the creeps than it can still walk in for a last hit.)
	local F = ctx.fight
	local careful = (plan and plan.posture == "safe") or (F ~= nil and F.odds < U.knob("kl_spot_lost", 0.3) and me.hpPct < 0.7) or me.hpPct < 0.35
	-- (review 4: Axe stood 55 to 300 from Sven all lane; the clamp below pulled Sven back into his reach.) Whoever
	-- hit the bot in the last three seconds: out of its reach while careful or while the trade is not ours, and
	-- no clamp to the creeps then. It still walks in for a last hit (the focus path above) and back out.
	local hb, pushed = ctx.mem.hitBy, false
	local losing = F ~= nil and F.odds < U.knob("kl_answer_odds", 0.5)
	if hb ~= nil then
		for _, v in ipairs(ctx.foes) do
			local at = v.pid ~= nil and hb[v.pid] or nil
			-- (a ranged hero shooting a melee one cannot be answered from where the creeps are: out of its range
			-- whatever the odds say)
			local kite = me.melee and not v.melee and U.knob("kl_hit_kite", 1) == 1
			local memS = (ctx.mem.budget ~= nil and GameTime() < ctx.mem.budget) and U.knob("kl_budget_s", 15) or U.knob("kl_hit_mem", 3)
			if (careful or losing or kite) and v.live and v.loc and at ~= nil and GameTime() - at < memS then
				local keep = (v.range or 150) + (v.hull or 24) + me.hull + U.knob("kl_hit_keep", 180)
				local d = U.dist(spot, v.loc)
				if d < keep then spot = U.away(spot, v.loc, keep - d) pushed = true end
			end
		end
	end
	-- exposed (brain: they can kill what is left of it): out of the reach of every hero it sees, by more than a
	-- step, and no clamp back to the creeps
	local exposed = ctx.mem.exposed ~= nil and GameTime() < ctx.mem.exposed
	if exposed then
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc then
				local keep = max((v.range or 150) + 60, (v.power and v.power.lockRange) or 0) + U.knob("kl_exposed_keep", 150) * Rating.ByNerve(bot, 1.6, 0.6)
				local d = U.dist(spot, v.loc)
				if d < keep then spot = U.away(spot, v.loc, keep - d) pushed = true end
			end
		end
		-- and not forward of where it stands now, toward them
		if base ~= nil and U.dist(spot, base) > U.dist(me.loc, base) + 150 then
			for _, v in ipairs(ctx.foes) do
				if v.live and v.loc and U.dist(spot, v.loc) < U.dist(me.loc, v.loc) and U.dist(me.loc, v.loc) < 1100 then spot = me.loc break end
			end
		end
	end
	if careful then
		for _, v in ipairs(ctx.foes) do
			if v.live and v.loc then
				local keep = (v.range or 150) + 120
				local d = U.dist(spot, v.loc)
				if d < keep then spot = U.away(spot, v.loc, keep - d) end
			end
		end
		if ec ~= nil and not pushed then
			local far = me.range + me.hull + (me.melee and U.knob("kl_spot_max_melee", 260) or U.knob("kl_spot_max", 380))
			local d = U.dist(spot, ec)
			if d > far then spot = U.toward(ec, spot, far) end
		end
	end
	-- peel (review 8): a support whose core is being hit stands between him and the hero on him, a step toward
	-- the core's side, while it has the health for it
	do
		local pl = ctx.mem.peel
		if pl ~= nil and GameTime() - pl.at < U.knob("kl_peel_hold", 2.5) and GameTime() >= pl.at and (ctx.pos or 1) >= 4
			and me.hpPct > U.knob("kl_peel_hp", 0.5) and not exposed and pl.loc ~= nil and pl.coreLoc ~= nil then
			local d = U.dist(pl.coreLoc, pl.loc)
			if d > 200 and d < 1200 then spot = U.toward(pl.coreLoc, pl.loc, math.min(d * 0.4, 280)) end
		end
	end
	-- never beyond their tower (review 7: the far-wave spot lay behind the Dire mid tower)
	do
		local et = ctx.towers.enemy
		if et ~= nil and U.valid(et) and base ~= nil then
			local tl = et:GetLocation()
			local r = et:GetAttackRange() + U.hull(et) + me.hull + 140
			if U.dist(spot, base) > U.dist(tl, base) - r * 0.5 then spot = U.toward(tl, base, r + 60) end
		end
	end
	-- nobody stands exactly where they mean to
	local pe = ctx.P.posErr
	if pe > 0 then
		spot = Vector(spot.x + Rating.Noise(bot, "posx", 5) * pe * 0.35, spot.y + Rating.Noise(bot, "posy", 5) * pe * 0.35, 0)
	end
	return M.OutOfTower(ctx, spot)
end

return M
