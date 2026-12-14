-- KuroLadder engine, full takeover: the fail-safe. When the engine's loop raises an error (or rests after five in a
-- minute) this moves the bot instead: nothing clever, only the game's own calls, each guarded. It never walks past
-- the outermost standing tower of ours on its lane: hurt (under kl_safe_hp) or with an enemy hero close, it goes to
-- that tower and stands there; otherwise it attack-moves to the lane front, held back to that tower when the front
-- is beyond it. (Skill points, buying and the inventory go on meanwhile: entry.lua's upkeep.)
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}

local function dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end
local LANE_TOWERS = nil
local function laneTowers(lane)
	if LANE_TOWERS == nil then
		LANE_TOWERS = {}
		pcall(function()
			LANE_TOWERS[LANE_TOP] = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3 }
			LANE_TOWERS[LANE_MID] = { TOWER_MID_1, TOWER_MID_2, TOWER_MID_3 }
			LANE_TOWERS[LANE_BOT] = { TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 }
		end)
	end
	return LANE_TOWERS[lane] or LANE_TOWERS[LANE_MID] or {}
end

-- The outermost standing tower of ours on this lane (tier 1, else 2, else 3), else a base tower, else the Ancient:
-- its place, and how far it stands from our Ancient.
function M.Anchor(team, lane)
	local anc = GetAncient(team)
	local base = anc and anc:GetLocation() or nil
	for _, id in ipairs(laneTowers(lane)) do
		local ok, tw = pcall(GetTower, team, id)
		if ok and tw ~= nil and not tw:IsNull() and tw:IsAlive() then
			local loc = tw:GetLocation()
			return loc, base and dist(loc, base) or 0
		end
	end
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
		local ok, tw = pcall(GetTower, team, id)
		if ok and tw ~= nil and not tw:IsNull() and tw:IsAlive() then
			local loc = tw:GetLocation()
			return loc, base and dist(loc, base) or 0
		end
	end
	return base, 0
end

function M.Think(bot)
	local ok = pcall(function()
		if not bot:IsAlive() then return end
		local team = GetTeam()
		local loc = bot:GetLocation()
		local hp = bot:GetHealth() / math.max(1, bot:GetMaxHealth())
		local foes = bot:GetNearbyHeroes(900, true, BOT_MODE_NONE) or {}
		local lane = bot:GetAssignedLane()
		local anchor, anchorD = M.Anchor(team, lane)
		local anc = GetAncient(team)
		local base = anc and anc:GetLocation() or nil
		if anchor == nil then return end
		-- (a point just behind the tower, toward our base: under it, not in front of it)
		local home = anchor
		if base ~= nil then
			local d = dist(anchor, base)
			if d > 1 then home = Vector(anchor.x + (base.x - anchor.x) / d * 250, anchor.y + (base.y - anchor.y) / d * 250, 0) end
		end
		local lowHp = U.knob("kl_safe_hp", 0.35)
		if hp < lowHp or (#foes > 0 and hp < 0.6) then
			if dist(loc, home) > 150 then bot:Action_MoveToLocation(home) end
			return
		end
		local front = GetLaneFrontLocation(team, lane, -200)
		local goal = home
		if front ~= nil and base ~= nil and dist(front, base) <= anchorD then goal = front end
		if dist(goal, loc) > 250 then bot:Action_AttackMove(goal) end
	end)
	return ok
end

return M
