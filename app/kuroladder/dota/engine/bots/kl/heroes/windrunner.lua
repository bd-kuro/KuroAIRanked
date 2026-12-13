-- Windranger (heroes1). Positions: 4, 1.
--
-- Shackleshot (unit 800, arrow 1650/s): the target is bound to the first enemy unit or tree within 575 BEHIND it on
--   the line from Windranger (23 degree cone): 1.75-3.25 s stun, both stunned if it is a hero; nothing behind = 0.6 s.
--   The whole hero is about the angle: a strong WR shackles only with something behind the target (a second hero
--   best), and walks a few steps to find the angle when it is close; a weak WR fires it into open ground.
-- Powershot (point, up to 1 s channel, 3000 long, 125 wide, damage falls for every enemy hit): the full charge on a
--   shackled / stunned target, a short charge led onto a runner, the long-range finish, a line of creeps to clear.
-- Windrun (no target, +50% speed, evasion from all physical attacks, 3-6 s): the escape, the answer to a right-click
--   hero on her, the chase.
-- Focus Fire (unit 600, 20 s of +350/425/500 attack speed on one target, less damage): on a held hero in a fight, on
--   a tower or Roshan for a core WR; not on a hero that can walk out of range freely.
-- Gale Force (shard, vector): not cast by the bot (vector orders are not in the order API yet).
local U = require(GetScriptDirectory() .. "/kl/util")
local Cast = require(GetScriptDirectory() .. "/kl/mech/cast")
local L = require(GetScriptDirectory() .. "/kl/heroes/hlib")
local H = {}
H.name = "npc_dota_hero_windrunner"

local SHACK, POWER, RUN, FOCUS = "windrunner_shackleshot", "windrunner_powershot", "windrunner_windrun", "windrunner_focusfire"
H.spells = { [SHACK] = { manual = true }, [POWER] = { manual = true }, [RUN] = { manual = true }, [FOCUS] = { manual = true },
	windrunner_gale_force = { manual = true }, windrunner_focusfire_cancel = { manual = true } }
H.items = { blink = { mode = "both" } }

