-- TEST FALLBACK ONLY: a snapshot of core's kl/world.lua (branch engine, 13 Dec 2026), used by the roles_core tests
-- until the core's own file is on this branch. The loader prefers engine/bots/kl/world.lua whenever it exists.
-- KuroLadder engine: perception and memory. One blackboard per team holds what the team sees and has seen (never
-- anything else: enemy facts are read only from handles that CanBeSeen, from the scoreboard, and from casts and
-- teleports that happened in vision). Each bot then has its own view of that blackboard, filtered by its rating:
-- what is on its screen it knows after its reaction time, the rest only from its last look at the minimap.
local U = require(GetScriptDirectory() .. "/kl/util")
local Rating = require(GetScriptDirectory() .. "/kl/rating")
local M = {}
local max, min, floor = math.max, math.min, math.floor

local Data = nil
local function abilityData()
	if Data == nil then
		local ok, d = pcall(require, GetScriptDirectory() .. "/kl/data/abilities")
		Data = (ok and type(d) == "table") and d or false
	end
	return Data
end

M.SCREEN = 1600            -- what a player has on screen around his hero
-- seconds dead by level (7.4x; UNVERIFIED against the game files: herodata's units table replaces it)
local RESPAWN = { 12, 15, 18, 21, 24, 26, 28, 30, 32, 34, 36, 44, 46, 48, 50, 52, 54, 65, 70, 75, 80, 85, 90, 95, 100, 100, 100, 100, 100, 100 }
M.RESPAWN = RESPAWN

local Boards = {}

local function newBoard(team)
	return { team = team, t = -1e9, stamp = -1, enemies = {}, allies = {}, missing = 0, events = {}, evN = 0, fronts = {}, towers = {} }
end

function M.Event(kind, pid, loc, extra)
	local W = Boards[GetTeam()]
	if W == nil then return end
	W.evN = W.evN + 1
	W.events[(W.evN - 1) % 32 + 1] = { t = GameTime(), kind = kind, pid = pid, loc = loc, extra = extra, n = W.evN }
end

local ITEM_SLOTS = { 0, 1, 2, 3, 4, 5, 16 }
local function readItems(E, unit)
	local items = {}
	for _, slot in ipairs(ITEM_SLOTS) do
		local it = unit:GetItemInSlot(slot)
		if it ~= nil then items[it:GetName()] = true end
	end
	E.items = items
	E.itemsAt = GameTime()
end

local function cooldownOf(ab)
	local name = ab:GetName()
	local D = abilityData()
	local row = D and D[name]
	local lvl = max(1, ab:GetLevel())
	if row and row.cd ~= nil then
		if type(row.cd) == "table" then return row.cd[min(lvl, #row.cd)] or 10 end
		return row.cd
	end
	local ok, v = pcall(ab.GetCooldown, ab)        -- the listed cooldown for its level: public, not hidden state
	if ok and type(v) == "number" and v > 0 then return v end
	return 10
end

local function seeEnemy(W, E, unit, t)
	if not E.visible then
		E.visible = true
		E.seenAt = t
		M.Event("seen", E.pid, unit:GetLocation())
	end
	E.unit = unit
	E.name = unit:GetUnitName()
	E.loc = unit:GetLocation()
	E.lastAt = t
	E.hp, E.maxHp = unit:GetHealth(), unit:GetMaxHealth()
	E.mana, E.maxMana = unit:GetMana(), unit:GetMaxMana()
	E.hpRegen = unit:GetHealthRegen()
	E.facing = unit:GetFacing()
	E.ms = unit:GetCurrentMovementSpeed()
	E.range = unit:GetAttackRange()
	E.melee = E.range <= 300
	E.dmg = unit:GetAttackDamage()
	E.aps = unit:GetSecondsPerAttack()
	E.armor = unit:GetArmor()
	E.magicRes = unit:GetMagicResist()
	E.stunned = unit:IsStunned() or unit:IsHexed()
	E.immune = unit:IsMagicImmune()
	if E.itemsAt == nil or t - E.itemsAt > 1 then readItems(E, unit) end
	-- a cast in sight: remember what it was and when it comes back
	if unit:IsUsingAbility() or unit:IsCastingAbility() then
		local ab = unit:GetCurrentActiveAbility()
		if ab ~= nil then
			local name = ab:GetName()
			if E.castName ~= name or t - (E.castAt or -99) > 1.5 then
				E.castName, E.castAt = name, t
				E.cds[name] = t + cooldownOf(ab)
				E.castSeen[name] = t
				M.Event("cast", E.pid, E.loc, name)
			end
		end
	end
end

local function loseEnemy(W, E, t)
	if E.visible then
		E.visible = false
		E.lostAt = t
		E.unit = nil
		M.Event("lost", E.pid, E.loc)
	end
end

local function refresh(W)
	local t = GameTime()
	W.t = t
	local other = GetOpposingTeam()
	-- the scoreboard: who exists, who is alive, levels
	for _, pid in ipairs(GetTeamPlayers(other)) do
		local E = W.enemies[pid]
		if E == nil then
			E = { pid = pid, alive = true, visible = false, cds = {}, castSeen = {}, items = {}, level = 1, ms = 300, enemy = true }
			W.enemies[pid] = E
		end
		local alive = IsHeroAlive(pid)
		E.level = GetHeroLevel(pid) or E.level
		if E.alive and not alive then
			E.diedAt = t
			E.respawnAt = t + (RESPAWN[min(#RESPAWN, max(1, E.level))] or 60)
			loseEnemy(W, E, t)
			M.Event("death", pid, E.loc)
		elseif alive and not E.alive then
			E.respawnedAt = t
			E.loc = nil                            -- at its fountain: nobody saw where it went from there
			E.lostAt = t
			E.hp, E.mana = E.maxHp, E.maxMana
		end
		E.alive = alive
		E.mark = false
	end
	-- what is in sight now
	for _, unit in ipairs(GetUnitList(UNIT_LIST_ENEMY_HEROES)) do
		if U.seen(unit) and unit:IsHero() then
			local E = W.enemies[unit:GetPlayerID()]
			if E ~= nil and not E.mark then
				E.mark = true
				seeEnemy(W, E, unit, t)
			end
		end
	end
	local missing = 0
	for _, E in pairs(W.enemies) do
		if not E.mark then loseEnemy(W, E, t) end
		if E.alive and not E.visible and (E.lostAt == nil or t - E.lostAt > 4) then missing = missing + 1 end
	end
	W.missing = missing
	-- teleports arriving where we can see
	local tps = GetIncomingTeleports()
	if tps ~= nil then
		for _, tp in ipairs(tps) do
			local E = W.enemies[tp.playerid]
			if E ~= nil and tp.location ~= nil and IsLocationVisible(tp.location) then
				if E.tpAt == nil or t - E.tpAt > 5 then M.Event("tp", E.pid, tp.location) end
				E.tpTo, E.tpAt, E.tpLands = tp.location, t, t + (tp.time_remaining or 3)
			end
		end
	end
	-- our own side
	for i = 1, 5 do
		local u = GetTeamMember(i)
		if u ~= nil and not u:IsNull() then
			local pid = u:GetPlayerID()
			local A = W.allies[pid]
			if A == nil then A = { pid = pid, ally = true } W.allies[pid] = A end
			A.unit, A.name, A.alive = u, u:GetUnitName(), u:IsAlive()
			A.loc = u:GetLocation()
			A.hp, A.maxHp = u:GetHealth(), u:GetMaxHealth()
			A.hpPct = A.maxHp > 0 and A.hp / A.maxHp or 0
			A.mana, A.maxMana = u:GetMana(), u:GetMaxMana()
			A.manaPct = A.maxMana > 0 and A.mana / A.maxMana or 0
			A.level = u:GetLevel()
			A.pos = tonumber(u.assignedRole) or A.pos
			A.engine = u.klActive == true
			A.intent = u.klIntentPub
		end
	end
end

function M.Team()
	local team = GetTeam()
	local W = Boards[team]
	if W == nil then W = newBoard(team) Boards[team] = W end
	local t = GameTime()
	if W.t ~= t then
		if t < W.t - 1 then                       -- a new game in the same VM (tests): start clean
			W = newBoard(team)
			Boards[team] = W
		end
		refresh(W)
	end
	return W
end
function M.Reset() Boards = {} end

-- ------------------------------------------------------------------------------------------ the bot's own view
local FIELDS = { "pid", "name", "alive", "respawnAt", "level", "visible", "seenAt", "lostAt", "lastAt", "loc", "facing", "ms", "hp", "maxHp",
	"mana", "maxMana", "hpRegen", "range", "melee", "dmg", "aps", "armor", "magicRes", "items", "itemsAt", "tpTo", "tpAt", "tpLands",
	"diedAt", "respawnedAt", "stunned", "immune" }
local function snapshot(E, into, P, bot)
	local v = into or { enemy = true, cds = {}, castSeen = {} }
	for i = 1, #FIELDS do local k = FIELDS[i] v[k] = E[k] end
	-- cooldowns this bot noted: each seen cast is remembered with chance cdTrack
	for name, at in pairs(E.castSeen) do
		if v.castSeen[name] ~= at then
			v.castSeen[name] = at
			if P.cdTrack >= 1 or U.rand(bot) < P.cdTrack then v.cds[name] = E.cds[name] else v.cds[name] = nil end
		end
	end
	v.unit = nil
	v.live = false
	v.at = GameTime()
	v.src = E
	return v
end

-- The view of every enemy for this bot, refreshed once per frame.
function M.View(bot, W, P)
	local m = U.mem(bot)
	local t = GameTime()
	local view = m.view
	if view == nil or t < (m.viewAt or 0) then view = {} m.view = view m.glanceAt = nil end
	if m.viewAt == t then return view end
	m.viewAt = t
	local loc = bot:GetLocation()
	local look = false
	if m.glanceAt == nil or t >= m.glanceAt then
		look = true
		m.glanceAt = t + P.glance * (0.7 + 0.6 * U.rand(bot))
		m.glances = (m.glances or 0) + 1
	end
	for pid, E in pairs(W.enemies) do
		local v = view[pid]
		local onScreen = E.visible and E.loc ~= nil and U.dist(loc, E.loc) <= M.SCREEN
		if onScreen and Rating.Reacted(bot, "see" .. pid, E.seenAt) then
			-- in front of the bot and registered: it follows the real thing
			if v == nil or not v.live then
				v = snapshot(E, (v ~= nil and v) or nil, P, bot)
				view[pid] = v
			else
				for i = 1, #FIELDS do local k = FIELDS[i] v[k] = E[k] end
				for name, at in pairs(E.castSeen) do
					if v.castSeen[name] ~= at then
						v.castSeen[name] = at
						if P.cdTrack >= 1 or U.rand(bot) < P.cdTrack then v.cds[name] = E.cds[name] else v.cds[name] = nil end
					end
				end
			end
			v.live, v.unit, v.at = true, E.unit, t
		else
			if v ~= nil and v.live then
				-- it just left the screen (or the fog took it): the bot saw that happen
				v.live, v.unit = false, nil
				if not E.visible then v.visible, v.lostAt = false, E.lostAt or t end
			end
			if v == nil then
				v = snapshot(E, nil, P, bot)
				v.visible, v.loc, v.lostAt = false, nil, t      -- never registered: no idea where it is
				view[pid] = v
			end
			-- scoreboard facts are always in front of the player
			if v.alive ~= E.alive then
				v.alive, v.respawnAt, v.diedAt, v.respawnedAt = E.alive, E.respawnAt, E.diedAt, E.respawnedAt
				if E.alive then v.loc, v.lostAt, v.visible = nil, t, false end
			end
			v.level = E.level
			if look and (P.glanceMiss <= 0 or U.rand(bot) >= P.glanceMiss) then
				snapshot(E, v, P, bot)
			end
		end
	end
	-- only so many unseen enemies are kept track of: the ones looked at longest ago are dropped
	local unseen = {}
	for _, v in pairs(view) do
		v.forgot = false
		if v.alive and not v.visible then unseen[#unseen + 1] = v end
	end
	if #unseen > P.trackN then
		table.sort(unseen, function(a, b) return (a.lostAt or -1e9) > (b.lostAt or -1e9) end)
		for i = P.trackN + 1, #unseen do unseen[i].forgot = true end
	end
	return view
end

function M.Enemy(ctx, pid) return ctx.view[pid] end
function M.Enemies(ctx)
	local out = {}
	for _, v in pairs(ctx.view) do if v.alive then out[#out + 1] = v end end
	return out
end

-- Where an unseen enemy probably is: a disc around where it was last seen that grows with its speed.
function M.Guess(ctx, v)
	local t = GameTime()
	if not v.alive then return nil end
	if v.live and v.loc ~= nil then return v.loc, 0, 1 end
	if v.tpLands ~= nil and v.tpTo ~= nil and t - v.tpLands < 4 and t >= (v.tpAt or 0) then return v.tpTo, 300, 1 end
	if v.loc == nil then return nil end
	-- seen on the minimap at the last look (v.visible) counts from that look; otherwise from when it was lost
	local gone = max(0, t - ((v.visible and v.at) or v.lostAt or t))
	local r = min(7000, (v.ms or 300) * gone)
	local trust = 0.5 ^ (gone / max(1, ctx.P.memHalf * 3))
	return v.loc, r, trust
end

-- Enemies who may be near a place, with a rough chance each: { { v, p } ... }. A hero in sight there is 1.
function M.MaybeNear(ctx, loc, radius)
	local out = {}
	for _, v in pairs(ctx.view) do
		if v.alive and not v.forgot then
			if v.live and v.loc ~= nil then
				if U.dist(v.loc, loc) <= radius then out[#out + 1] = { v, 1 } end
			else
				local c, r, trust = M.Guess(ctx, v)
				if c ~= nil then
					local d = U.dist(c, loc)
					if d <= r + radius then
						local p = min(1, (radius / max(radius, r)) ^ 1.2) * trust
						if p > 0.03 then out[#out + 1] = { v, p } end
					end
				end
			end
		end
	end
	return out
end

function M.Missing(ctx)
	local n, list = 0, {}
	local t = GameTime()
	for _, v in pairs(ctx.view) do
		if v.alive and not v.visible and not v.forgot and (v.lostAt == nil or t - v.lostAt > 4) then n = n + 1 list[n] = v end
	end
	return n, list
end

function M.SeenCast(v, name)
	local at = v.castSeen and v.castSeen[name]
	if at == nil then return nil end
	return GameTime() - at
end
-- Is this enemy's spell known to be down? true = seen cast and still cooling, false = seen and back up, nil = never seen
function M.CooldownDown(v, name)
	local ready = v.cds and v.cds[name]
	if ready == nil then return nil end
	return GameTime() < ready
end
function M.CanSee(ctx, loc) return IsLocationVisible(loc) end

return M
