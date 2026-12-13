-- A small rig for the engine's team brain (kl/team): loads kl/ and kuro/ straight from the source tree into the mock
-- API (mock_api.lua), one Lua environment per team the way Dota gives each team its own VM, and lets a test drive the
-- clock, the heroes, the buildings and the person's chat and pings. Plain Lua 5.1: runs on lua51 and luajit21.
local R = {}
local Mock, K

function R.init(mock, klRoot, kuroRoot)
	Mock, K = mock, mock.K
	R.klRoot, R.kuroRoot = klRoot, kuroRoot
	R.chunks = {}
end

local function readFile(path)
	local f = io.open(path, "rb")
	if f == nil then return nil end
	local s = f:read("*a")
	f:close()
	return s
end

local function chunkOf(path, name)
	local c = R.chunks[path]
	if c ~= nil then return c or nil end
	local src = readFile(path)
	if src == nil then R.chunks[path] = false return nil end
	local fn, err = loadstring(src, "@" .. name)
	if fn == nil then error(err, 0) end
	R.chunks[path] = fn
	return fn
end

-- "bots/kl/team/init" -> the file in the source tree
local function fileOf(name)
	local rest = name:match("^bots/kl/(.+)$")
	if rest then return R.klRoot .. "/" .. rest .. ".lua", "bots/kl/" .. rest .. ".lua" end
	rest = name:match("^bots/kuro/(.+)$")
	if rest and R.noSkill and rest == "skill" then return nil end
	if rest then return R.kuroRoot .. "/" .. rest .. ".lua", "bots/kuro/" .. rest .. ".lua" end
	return nil
end

local function customize(cfg)
	local C = { KuroLineupId = cfg.lineup or "KL-test", KuroKnobs = {}, KuroSkill = {}, KuroSeats = { radiant = {}, dire = {} } }
	for k, v in pairs(cfg.knobs or {}) do C.KuroKnobs[k] = v end
	if cfg.noSkill then C.KuroSkill = nil end
	local function side(name, list, mmrs, traits)
		local sum = 0
		for i = 1, 5 do
			local mmr = (mmrs and mmrs[i]) or cfg.mmrAll or 3000
			sum = sum + mmr
			if C.KuroSkill then C.KuroSkill[list[i]] = mmr end
			local tr = (traits and traits[i]) or cfg.traitAll or { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5 }
			C.KuroSeats[name][i] = { mmr = mmr, aggr = tr.aggr, greed = tr.greed, aware = tr.aware, team = tr.team }
		end
		if C.KuroSkill then C.KuroSkill[name] = sum / 5 end
	end
	side("radiant", cfg.radiant, cfg.mmrRadiant, cfg.traitsRadiant)
	side("dire", cfg.dire, cfg.mmrDire, cfg.traitsDire)
	if cfg.engine ~= nil then C.KuroEngine = cfg.engine end
	return C
end

local function newTeam(game, team)
	local W = game.W
	local G = Mock.newTeamEnv(W, team)
	local loaded = {}
	G.package = { path = "./?.lua", loaded = loaded }
	for _, lib in ipairs({ "string", "table", "math", "os", "io", "debug", "coroutine", "bit", "jit" }) do
		if rawget(G, lib) ~= nil then loaded[lib] = rawget(G, lib) end
	end
	loaded._G = G
	local C = game.C
	local SENT = {}
	function G.require(name)
		local have = loaded[name]
		if have ~= nil then
			if have == SENT then error("loop loading module '" .. name .. "'", 2) end
			return have
		end
		if name == "game/Customize/general" then
			if C == nil then error("module '" .. name .. "' not found", 2) end
			loaded[name] = C
			return C
		end
		local path, label = fileOf(name)
		local chunk = path and chunkOf(path, label) or nil
		if chunk == nil then error("module '" .. name .. "' not found", 2) end
		loaded[name] = SENT
		setfenv(chunk, G)
		local ok, v = xpcall(function() return chunk(name) end, function(e) return debug.traceback(tostring(e), 2) end)
		if not ok then loaded[name] = nil error(v, 0) end
		if v == nil then v = true end
		loaded[name] = v
		return v
	end
	return { team = team, env = G, loaded = loaded }
end

-- unit methods the engine reads that mock_api.lua does not model (answers of the right type; newWorld resets the class)
R.EXTRA = {
	TimeSinceDamagedByAnyHero = function(self) if self._hitByHero then return Mock.World.time - self._hitByHero end return 99 end,
	TimeSinceDamagedByPlayer = function() return 99 end,
	TimeSinceDamagedByCreep = function() return 99 end,
	TimeSinceDamagedByTower = function() return 99 end,
	IsAncientCreep = nil,
}
function R.patch()
	for k, f in pairs(R.EXTRA) do if Mock.Unit[k] == nil then Mock.Unit[k] = f end end
end

