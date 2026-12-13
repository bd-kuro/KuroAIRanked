-- KuroLadder engine: how dangerous a place is for this bot, from what it knows: enemy towers, enemies in sight who
-- reach the place, and enemies it has lost track of who may be near. 0 = safe, 1 = about a third of its health
-- gone in three seconds if it stands there, higher = worse.
local U = require(GetScriptDirectory() .. "/kl/util")
local World = require(GetScriptDirectory() .. "/kl/world")
local M = {}
local max, min = math.max, math.min

M.TOWER_RANGE = 700

-- Would this enemy tower shoot the bot at loc? 0 = out of range, 0.15..0.3 = in range behind a wave, 1 = on the bot.
function M.Tower(ctx, tower, loc)
	if tower == nil or not U.valid(tower) then return 0 end
	local range = tower:GetAttackRange() + U.hull(tower) + ctx.me.hull
	if range < 400 then range = M.TOWER_RANGE + 170 end
	local d = U.dist(tower:GetLocation(), loc)
	if d > range + 40 then return 0 end
	if tower:GetAttackTarget() == ctx.bot then return 1 end
	-- a tower takes the nearest creep first: count our creeps in its range
	local tl = tower:GetLocation()
	local tanks = 0
	for _, c in ipairs(ctx.creeps.ally) do
		if U.valid(c) and U.dist(c:GetLocation(), tl) < range - 50 then tanks = tanks + 1 end
	end
	if tanks >= 2 then return 0.15 end
	if tanks == 1 then return 0.45 end
	return 0.9
end

function M.At(ctx, loc)
	local me = ctx.me
	local danger = 0
	local tw = ctx.towers.enemy
	danger = danger + M.Tower(ctx, tw, loc) * U.knob("kl_tower_fear", 0.8)
	local myHp = max(1, me.hp)
	local dmg3 = 0
	for _, v in ipairs(ctx.foes) do
		if v.live and v.loc then
			local d = U.dist(v.loc, loc)
			local reach = (v.range or 150) + 200
			local dps = (v.dmg or 60) / max(0.3, v.aps or 1.5)
			local burst = (v.power and v.power.burst) or (100 + 50 * (v.level or 1))
			if d <= reach then dmg3 = dmg3 + dps * 3 + burst * 0.6
			elseif d <= reach + 500 then dmg3 = dmg3 + (dps * 3 + burst * 0.6) * (1 - (d - reach) / 500) end
		end
	end
	-- the ones not on the map
	local fog = World.MaybeNear(ctx, loc, 1300)
	for i = 1, #fog do
		local v, p = fog[i][1], fog[i][2]
		if not v.live then
			dmg3 = dmg3 + p * (150 + 60 * (v.level or 1)) * U.knob("kl_fog_fear", 0.8)
		end
	end
	danger = danger + dmg3 / myHp * 3 * 0.33
	return danger
end

-- How deep in enemy land a place is: 0 at our base .. 1 at theirs, along the straight line between the Ancients.
function M.Depth(ctx, loc)
	local a, b = ctx.base, ctx.enemyBase
	if a == nil or b == nil then return 0.5 end
	local dx, dy = b.x - a.x, b.y - a.y
	local l2 = dx * dx + dy * dy
	if l2 < 1 then return 0.5 end
	return U.clamp(((loc.x - a.x) * dx + (loc.y - a.y) * dy) / l2, 0, 1)
end

return M
