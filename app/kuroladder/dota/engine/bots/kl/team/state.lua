-- KuroLadder engine, team brain: the team's picture of the game, built once per team tick (kl_team_tick) from what
-- every player of the team can know: the scoreboard (who is alive, levels, kills, the top bar's respawn timers),
-- the buildings standing on the map, our own heroes, creeps and items, the Aegis, Roshan's kill time, and the enemy
-- heroes as the caller sees them (its World view, which the rating thins out). Never a hidden fact.
-- The rules (objective.lua, roshan.lua, ...) read only this table, so a test can hand them a made-up one.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local World = require(GetScriptDirectory() .. "/kl/world")
local Coord = require(GetScriptDirectory() .. "/kl/team/coord")
local M = {}
local max, min = math.max, math.min

M.LANES = { LANE_TOP, LANE_MID, LANE_BOT }
M.LANE_NAME = { [LANE_TOP] = "top", [LANE_MID] = "mid", [LANE_BOT] = "bot" }
local TW, RX = nil, nil
function M.Tables()
	if TW == nil then
		TW, RX = {}, {}
		TW[LANE_TOP], RX[LANE_TOP] = { TOWER_TOP_1, TOWER_TOP_2, TOWER_TOP_3 }, { BARRACKS_TOP_MELEE, BARRACKS_TOP_RANGED }
		TW[LANE_MID], RX[LANE_MID] = { TOWER_MID_1, TOWER_MID_2, TOWER_MID_3 }, { BARRACKS_MID_MELEE, BARRACKS_MID_RANGED }
		TW[LANE_BOT], RX[LANE_BOT] = { TOWER_BOT_1, TOWER_BOT_2, TOWER_BOT_3 }, { BARRACKS_BOT_MELEE, BARRACKS_BOT_RANGED }
	end
	return TW, RX
end
local function standing(u) return u ~= nil and type(u.IsNull) == "function" and not u:IsNull() and u:IsAlive() end
M.Standing = standing

-- Roshan's pits as every player knows them (7.41+: by day the Dire-side pit, at night the Radiant-side one)
local PIT_DAY, PIT_NIGHT = nil, nil
function M.Pit(t)
	if PIT_DAY == nil then PIT_DAY, PIT_NIGHT = Vector(2980, -2816, 1107), Vector(-2984, 2349, 1092) end
	if (t or DotaTime()) % 600 < 300 then return PIT_DAY end
	return PIT_NIGHT
end

local function kills(team)
	local n = 0
	for _, pid in ipairs(GetTeamPlayers(team)) do n = n + (GetHeroKills(pid) or 0) end
	return n
end
local function towersUp(team)
	local tw = M.Tables()
	local n = 0
	for _, l in ipairs(M.LANES) do
		for k = 1, 3 do if standing(GetTower(team, tw[l][k])) then n = n + 1 end end
	end
	return n
end

-- a team memory that lives across ticks (creep sightings, threat start, ...)
local mem = {}
function M.Mem(team)
	local r = mem[team]
	if r == nil then r = { creepSeen = {}, diedAt = {} } mem[team] = r end
	return r
end
function M.Reset() mem = {} end

-- Our creeps at the building of theirs this lane's entry would hit (its T3, else a barracks, else a base tower or
-- the Ancient): without them a tower takes little damage (backdoor protection; O1: 2132 damage to a T3 with no wave,
-- nothing fell). A wave there in the last hg_creep_mem seconds counts (P2, 4600: waves come and die every 30 s, and
-- the answer flipped every few seconds, which broke entries and sieges under way).
local function entryTarget(other, lane)
	local tw, rx = M.Tables()
	local target = GetTower(other, tw[lane][3])
	if standing(target) then return target end
	for _, id in ipairs(rx[lane]) do
		local b = GetBarracks(other, id)
		if standing(b) then return b end
	end
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
		local b = GetTower(other, id)
		if standing(b) then return b end
	end
	local a = GetAncient(other)
	if standing(a) then return a end
	return nil
end
local function creepsNear(u, creeps)
	local range = U.knob("hg_creep_range", 1100)
	local l = u:GetLocation()
	for i = 1, #creeps do
		local c = creeps[i]
		if c ~= nil and not c:IsNull() and c:IsAlive() and U.dist(c:GetLocation(), l) < range then return true end
	end
	return false
end
M.CreepsNear = creepsNear

