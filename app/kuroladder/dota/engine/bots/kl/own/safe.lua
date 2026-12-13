-- KuroLadder engine, full takeover: the fail-safe. When the engine's loop raises an error this runs for that frame
-- instead: nothing clever, only the game's own calls, each guarded. Hurt or with an enemy hero close: walk to the
-- nearest tower of ours (else the base). Otherwise attack-move to the lane front. A bot never just stands.
local M = {}

function M.Think(bot)
	local ok = pcall(function()
		if not bot:IsAlive() then return end
		local loc = bot:GetLocation()
		local hp = bot:GetHealth() / math.max(1, bot:GetMaxHealth())
		local foes = bot:GetNearbyHeroes(900, true, BOT_MODE_NONE) or {}
		local home = nil
		local towers = bot:GetNearbyTowers(1600, false) or {}
		if towers[1] ~= nil then home = towers[1]:GetLocation() end
		if home == nil then
			local a = GetAncient(GetTeam())
			if a ~= nil then home = a:GetLocation() end
		end
		if (hp < 0.35 or (#foes > 0 and hp < 0.6)) and home ~= nil then
			bot:Action_MoveToLocation(home)
			return
		end
		local front = GetLaneFrontLocation(GetTeam(), bot:GetAssignedLane(), -200)
		if front ~= nil then
			local dx, dy = front.x - loc.x, front.y - loc.y
			if dx * dx + dy * dy > 250 * 250 then bot:Action_AttackMove(front) end
		elseif home ~= nil then
			bot:Action_MoveToLocation(home)
		end
	end)
	return ok
end

return M