-- cfg: radiant, dire (hero names by position 1..5), mmrRadiant / mmrDire (by position), mmrAll, knobs, humans
--      ({ [pid] = true }), seed, at (DotaTime to start at), noSkill, traitsRadiant / traitsDire
function R.newGame(cfg)
	local W = Mock.newWorld({ seed = cfg.seed or 1, radiant = cfg.radiant, dire = cfg.dire, humans = cfg.humans, human_hero = cfg.human_hero })
	R.patch()
	local names, roles = {}, {}
	for i = 1, 5 do
		names[i - 1], roles[i - 1] = cfg.radiant[i], i
		names[i + 4], roles[i + 4] = cfg.dire[i], i
	end
	if cfg.humans then
		for pid in pairs(cfg.humans) do names[pid] = cfg.human_hero or names[pid] end
	end
	Mock.spawnHeroes(W, names, roles)
	for _, h in ipairs(W.heroes) do h.assignedRole = h._role end
	W.allVisible = cfg.allVisible
	local game = { W = W, cfg = cfg, C = customize(cfg) }
	game.T = { [K.TEAM_RADIANT] = newTeam(game, K.TEAM_RADIANT), [K.TEAM_DIRE] = newTeam(game, K.TEAM_DIRE) }
	game.V = game.T[K.TEAM_RADIANT].env.Vector
	W.time = cfg.at or 0
	Mock.step(W, 0)
	return game
end

function R.env(game, team) return game.T[team].env end
function R.req(game, team, name) return game.T[team].env.require(name) end
function R.hero(game, pid) return game.W.byPid[pid] end
-- run f(...) as `bot`'s script (GetBot() is that bot)
function R.as(game, bot, f, ...)
	game.W.current = bot
	return f(...)
end
-- move the clock; heroes stay where the test put them while pinned (pin = seconds)
function R.step(game, dt) Mock.step(game.W, dt) end
function R.pin(game, pid, x, y, secs, hpFrac)
	local h = game.W.byPid[pid]
	h._loc = game.V(x, y, 128)
	h._pinUntil = game.W.time + (secs or 9999)
	if hpFrac ~= nil then h._hpFrac, h._hpFracUntil = hpFrac, game.W.time + (secs or 9999) h._hp = math.max(1, math.floor(h._maxHp * hpFrac)) end
	return h
end
-- a new creep wave now, at the lane fronts as they stand (W.front)
function R.wave(game) game.W.waveAt = -1000 Mock.step(game.W, 0) end
function R.kill(game, pid, byPid) Mock.kill(game.W, game.W.byPid[pid], byPid and game.W.byPid[byPid] or nil) end
function R.aegis(game, pid) Mock.giveAegis(game.W, game.W.byPid[pid]) end
function R.destroy(game, team, kind, id)
	local u = kind == "tower" and game.W.towers[team][id] or game.W.barracks[team][id]
	u._alive, u._hp = false, 0
	return u
end
function R.chat(game, pid, text)
	for _, f in ipairs(game.W.chat_cbs or {}) do f({ player_id = pid, string = text }) end
end
function R.ping(game, pid, x, y, normal)
	local h = game.W.byPid[pid]
	h._ping = { location = game.V(x, y, 0), time = game.W.time + 90, normal_ping = normal ~= false, player_id = pid }
end
function R.Vector(game, x, y) return game.V(x, y, 0) end
function R.chatLog() return Mock.Diag.chat end

-- the team brain's tick for `team`, run as its first living bot; returns the team picture
function R.teamTick(game, team)
	local env = game.T[team].env
	local bot = nil
	for i = 1, 5 do
		local m = env.GetTeamMember(i)
		if m ~= nil and m._alive and m:IsBot() then bot = m break end
	end
	bot = bot or env.GetTeamMember(1)
	game.W.current = bot
	local World = env.require("bots/kl/world")
	local T = env.require("bots/kl/team/init")
	local W = World.Team()
	T.Update(W)
	return T.State()
end
-- this bot's context and the team's intents for it (after a team tick)
function R.assign(game, pid)
	local bot = game.W.byPid[pid]
	local env = game.T[bot._team].env
	game.W.current = bot
	local B = env.require("bots/kl/brain")
	local T = env.require("bots/kl/team/init")
	local ctx = B.Context(bot)
	local out = {}
	T.Assign(ctx, out)
	return out, ctx
end
-- the intent the bot's whole brain picks now (core + team + role + hero)
function R.decide(game, pid)
	local bot = game.W.byPid[pid]
	local env = game.T[bot._team].env
	game.W.current = bot
	bot.klActive = true
	local B = env.require("bots/kl/brain")
	local m = env.require("bots/kl/util").mem(bot)
	m.nextThink = nil
	B.Decide(bot)
	return m.intent, m.lastError
end
-- the best team intent of a list (by score), and one of a kind
function R.best(list, kind)
	local b
	for _, it in ipairs(list) do
		if (kind == nil or it.kind == kind) and (b == nil or it.score > b.score) then b = it end
	end
	return b
end
function R.whys(list)
	local w = {}
	for _, it in ipairs(list) do w[#w + 1] = it.kind .. ":" .. string.format("%.2f", it.score) .. ":" .. tostring(it.why) end
	return table.concat(w, " | ")
end

return R