local function treesNear(ctx, loc, r)
	local ok, trees = pcall(ctx.bot.GetNearbyTrees, ctx.bot, 1600)
	local out = {}
	if not ok or type(trees) ~= "table" then return out end
	for i = 1, math.min(#trees, 60) do
		local okL, p = pcall(GetTreeLocation, trees[i])
		if okL and p ~= nil and U.dist(p, loc) <= r then out[#out + 1] = p end
	end
	return out
end

-- What stands behind v as seen from `from` (within the shackle cone and distance): "hero", "unit", "tree" or nil
function H.Behind(ctx, v, from)
	from = from or ctx.me.loc
	local dist = Cast.Val(ctx, SHACK, "shackle_distance")
	if dist <= 0 then dist = 575 end
	local ang = Cast.Val(ctx, SHACK, "shackle_angle")
	if ang <= 0 then ang = 23 end
	local p = v.loc
	local far = U.toward(from, p, U.dist(from, p) + dist)
	local function behind(q)
		local dq = U.dist(p, q)
		return dq > 20 and dq <= dist and L.InCone(p, far, q, ang)
	end
	for _, w in ipairs(L.Foes(ctx, 2000)) do if w ~= v and behind(w.loc) then return "hero", w.loc end end
	for _, c in ipairs(L.LineUnits(ctx)) do
		if c:GetTeam() ~= ctx.team and behind(c:GetLocation()) then return "unit", c:GetLocation() end
	end
	for _, q in ipairs(treesNear(ctx, p, dist)) do if behind(q) then return "tree", q end end
	return nil
end

-- A spot within `walk` of WR from where something is behind v: loc, kind
function H.AngleSpot(ctx, v, walk)
	local dist = Cast.Val(ctx, SHACK, "shackle_distance")
	if dist <= 0 then dist = 575 end
	local p = v.loc
	local cands = {}
	for _, w in ipairs(L.Foes(ctx, 2000)) do if w ~= v and U.dist(w.loc, p) <= dist then cands[#cands + 1] = { w.loc, "hero" } end end
	for _, c in ipairs(L.LineUnits(ctx)) do
		if c:GetTeam() ~= ctx.team and U.dist(c:GetLocation(), p) <= dist then cands[#cands + 1] = { c:GetLocation(), "unit" } end
	end
	for _, q in ipairs(treesNear(ctx, p, dist)) do cands[#cands + 1] = { q, "tree" } end
	local range = Cast.Range(ctx, SHACK)
	local best, bestD, bestKind
	for _, c in ipairs(cands) do
		-- stand on the ray from the anchor through v, beyond v, at the point of it nearest to WR (inside cast range)
		local ux, uy, l = U.dir(c[1], p)
		local spot = nil
		if l > 1 then
			local tt = (ctx.me.loc.x - p.x) * ux + (ctx.me.loc.y - p.y) * uy
			tt = U.clamp(tt, 150, range - 80)
			spot = Vector(p.x + ux * tt, p.y + uy * tt, 0)
		end
		local d = spot and U.dist(ctx.me.loc, spot) or 1e9
		local rank = d - (c[2] == "hero" and 200 or 0)
		if d <= walk and (bestD == nil or rank < bestD) then best, bestD, bestKind = spot, rank, c[2] end
	end
	return best, bestKind
end

function H.Think(ctx, sit)
	local me, F = ctx.me, ctx.fight
	local hm = L.Mem(ctx)
	local foes = L.Foes(ctx, 1600)

	-- 1. running: Windrun first (speed and evasion), a shackle on the chaser if it binds
	if sit == "retreat" then
		local near = foes[1]
		if near ~= nil and L.Dist(ctx, near) < 900 and Cast.Ready(ctx, RUN) then return L.O(RUN, "self", "windrun out", 0.88) end
		if near ~= nil and Cast.Ready(ctx, SHACK) and Cast.InRange(ctx, SHACK, near, 0) and H.Behind(ctx, near) then
			return L.O(SHACK, "target", "shackle chaser", 0.86, { target = near.unit, walk = false })
		end
		return nil
	end
	if #foes == 0 then
		-- a wave to clear with a full Powershot (a core WR)
		if (sit == "push" or sit == "farm") and Cast.Ready(ctx, POWER) and me.manaPct > 0.5 and (ctx.pos or 4) <= 2 then
			local loc, n = Cast.BestLine(ctx, Cast.Units(ctx, "enemy_creeps", 1500), 70, 1500)
			if loc ~= nil and n >= 4 then return L.O(POWER, "point", "powershot wave " .. n, 0.35, { loc = loc, hold = 1.0 }) end
		end
		return nil
	end

	-- 2. Shackleshot with an angle
	if Cast.Ready(ctx, SHACK) and (sit == "fight" or sit == "lane") then
		local want = sit == "fight" and (F.shouldFight or F.targetWhy == "kill") or (sit == "lane" and (F.killChance or 0) > 0.45)
		if want then
			local best, bestKind
			for _, v in ipairs(L.Foes(ctx, Cast.Range(ctx, SHACK) + 60)) do
				if not L.Immune(v) and not L.Disabled(v) then
					local kind = H.Behind(ctx, v)
					if kind == "hero" then best, bestKind = v, kind break end
					if kind ~= nil and best == nil then best, bestKind = v, kind end
				end
			end
			if best == nil and L.Sloppy(ctx, "blindshackle", 0.7, 6) then best, bestKind = F.target, "nothing" end
			if best ~= nil and best.unit ~= nil then
				hm.shackledPid, hm.shackledAt = best.pid, GameTime()
				return L.O(SHACK, "target", "shackle " .. bestKind, 0.82, { target = best.unit })
			end
		end
	end

	-- 3. Focus Fire on a held hero (or one that cannot escape) in a fight
	if Cast.Ready(ctx, FOCUS) and sit == "fight" and (F.shouldFight or F.targetWhy == "kill") then
		local v = F.target
		if v ~= nil and v.unit ~= nil and Cast.InRange(ctx, FOCUS, v, 50) then
			local held = L.Disabled(v) or L.Rooted(v) or (v.ms or 300) < me.ms - 40
			if held or F.odds > 0.7 or L.Sloppy(ctx, "focusloose", 0.6, 8) then
				return L.O(FOCUS, "target", "focus fire", 0.75, { target = v.unit })
			end
		end
	end

	-- 4. Powershot: a full charge on a held target, a short one led onto a runner, the finish
	if Cast.Ready(ctx, POWER) and (sit == "fight" or sit == "lane") then
		local dmg = Cast.Val(ctx, POWER, "powershot_damage")
		for _, v in ipairs(L.Foes(ctx, 2600)) do
			if not L.Immune(v) then
				local held = L.Disabled(v) or L.Rooted(v)
				local far = L.Dist(ctx, v) > me.range + 150
				local kill = L.Kills(ctx, "pw" .. v.pid, Cast.Resist(v, dmg * (held and 1 or 0.75), "magical"), v, 1.2)
				if held and sit == "fight" then
					return L.O(POWER, "point", "powershot held", 0.75, { loc = v.loc, hold = 1.0 })
				end
				if kill and (far or sit == "lane") and L.Steady(v) > 0.5 then
					return L.O(POWER, "point", "powershot finish", 0.78, { target = v, aim = "lead", hold = 0.75, walk = false })
				end
			end
		end
	end

	-- 5. Windrun: a right-click hero on her, or the chase
	if Cast.Ready(ctx, RUN) and sit == "fight" then
		local hitter = false
		for _, v in ipairs(L.Foes(ctx, 450)) do if (v.dmg or 0) > 90 then hitter = true end end
		local v = F.target
		if (hitter and me.lastHitByHero < 1) or (v ~= nil and L.Dist(ctx, v) > me.range + 250 and (v.ms or 300) >= me.ms - 10 and F.shouldFight) then
			return L.O(RUN, "self", hitter and "windrun evade" or "windrun chase", 0.6)
		end
	end
	return nil
end

-- A strong WR walks a few steps to find the shackle angle in a fight.
function H.Propose(ctx, out)
	if ctx.sit ~= "fight" and (ctx.intent == nil or ctx.intent.kind ~= "fight") then return end
	if not Cast.Ready(ctx, SHACK) or not L.Knows(ctx, "angle", 0.55) then return end
	local F = ctx.fight
	local v = F.target
	if v == nil or v.unit == nil or not F.shouldFight or L.Disabled(v) then return end
	if H.Behind(ctx, v) ~= nil then return end
	local spot, kind = H.AngleSpot(ctx, v, 400)
	if spot ~= nil then
		out[#out + 1] = { kind = "custom", score = 0.7, src = "hero", ttl = 0.6, why = "wr angle " .. kind, loc = spot,
			act = function(c, it) return c.act.move(it.loc, "angle") end }
	end
end

-- Lane: 600 range with a good attack: trades as a support, last hits first as a core.
function H.Lane(ctx, plan)
	plan.harass = math.max(plan.harass or 0, (ctx.pos or 4) >= 4 and 0.45 or 0.35)
	return plan
end
return H
