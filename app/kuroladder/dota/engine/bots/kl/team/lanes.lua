-- KuroLadder engine, team brain: lane assignment. Positions come from the lineup's seats (the app's draft picks a
-- hero for each seat from that bot's pool, app/kuroladder/dota/draft.py); lanes follow the positions the way every
-- ranked game of 7.4x lanes them: the carry and the hard support in the safe lane, the mid alone, the offlaner and
-- the soft support in the off lane (Radiant's safe lane is bottom, Dire's is top). The person's own seat lanes by
-- the same rule, so the bot that shares his lane is his lane partner.
local M = {}
function M.Safe(team) return team == TEAM_RADIANT and LANE_BOT or LANE_TOP end
function M.Off(team) return team == TEAM_RADIANT and LANE_TOP or LANE_BOT end
function M.Of(pos, team)
	team = team or GetTeam()
	pos = tonumber(pos) or 1
	if pos == 2 then return LANE_MID end
	if pos == 1 or pos == 5 then return M.Safe(team) end
	return M.Off(team)
end
-- the lane partner's position (nil for the mid)
function M.Partner(pos)
	local p = { [1] = 5, [5] = 1, [3] = 4, [4] = 3 }
	return p[tonumber(pos) or 0]
end
return M
