-- KuroLadder: where a player of this position and rank stands in this kind of game, from real replays
-- (kuro/positions_data.lua, built by tools/build_positions.py from 869 ranked 7.42 games). Coarse zones of the map,
-- seen from the team's own side. A bot draws one zone a minute from its table cell (time, lead, towers lost on each
-- side, rank band, position) and the farm loop prefers camps and waves there. With some chance, larger for weaker
-- bots but never large (Will: low ranks coherent), it draws one of its own half's zones instead.
-- Only what a player knows: the clock, the kill score and the towers standing (the lead is estimated from those).
local Z = {}
local okS, S = pcall(require, GetScriptDirectory() .. '/kuro/skill')
local okP, P = pcall(require, GetScriptDirectory() .. '/kuro/positions_data')
if not okP or type(P) ~= "table" then P = nil end

local function knob(name, default)
	if okS and S and S.Knob then return S.Knob(name, default) end
	return default
end

local FOUNT_X, FOUNT_Y = -7456, -6938
-- The zone of a point seen from this team's side (the same cuts as tools/build_positions.py zone()).
function Z.ZoneOf(team, x, y)
	if team ~= TEAM_RADIANT then x, y = -x, -y end
	local function d(ax, ay) return math.sqrt((x - ax) ^ 2 + (y - ay) ^ 2) end
	if d(FOUNT_X, FOUNT_Y) < 4500 then return "base_own" end
	if d(-FOUNT_X, -FOUNT_Y) < 4500 then return "base_their" end
	local half = (x + y < 0) and "own" or "their"
	if (x >= -7184 and x <= -5484 and y >= -4384 and y <= 6516) or (y >= 5116 and y <= 6516 and x >= -7184 and x <= 5116) then return "off_" .. half end
	if (y >= -7084 and y <= -5434 and x >= -4884 and x <= 6616) or (x >= 4616 and x <= 6616 and y >= -7084 and y <= 4616) then return "safe_" .. half end
	if math.abs(y - x) < 1700 then return "mid_" .. half end
	if math.abs(x + y) < 1500 then return "river" end
	return ((y < x) and "jsafe_" or "joff_") .. half
end

local OWN_HALF = { safe_own = true, mid_own = true, off_own = true, jsafe_own = true, joff_own = true }

local function bandOf(v, edges)            -- edges ascending; returns 1 .. #edges + 1
	local i = 1
	for k, e in ipairs(edges) do if v >= e then i = k + 1 end end
	return i
end
local function timeBand(m)
	local i = 1
	for k, a in ipairs(P.TIME) do if m >= a then i = k end end
	return i
end
local OUTER = nil
local function lostCount(team)
	if OUTER == nil then OUTER = { TOWER_TOP_1, TOWER_TOP_2, TOWER_MID_1, TOWER_MID_2, TOWER_BOT_1, TOWER_BOT_2 } end
	local n = 0
	for _, id in ipairs(OUTER) do
		local tw = GetTower(team, id)
		if tw == nil or tw:IsNull() or not tw:IsAlive() then n = n + 1 end
	end
	return n
end
local function outerLost(team)
	local n = lostCount(team)
	if n <= 1 then return 1 elseif n <= 3 then return 2 end
	return 3
end
local function kills(team)
	local n = 0
	for _, pid in pairs(GetTeamPlayers(team)) do n = n + (GetHeroKills(pid) or 0) end
	return n
end
-- the net-worth lead a player would guess from what everyone sees: a kill about 250 gold, an outer tower about 600
function Z.LeadGuess(team)
	local other = (team == TEAM_RADIANT) and TEAM_DIRE or TEAM_RADIANT
	local k = kills(team) - kills(other)
	return knob("pos_kill_gold", 250) * k + knob("pos_tower_gold", 600) * (lostCount(other) - lostCount(team))
end

-- The cell's list { zone index, share, ... } for this bot, or nil.
function Z.Cell(bot, s)
	if P == nil then return nil end
	local pos = okS and S and S.Position and S.Position(bot) or nil
	if pos == nil then return nil end
	local team = bot:GetTeam()
	local other = (team == TEAM_RADIANT) and TEAM_DIRE or TEAM_RADIANT
	local rank = (s < knob("pos_mid_from", 0.385)) and 1 or (s < knob("pos_high_from", 0.77)) and 2 or 3
	local t = P.T[timeBand(DotaTime() / 60)]
	t = t and t[bandOf(Z.LeadGuess(team), P.LEAD)]
	t = t and t[outerLost(team)]
	t = t and t[outerLost(other)]
	t = t and t[rank]
	return t and t[pos] or nil
end

-- The zone this bot means to be in for now: { name, x, y } (world), or nil. One draw a minute.
function Z.Where(bot)
	if P == nil or knob("positions", 1) ~= 1 then return nil end
	if not (okS and S) then return nil end
	local s = S.Skill(bot)
	if s == nil then return nil end
	local t = DotaTime()
	local w = bot.kuroWhere
	if w ~= nil and t - w.at < knob("pos_every", 60) and t >= w.at then return w.zone end
	local cell = Z.Cell(bot, s)
	if cell == nil then return nil end
	local name = nil
	-- noise: falls with skill, but not to nothing and not steeply at the bottom
	local noise = knob("pos_noise_hi", 0.05) + (knob("pos_noise_lo", 0.25) - knob("pos_noise_hi", 0.05)) * (1 - s)
	if RandomFloat(0, 1) < noise then
		local own = {}
		for i, z in ipairs(P.Z) do if OWN_HALF[z[1]] then own[#own + 1] = i end end
		if #own > 0 then name = own[RandomInt(1, #own)] end
	end
	if name == nil then
		local total = 0
		for i = 2, #cell, 2 do total = total + cell[i] end
		local r, acc = RandomFloat(0, total), 0
		for i = 1, #cell - 1, 2 do
			acc = acc + cell[i + 1]
			if r <= acc then name = cell[i] break end
		end
		name = name or cell[1]
	end
	local z = P.Z[name]
	local x, y = z[2], z[3]
	if bot:GetTeam() ~= TEAM_RADIANT then x, y = -x, -y end
	local zone = { name = z[1], x = x, y = y }
	bot.kuroWhere = { at = t, zone = zone }
	return zone
end

-- How much nearer a place counts when it is in the bot's zone (the farm loop multiplies distances by this).
function Z.Pull(bot, loc)
	local w = Z.Where(bot)
	if w == nil or loc == nil then return 1 end
	if Z.ZoneOf(bot:GetTeam(), loc.x, loc.y) == w.name then return knob("pos_pull", 0.6) end
	return 1
end

return Z