-- Build the picture. W: the team blackboard (world.lua). caller: the bot whose view the calls are made from.
function M.Build(W, caller)
	local team, other = GetTeam(), GetOpposingTeam()
	local t = DotaTime()
	local tm = M.Mem(team)
	local S = { t = t, team = team, other = other, W = W, caller = caller }
	-- scoreboard
	local mine, theirs = 0, 0
	for _, pid in ipairs(GetTeamPlayers(team)) do if IsHeroAlive(pid) then mine = mine + 1 end end
	S.dead = {}
	for _, pid in ipairs(GetTeamPlayers(other)) do
		local alive = IsHeroAlive(pid)
		if alive then theirs = theirs + 1
		else
			local E = W and W.enemies and W.enemies[pid]
			if tm.diedAt[pid] == nil then tm.diedAt[pid] = (E and E.diedAt and (t - (GameTime() - E.diedAt))) or t end
			local back = E and E.respawnAt and (E.respawnAt - GameTime()) or nil
			if back == nil then
				-- the top bar's timer, estimated the way a player does it: who died when, a hero of that level
				local lvl = GetHeroLevel(pid) or 1
				back = tm.diedAt[pid] + min(100, U.knob("respawn_base", 6) + U.knob("respawn_per_level", 3.7) * lvl) - t
			end
			S.dead[#S.dead + 1] = { pid = pid, back = max(0, back), diedAt = tm.diedAt[pid] }
		end
		if alive then tm.diedAt[pid] = nil end
	end
	table.sort(S.dead, function(a, b) return a.back < b.back end)
	S.lastDeath = -1e9
	for _, d in ipairs(S.dead) do if d.diedAt > S.lastDeath then S.lastDeath = d.diedAt end end
	tm.lastDeath = max(tm.lastDeath or -1e9, S.lastDeath)
	S.lastTheirDeath = tm.lastDeath
	S.mine, S.theirs = mine, theirs
	S.kills, S.theirKills = kills(team), kills(other)
	-- buildings
	local tw, rx = M.Tables()
	S.towersUp, S.theirTowersUp = towersUp(team), towersUp(other)
	S.outer, S.raxOpen, S.t3 = {}, {}, {}
	S.anyRaxOpen, S.anyRaxStanding, S.t3Down, S.t2Open = false, false, false, false
	S.theirStanding = 0
	for _, l in ipairs(M.LANES) do
		for k = 1, 2 do
			local u = GetTower(other, tw[l][k])
			if standing(u) then S.outer[l] = S.outer[l] or u end
		end
		local t3 = GetTower(other, tw[l][3])
		S.t3[l] = standing(t3) and t3 or nil
		if S.t3[l] then S.theirStanding = S.theirStanding + 1 else S.t3Down = true end
		if not standing(GetTower(other, tw[l][1])) and not standing(GetTower(other, tw[l][2])) then S.t2Open = true end
		for _, id in ipairs(rx[l]) do
			local b = GetBarracks(other, id)
			if standing(b) then S.anyRaxStanding = true S.theirStanding = S.theirStanding + 1
			else S.raxOpen[l] = true S.anyRaxOpen = true end
		end
	end
	S.t4up = 0
	S.t4 = {}
	for _, id in ipairs({ TOWER_BASE_1, TOWER_BASE_2 }) do
		local u = GetTower(other, id)
		if standing(u) then S.t4up = S.t4up + 1 S.t4[#S.t4 + 1] = u end
	end
	S.t4sDown = S.t4up == 0
	S.ancient, S.ourAncient = GetAncient(other), GetAncient(team)
	S.ancientLoc = S.ancient and S.ancient:GetLocation()
	S.ourAncientLoc = S.ourAncient and S.ourAncient:GetLocation()
	-- lane fronts
	S.front, S.frontLoc = {}, {}
	for _, l in ipairs(M.LANES) do
		S.front[l] = GetLaneFrontAmount(team, l, false)
		S.frontLoc[l] = GetLaneFrontLocation(team, l, 0)
	end
	-- our creeps at the building each lane's entry would hit
	local creeps = GetUnitList(UNIT_LIST_ALLIED_CREEPS) or {}
	S.creepsAt = {}
	for _, l in ipairs(M.LANES) do
		local target = entryTarget(other, l)
		local key = l
		if target == nil then S.creepsAt[l] = true
		elseif U.knob("end_open", 1) == 1 and S.t4sDown then S.creepsAt[l] = true          -- the Ancient is open: heroes take it
		elseif creepsNear(target, creeps) then tm.creepSeen[key] = t S.creepsAt[l] = true
		else S.creepsAt[l] = tm.creepSeen[key] ~= nil and t - tm.creepSeen[key] <= U.knob("hg_creep_mem", 25) and t >= tm.creepSeen[key] end
		S.entry = S.entry or {}
		S.entry[l] = target
	end
	-- us
	S.allies, S.byPid, S.human, S.aegis = {}, {}, nil, false
	for i = 1, 5 do
		local u = GetTeamMember(i)
		if u ~= nil and not u:IsNull() then
			local a = { unit = u, pid = u:GetPlayerID(), alive = u:IsAlive(), loc = u:GetLocation(), slot = i, isBot = u:IsBot() }
			a.hpPct = a.alive and u:GetHealth() / max(1, u:GetMaxHealth()) or 0
			a.pos = Coord.Pos(u)
			a.s = a.isBot and Coord.Skill(u) or nil
			a.ms = a.alive and (u:GetCurrentMovementSpeed() or 300) or 300
			a.engine = u.klActive == true
			if a.alive and u:FindItemSlot("item_aegis") >= 0 then S.aegis, S.aegisUnit = true, u end
			if not a.isBot then S.human = u end
			if a.alive and S.ancient then a.onHG = U.dist(a.loc, S.ancientLoc) < U.knob("hg_zone", 4400) end
			S.allies[#S.allies + 1] = a
			S.byPid[a.pid] = a
		end
	end
	-- a tower or barracks of theirs in front of one of us is nearly dead
	S.finishing = false
	for _, a in ipairs(S.allies) do
		if a.alive and not S.finishing then
			for _, list in ipairs({ a.unit:GetNearbyTowers(1000, true) or {}, a.unit:GetNearbyBarracks(1000, true) or {} }) do
				for _, b in pairs(list) do
					if standing(b) and b:GetHealth() < U.knob("hg_finish", 0.25) * b:GetMaxHealth() then S.finishing = true end
				end
			end
		end
	end
	-- the scoreboard lead (from minute ahead_from): kills and towers standing, what everyone sees
	S.ahead, S.behind = false, false
	if t >= 60 * U.knob("ahead_from", 18) then
		local k, tws = S.kills - S.theirKills, S.towersUp - S.theirTowersUp
		S.ahead = (k >= U.knob("ahead_kills", 8) and tws >= 0) or tws >= U.knob("ahead_towers", 2)
		S.behind = (-k >= U.knob("ahead_kills", 8) and -tws >= 0) or -tws >= U.knob("ahead_towers", 2)
	end
	-- Roshan as everyone knows him
	local killed = GetRoshanKillTime()
	S.roshDead = killed ~= nil and killed > 0 and t - killed < 11 * 60 + 5
	S.pit = M.Pit(t)
	-- the enemy heroes as the caller knows them (seen now or recently; the Aegis seen in an inventory)
	S.seen = {}
	S.theirAegis = false
	if caller ~= nil and W ~= nil then
		local okV, view = pcall(World.View, caller, W, Rating.Profile(caller))
		if okV and type(view) == "table" then
			S.view = view
			for _, v in pairs(view) do
				if v.alive and v.loc ~= nil and (v.live or (v.lastAt ~= nil and GameTime() - v.lastAt < 3)) then S.seen[#S.seen + 1] = v end
				if v.alive and v.items and v.items.item_aegis then S.theirAegis = true end
			end
		end
	end
	-- what the whole team sees right now near its own buildings (a player sees his base under attack: the alert)
	S.visible = {}
	for _, u in ipairs(GetUnitList(UNIT_LIST_ENEMY_HEROES) or {}) do
		if u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() and u:IsHero() then S.visible[#S.visible + 1] = u end
	end
	S.callSkill = caller and Coord.CallSkill(Coord.Skill(caller)) or 0.5
	return S
end

-- ------------------------------------------------------------------------------------------------ helpers on S
-- How long a numbers lead will last: seconds until enough of their dead are back that the lead drops under `need`;
-- also the lead now (their dead minus ours).
function M.Edge(S, need)
	local lead = #S.dead - (5 - S.mine)
	if lead < need or need < 1 then return 0, lead end
	local d = S.dead[lead - need + 1]
	return d and d.back or 0, lead
end
-- dead for at least `atLeast` more seconds
function M.GoneFor(S, atLeast)
	local n = 0
	for _, d in ipairs(S.dead) do if atLeast <= 0 or d.back >= atLeast then n = n + 1 end end
	return n
end
-- seconds for the team to get somewhere: the third-nearest living hero's walk (8 s when far and close_tp says so)
function M.Travel(S, loc)
	if loc == nil then return 0 end
	local ds = {}
	for _, a in ipairs(S.allies) do if a.alive then ds[#ds + 1] = U.dist(a.loc, loc) end end
	table.sort(ds)
	local d = ds[min(3, #ds)] or 99999
	local secs = d / U.knob("hg_speed", 330)
	if d > U.knob("close_tp_min", 4500) then secs = min(secs, U.knob("hg_tp_time", 999)) end
	return secs
end
function M.Centroid(S)
	local x, y, n = 0, 0, 0
	for _, a in ipairs(S.allies) do if a.alive then x, y, n = x + a.loc.x, y + a.loc.y, n + 1 end end
	if n == 0 then return nil end
	return Vector(x / n, y / n, 0)
end

return M
