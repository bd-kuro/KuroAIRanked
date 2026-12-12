-- Loads the installed bot scripts into the mock (mock_api.lua) and plays simulated games against them.
-- Driven from Python (harness.py); everything here is plain Lua 5.1 so it runs the same under lua51 and luajit21.
local H = {}
local json
local Mock = nil
local Diag = nil
local K = nil
local floor, max, min = math.floor, math.max, math.min

function H.init(mock, root)
	Mock, Diag, K = mock, mock.Diag, mock.K
	H.root = root                -- folder that holds bots/ (as installed)
	H.chunks, H.sources = {}, {}
end

-- ------------------------------------------------------------------------------------------------ files
local function readFile(rel)
	local f = io.open(H.root .. "/" .. rel, "rb")
	if f == nil then return nil end
	local s = f:read("*a")
	f:close()
	return s
end

-- compiled once, run once per team (modules) or per bot (mode files)
local function compiled(rel)
	local c = H.chunks[rel]
	if c ~= nil then return c or nil end
	local src = readFile(rel)
	if src == nil then H.chunks[rel] = false return nil end
	local fn, err = loadstring(src, "@" .. rel)
	if fn == nil then
		-- does not compile as installed. If harness.py could repair it (our hook moved in front of the file's final
		-- return), the repaired copy is used from here on and the fact is kept for the report.
		local alt = H.repaired and H.repaired[rel]
		if alt ~= nil and not H.use_installed_only then
			local src2 = readFile(alt)
			local fn2 = src2 and loadstring(src2, "@" .. alt)
			if fn2 ~= nil then
				H.broken = H.broken or {}
				H.broken[rel] = err
				H.chunks[rel] = fn2
				return fn2
			end
		end
		error(err, 0)
	end
	H.chunks[rel] = fn
	return fn
end
H.compiled = compiled

function H.compileOnly(rel)          -- for the "every file compiles" check
	local src = readFile(rel)
	if src == nil then return "no such file" end
	local fn, err = loadstring(src, "@" .. rel)
	if fn == nil then return err end
	return nil
end

-- ------------------------------------------------------------------------------------------------ errors
local lastTrace = nil
local function handler(e)
	lastTrace = debug.traceback(tostring(e), 2)
	return e
end

local function where(msg)
	local src, line = tostring(msg):match("^([%w_/%.%-]+%.lua):(%d+):")
	if src == nil then return nil, 0 end
	return src, tonumber(line)
end

local function traceTouchesOurs(trace)
	if trace == nil then return false end
	for src, line in trace:gmatch("([%w_/%.%-]+%.lua):(%d+):") do
		if Mock.isOurs(src, tonumber(line)) then return true end
	end
	return false
end

local function recordError(entry, e, trace, ctx)
	local msg = tostring(e)
	local key = entry .. " | " .. msg:sub(1, 200)
	local r = Diag.errors[key]
	if r == nil then
		local src, line = where(msg)
		r = { n = 0, entry = entry, msg = msg, trace = trace, src = src, line = line,
			ours = src ~= nil and Mock.isOurs(src, line), touches_ours = traceTouchesOurs(trace), first = ctx }
		Diag.errors[key] = r
	end
	r.n = r.n + 1
end
H.recordError = recordError

H.tag = ""
local function violation(key, detail, ctx)
	key = key .. H.tag
	local r = Diag.violations[key]
	if r == nil then r = { n = 0, detail = detail, first = ctx } Diag.violations[key] = r end
	r.n = r.n + 1
end
H.violation = violation

-- the scripts' own pcall: same result, but a caught error is written down (our hooks swallow errors by design,
-- so without this a broken hook would look like a working one)
local nativePcall = pcall
local function swallowed(ok, ...)
	if ok then return ok, ... end
	local e = ...
	local msg = tostring(e)
	local key = msg:sub(1, 200)
	local r = Diag.swallowed[key]
	if r == nil then
		-- recordingPcall calls this in tail position: LuaJIT drops that frame (the script is level 2), Lua 5.1 keeps
		-- a "(tail call)" marker there (the script is level 3)
		local i = debug.getinfo(2, "Sl")
		if i ~= nil and (i.what == "tail" or (i.source or ""):find("tail call", 1, true)) then i = debug.getinfo(3, "Sl") end
		local at = i and ((i.source or "?"):gsub("^@", "") .. ":" .. (i.currentline or 0)) or "?"
		local src, line = where(msg)
		local callerOurs = i ~= nil and Mock.isOurs((i.source or ""):gsub("^@", ""), i.currentline or 0)
		r = { n = 0, msg = msg, at = at, trace = debug.traceback("caught by the pcall at:", 2), src = src, line = line,
			missing_module = msg:find("^module '.-' not found") ~= nil,
			ours = (src ~= nil and Mock.isOurs(src, line)) or false, caller_ours = callerOurs,
			time = Mock.World and Mock.World.time or nil, seed = Mock.World and Mock.World.cfg.seed or nil }
		Diag.swallowed[key] = r
	end
	r.n = r.n + 1
	return ok, ...
end
local function recordingPcall(f, ...)
	return swallowed(nativePcall(f, ...))
end

-- ------------------------------------------------------------------------------------------------ one team's VM
local function newTeam(game, team)
	local W = game.W
	local G = Mock.newTeamEnv(W, team)
	local T = { team = team, env = G, loaded = {}, bots = {}, game = game }
	G.pcall = recordingPcall
	G.package = { path = "./?.lua", loaded = T.loaded }
	for _, lib in ipairs({ "string", "table", "math", "os", "io", "debug", "coroutine", "bit", "jit", "ffi" }) do
		if rawget(G, lib) ~= nil then T.loaded[lib] = rawget(G, lib) end
	end
	T.loaded._G = G
	-- Dota's dofile takes the same kind of path as require and runs the file again each time
	function G.dofile(name)
		local rel = tostring(name) .. ".lua"
		local chunk = compiled(rel)
		if chunk == nil then error("cannot open " .. rel, 2) end
		setfenv(chunk, G)
		return chunk()
	end
	local SENTINEL = {}
	function G.require(name)
		local have = T.loaded[name]
		if have ~= nil then
			if have == SENTINEL then error("loop or previous error loading module '" .. name .. "'", 2) end
			return have
		end
		local virt = game.virtual[name]
		if virt ~= nil then
			local v = virt(G)
			T.loaded[name] = v
			return v
		end
		local rel = name:gsub("%.", "/") .. ".lua"
		local ok, chunk = pcall(compiled, rel)
		if not ok then error("error loading module '" .. name .. "' from file '" .. rel .. "':\n\t" .. tostring(chunk), 2) end
		if chunk == nil then error("module '" .. name .. "' not found:\n\tno file '" .. rel .. "'", 2) end
		T.loaded[name] = SENTINEL
		setfenv(chunk, G)
		local okRun, v = xpcall(function() return chunk(name) end, function(e) return debug.traceback(tostring(e), 2) end)
		if not okRun then
			T.loaded[name] = nil
			error(v, 0)
		end
		if v ~= nil then T.loaded[name] = v elseif T.loaded[name] == SENTINEL then T.loaded[name] = true end
		return T.loaded[name]
	end
	return T
end

-- Run a script file the way Dota runs a mode file: its own globals (GetDesire, Think ...) stay in the file.
local function loadFile(T, rel, bot)
	local env = setmetatable({}, { __index = T.env })
	local ok, chunk = pcall(compiled, rel)
	if not ok or chunk == nil then
		recordError("load " .. rel, chunk or "no such file", nil, nil)
		return nil
	end
	setfenv(chunk, env)
	T.game.W.current = bot
	local okRun, e = xpcall(chunk, handler)
	if not okRun then
		recordError("load " .. rel, e, lastTrace, bot and { hero = bot._name } or nil)
		return env, false
	end
	return env, true, e                 -- e: what the file returned (its table X, for the files that return one)
end

local function findUp(f, name)
	if type(f) ~= "function" then return nil end
	for i = 1, 60 do
		local n, v = debug.getupvalue(f, i)
		if n == nil then return nil end
		if n == name then return i, v end
	end
end

-- The upstream function a hook wraps, replaced by a probe: it still calls upstream (a "real" call), or returns a
-- value the test chose (a "set" call) so the hook can be checked on a known base.
local function probeBase(top, chain, target)
	local f = top
	for _, name in ipairs(chain) do
		local i, v = findUp(f, name)
		if i ~= nil and type(v) == "function" then f = v end
	end
	local i, v = findUp(f, target)
	if i == nil then return nil end
	local P = { orig = v, calls = 0 }
	debug.setupvalue(f, i, function(...)
		P.calls = P.calls + 1
		if P.set ~= nil then
			P.base = P.set.v
			return P.set.v
		end
		if type(v) ~= "function" then
			P.base = nil
			error("the hook's base (" .. target .. ") is a " .. type(v) .. ", not a function", 0)
		end
		local r = v(...)
		P.base = r
		return r
	end)
	return P
end

H.KINDS = { "farm", "push_top", "push_mid", "push_bot", "roam", "roshan", "retreat", "ward", "fight" }
H.KIND_FILE = { farm = "mode_farm_generic", push_top = "mode_push_tower_top_generic", push_mid = "mode_push_tower_mid_generic",
	push_bot = "mode_push_tower_bot_generic", roam = "mode_roam_generic", roshan = "mode_roshan_generic",
	retreat = "mode_retreat_generic", ward = "mode_ward_generic", fight = "mode_team_roam_generic" }
local KIND_MODE = nil

-- cfg.light: instead of the real mode file, load only the lines our installer added to it (the hook), on top of a
-- one-line GetDesire/Think. Used for the long fuzz run, where upstream's own code is not what is being tested.
local function loadLight(T, rel, bot, head, tail)
	-- Our added lines keep their line numbers; `head` stands in for upstream's part of the file (on the first line
	-- that is not ours). A changed line that opens a block ("if ... then") is closed on the spot.
	local key = "lightchunk:" .. rel
	local chunk = H.chunks[key]
	if chunk == nil then
		local src = readFile(rel)
		local ours = Mock.ours[rel]
		local out, n, headAt = {}, 0, nil
		for line in (src .. "\n"):gmatch("(.-)\r?\n") do
			n = n + 1
			if ours == true or (type(ours) == "table" and ours[n]) then
				out[n] = line
			else
				out[n] = ""
				if headAt == nil then headAt = n end
			end
		end
		-- close single changed lines that do not stand alone
		local i = 1
		while i <= n do
			if out[i] ~= "" and i ~= headAt then
				local j = i
				while j < n and out[j + 1] ~= "" do j = j + 1 end
				local block = table.concat(out, "\n", i, j)
				if loadstring(block) == nil and loadstring(block .. " end") ~= nil then out[j] = out[j] .. " end" end
				i = j + 1
			else
				i = i + 1
			end
		end
		out[headAt or 1] = head
		if tail ~= nil then out[#out + 1] = tail end
		local err
		chunk, err = loadstring(table.concat(out, "\n"), "@" .. rel)
		if chunk == nil then recordError("load(light) " .. rel, err, nil, nil) return nil end
		H.chunks[key] = chunk
	end
	local env = setmetatable({}, { __index = T.env })
	setfenv(chunk, env)
	T.game.W.current = bot
	local okRun, e = xpcall(chunk, handler)
	if not okRun then recordError("load(light) " .. rel, e, lastTrace, { hero = bot and bot._name }) return env, false end
	return env, true, e
end

local LIGHT_HEAD = {
	["bots/mode_team_roam_generic.lua"] = "local X = {} local bot = GetBot() function X.GetLastHitCreep() return nil end function GetDesire() return 0 end function Think() end",
	["bots/ability_item_usage_generic.lua"] = "local X = { ConsiderItemDesire = { item_tpscroll = function() return 0 end, item_smoke_of_deceit = function() return 0 end }, GetPushTPLocation = function() return nil end } function AbilityUsageThink() end function ItemUsageThink() end function AbilityLevelUpThink() end",
	["bots/mode_farm_generic.lua"] = "local bot = GetBot() local bEarlyGame, nDeaths = false, 0 function GetDesire() return 0 end function Think() end",
}
local LIGHT_DEFAULT = "local bot = GetBot() function GetDesire() return 0 end function Think() end"

local function loadBot(T, bot, cfg)
	local B = { unit = bot, env = {}, probe = {}, loaded = {} }
	T.bots[#T.bots + 1] = B
	for _, kind in ipairs(H.KINDS) do
		local rel = "bots/" .. H.KIND_FILE[kind] .. ".lua"
		local env, ok
		local compiles = cfg.light or pcall(compiled, rel)
		if cfg.light then env, ok = loadLight(T, rel, bot, LIGHT_HEAD[rel] or LIGHT_DEFAULT)
		elseif not compiles and H.needs_luajit and H.needs_luajit[rel] then
			-- upstream file written for LuaJIT (goto): on plain Lua 5.1 only our hook from it is loaded
			Diag.notes[rel] = "does not compile on this runtime (goto); only our hook lines were loaded"
			env, ok = loadLight(T, rel, bot, LIGHT_HEAD[rel] or LIGHT_DEFAULT)
		else env, ok = loadFile(T, rel, bot) end
		B.env[kind], B.loaded[kind] = env, ok
		if env ~= nil then
			local top = rawget(env, "GetDesire")
			if type(top) == "function" then
				B.probe[kind] = probeBase(top, { "ksDesire", "kgDesire", "kfDesire" }, "kuroBase")
				if B.probe[kind] == nil then violation("hook not found on GetDesire of " .. rel, "no kuroBase upvalue: the installer's hook did not wrap this file's GetDesire", { hero = bot._name }) end
			elseif ok then
				violation("no GetDesire after loading " .. rel, "the file loaded but defines no GetDesire", { hero = bot._name })
			end
			if kind == "farm" then
				local think = rawget(env, "Think")
				if type(think) == "function" then B.probe.farm_think = probeBase(think, { "ksThink" }, "kfThink") end
			end
		end
	end
	if not cfg.no_laning then
		if cfg.light then B.env.laning, B.loaded.laning = nil, false
		else B.env.laning, B.loaded.laning = loadFile(T, "bots/mode_laning_generic.lua", bot) end
	end
	do
		local rel = "bots/ability_item_usage_generic.lua"
		local env, ok, X
		if cfg.light then env, ok, X = loadLight(T, rel, bot, LIGHT_HEAD[rel], "return X")
		elseif not cfg.no_ability then env, ok, X = loadFile(T, rel, bot) end
		B.env.ability, B.loaded.ability = env, ok
		-- the Town Portal Scroll rule with our closing-out teleport in front of it
		if type(X) == "table" and type(X.ConsiderItemDesire) == "table" and type(X.ConsiderItemDesire.item_tpscroll) == "function" then
			B.tp = X.ConsiderItemDesire.item_tpscroll
			B.probe.tp = probeBase(B.tp, {}, "kuroTP")
			if B.probe.tp == nil then violation("hook not found on the Town Portal Scroll rule in " .. rel, "X.ConsiderItemDesire.item_tpscroll is not wrapped", { hero = bot._name }) end
		elseif ok then
			violation("no Town Portal Scroll rule after loading " .. rel, "X.ConsiderItemDesire.item_tpscroll is missing", { hero = bot._name })
		end
		if type(X) == "table" and type(X.ConsiderItemDesire) == "table" and type(X.ConsiderItemDesire.item_smoke_of_deceit) == "function" then
			B.smoke = X.ConsiderItemDesire.item_smoke_of_deceit
			B.probe.smoke = probeBase(B.smoke, {}, "kuroSmoke")
			if B.probe.smoke == nil then violation("hook not found on the Smoke of Deceit rule in " .. rel, "X.ConsiderItemDesire.item_smoke_of_deceit is not wrapped", { hero = bot._name }) end
		end
		if env ~= nil then
			local a, i = rawget(env, "AbilityUsageThink"), rawget(env, "ItemUsageThink")
			if type(a) == "function" then B.probe.ability = probeBase(a, {}, "kuroAbility") end
			if type(i) == "function" then B.probe.item = probeBase(i, {}, "kuroItem") end
			if ok and (B.probe.ability == nil or B.probe.item == nil) then
				violation("hook not found in " .. rel, "AbilityUsageThink / ItemUsageThink are not wrapped by the installer's hook", { hero = bot._name })
			end
		end
	end
	if not cfg.light and not cfg.no_purchase then
		B.env.purchase, B.loaded.purchase = loadFile(T, "bots/item_purchase_generic.lua", bot)
	end
	return B
end

-- ------------------------------------------------------------------------------------------------ a game
local Game = {}
Game.__index = Game

local function ctx(game, bot, extra)
	local c = { time = game.W.time, seed = game.cfg.seed, profile = game.cfg.profile, hero = bot and bot._name or nil, pid = bot and bot._pid or nil,
		alive = bot and bot._alive or nil }
	if extra then for k, v in pairs(extra) do c[k] = v end end
	return c
end

-- Fast path: a plain pcall. Only when a call fails with an error not seen before is it made again under xpcall,
-- to get the traceback for the record.
function Game:call(entry, bot, f, ...)
	self.W.current = bot
	local calls = Diag.calls
	calls[entry] = (calls[entry] or 0) + 1
	local ok, a, b = nativePcall(f, ...)
	if ok then return true, a, b end
	local key = entry .. " | " .. tostring(a):sub(1, 200)
	local trace = nil
	if Diag.errors[key] == nil then
		local n, args = select("#", ...), { ... }
		lastTrace = nil
		local ok2 = xpcall(function() return f(unpack(args, 1, n)) end, handler)
		trace = (not ok2) and lastTrace or "(the error did not happen again when the call was repeated for a traceback)"
	end
	recordError(entry, a, trace, ctx(self, bot))
	return false, nil
end

-- cfg: seed, customize = function(G) -> table  (the lineup file), radiant/dire = hero names by seat,
--      humans = { [pid] = true }, light, set_assigned_role, no_selection
function H.newGame(cfg)
	local game = setmetatable({ cfg = cfg, virtual = {}, teams = {}, byTeam = {}, scheduled = {} }, Game)
	local W = Mock.newWorld(cfg)
	game.W = W
	if cfg.customize ~= nil then
		game.virtual["game/Customize/general"] = cfg.customize
	end
	KIND_MODE = KIND_MODE or { farm = K.BOT_MODE_FARM, push_top = K.BOT_MODE_PUSH_TOWER_TOP, push_mid = K.BOT_MODE_PUSH_TOWER_MID,
		push_bot = K.BOT_MODE_PUSH_TOWER_BOT, roam = K.BOT_MODE_ROAM, roshan = K.BOT_MODE_ROSHAN, retreat = K.BOT_MODE_RETREAT,
		ward = K.BOT_MODE_WARD, fight = K.BOT_MODE_TEAM_ROAM, laning = K.BOT_MODE_LANING }
	local names, roles = {}, {}
	for _, team in ipairs({ K.TEAM_RADIANT, K.TEAM_DIRE }) do
		local T = newTeam(game, team)
		game.teams[#game.teams + 1] = T
		game.byTeam[team] = T
	end
	-- hero selection: Open Hyper AI's own file, with our role hook at its end
	if not cfg.no_selection and not cfg.light then
		for _, T in ipairs(game.teams) do T.selection = loadFile(T, "bots/hero_selection.lua", nil) end
		for _ = 1, 150 do
			Mock.step(W, 1)
			W.state = K.GAME_STATE_HERO_SELECTION
			local done = true
			for _, T in ipairs(game.teams) do
				local sel = T.selection
				if sel ~= nil and type(rawget(sel, "Think")) == "function" then game:call("hero_selection.Think", nil, rawget(sel, "Think")) end
				local base = T.team == K.TEAM_RADIANT and 0 or 5
				for i = 0, 4 do if not W.human[base + i] and (W.selected[base + i] or "") == "" then done = false end end
			end
			if done then break end
		end
		for _, T in ipairs(game.teams) do
			local sel = T.selection
			if sel ~= nil and type(rawget(sel, "GetBotNames")) == "function" then
				local ok, v = game:call("hero_selection.GetBotNames", nil, rawget(sel, "GetBotNames"))
				if ok then T.botNames = v end
			end
			if sel ~= nil and type(rawget(sel, "UpdateLaneAssignments")) == "function" then
				local ok, v = game:call("hero_selection.UpdateLaneAssignments", nil, rawget(sel, "UpdateLaneAssignments"))
				if ok then T.lanes = v end
			end
		end
	end
	for _, T in ipairs(game.teams) do
		local team = T.team
		local base = team == K.TEAM_RADIANT and 0 or 5
		local intended = W.intended[team]
		T.picked = {}
		local roleMod = T.loaded["bots/FunLib/aba_role"]
		local assign = type(roleMod) == "table" and type(roleMod.RoleAssignment) == "table" and roleMod.RoleAssignment[team == K.TEAM_RADIANT and "TEAM_RADIANT" or "TEAM_DIRE"] or nil
		for i = 0, 4 do
			local pid = base + i
			local picked = W.selected[pid]
			T.picked[i + 1] = picked
			local role = type(assign) == "table" and tonumber(assign[i + 1]) or (i + 1)
			roles[pid] = role
			if picked ~= nil and Mock.HEROES[picked] ~= nil then names[pid] = picked else names[pid] = intended[role] or intended[i + 1] end
			if W.human[pid] then names[pid] = cfg.human_hero or "npc_dota_hero_sniper" end
		end
	end
	W.selected = {}
	Mock.spawnHeroes(W, names, roles)
	W.time, W.state = -60, K.GAME_STATE_PRE_GAME
	for _, T in ipairs(game.teams) do
		if not cfg.light then
			T.teamDesires = loadFile(T, "bots/team_desires.lua", nil)
		else
			T.teamDesires = loadFile(T, "bots/team_desires.lua", nil)
		end
		local okS, S = pcall(T.env.require, "bots/kuro/skill")
		if okS then T.S = S else recordError("require bots/kuro/skill", S, nil, nil) end
		local okF, F = pcall(T.env.require, "bots/kuro/farm")
		if okF then T.F = F else recordError("require bots/kuro/farm", F, nil, nil) end
		local okB, Bd = pcall(T.env.require, "bots/kuro/builds")
		if okB then T.B = Bd else recordError("require bots/kuro/builds", Bd, nil, nil) end
		for _, pid in ipairs(W.players[T.team]) do
			local bot = W.byPid[pid]
			if not bot._human then
				if cfg.set_assigned_role then bot.assignedRole = bot._role end
				loadBot(T, bot, cfg)
			end
		end
		local J = T.loaded["bots/FunLib/jmz_func"]
		if type(J) == "table" then T.J = J end
	end
	return game
end

function Game:bot(pid) return self.W.byPid[pid] end
-- what each team's VM loaded with require, and which mode files loaded for its bots
function Game:loadedReport()
	local out = { modules = {}, files = {} }
	for _, T in ipairs(self.teams) do
		for name, v in pairs(T.loaded) do
			if type(name) == "string" and name:find("/", 1, true) then out.modules[name] = true end
		end
		for _, B in ipairs(T.bots) do
			for kind, ok in pairs(B.loaded) do
				local key = kind
				if out.files[key] == nil then out.files[key] = { ok = 0, failed = 0 } end
				if ok then out.files[key].ok = out.files[key].ok + 1 else out.files[key].failed = out.files[key].failed + 1 end
			end
		end
	end
	return json(out)
end
function Game:rec(pid)
	for _, T in ipairs(self.teams) do
		for _, B in ipairs(T.bots) do if B.unit._pid == pid then return B, T end end
	end
end

-- ------------------------------------------------------------------------------------------------ events
local function aliveOf(W, team)
	local out = {}
	for _, h in ipairs(W.heroes) do if h._team == team and h._alive then out[#out + 1] = h end end
	return out
end

function Game:event(name, a)
	local W = self.W
	a = a or {}
	Mock.touch(W)
	if name == "kill" then
		local h = W.byPid[a.pid]
		if h then Mock.kill(W, h, a.by and W.byPid[a.by] or nil) end
	elseif name == "kill_n" then                      -- a.team loses a.n heroes (the first alive ones, or a.pids)
		local list = aliveOf(W, a.team)
		for i = 1, min(a.n or 1, #list) do Mock.kill(W, list[i], nil) end
	elseif name == "respawn" then
		local h = W.byPid[a.pid]
		if h and not h._alive then Mock.respawn(W, h) end
	elseif name == "dead_for" then                    -- keep a hero dead for a.seconds from now
		local h = W.byPid[a.pid]
		if h then Mock.kill(W, h, nil) h._respawnAt = W.time + a.seconds end
	elseif name == "tower" then
		local t = W.towers[a.team][a.id]
		if t then
			t._alive, t._hp = false, 0
			if a.gone then t._gone = true end
		end
	elseif name == "front" then
		W.front[a.lane] = max(0, min(1, a.amount))
	elseif name == "aegis" then
		Mock.giveAegis(W, W.byPid[a.pid])
	elseif name == "roshan_kill" then
		W.roshanKill, W.roshanKills = W.time, W.roshanKills + 1
		if a.pid ~= nil then Mock.giveAegis(W, W.byPid[a.pid]) end
	elseif name == "low_hp" then
		local h = W.byPid[a.pid]
		if h and h._alive then
			h._hpFrac, h._hpFracUntil = a.frac or 0.2, W.time + (a.seconds or 30)
			h._hp = max(1, floor(h._maxHp * h._hpFrac))
			h._hitByHero = W.time
		end
	elseif name == "foes_near" then                   -- a.n enemy heroes stand a.dist from the bot for a.seconds
		local h = W.byPid[a.pid]
		if h and h._alive then
			local foes = aliveOf(W, h._team == K.TEAM_RADIANT and K.TEAM_DIRE or K.TEAM_RADIANT)
			h._pinUntil = W.time + (a.seconds or 30)
			for i = 1, min(a.n or 1, #foes) do
				foes[i]._loc = h._loc + Mock.Vector((a.dist or 600) + 40 * i, 30 * i, 0)
				foes[i]._pinUntil = W.time + (a.seconds or 30)
			end
		end
	elseif name == "unseen" then                      -- an enemy hero drops out of sight (a.seconds ago), or back in (a.on = false)
		local h = W.byPid[a.pid]
		if h then
			h._hidden = a.on ~= false
			h._hiddenAt = W.time - (a.seconds or 0)
			h._seenLoc = h._loc
		end
	elseif name == "alone" then                       -- no enemy hero anywhere near this bot for a.seconds
		local h = W.byPid[a.pid]
		if h then
			h._pinUntil = W.time + (a.seconds or 30)
			for _, f in ipairs(W.heroes) do
				if f._team ~= h._team then
					f._loc = Mock.FOUNTAIN[f._team]
					f._pinUntil = W.time + (a.seconds or 30)
				end
			end
		end
	elseif name == "gather" then                      -- a team's living heroes stand together at a lane's front
		for _, h in ipairs(aliveOf(W, a.team)) do
			local amt = a.team == K.TEAM_RADIANT and W.front[a.lane] or 1 - W.front[a.lane]
			h._loc = Mock.alongTeam(a.team, a.lane, amt - 0.02) + Mock.Vector(h._pid * 30, 0, 0)
			h._pinUntil = W.time + (a.seconds or 30)
		end
	elseif name == "level" then                       -- a hero's level, held there (a.level = nil: back to the clock's)
		local h = W.byPid[a.pid]
		if h then h._levelFix = a.level or false if a.level then h._level = a.level end end
	elseif name == "root" then
		local h = W.byPid[a.pid]
		if h then h._rooted = a.on ~= false end
	elseif name == "modifier" then
		local h = W.byPid[a.pid]
		if h then
			if not h._mods then h._mods = {} end
			h._mods[a.name] = a.on ~= false
		end
	elseif name == "hit" then                         -- an enemy hero has just damaged it
		local h = W.byPid[a.pid]
		if h then h._hitByHero = W.time end
	elseif name == "place" then                       -- stands at (x, y) for a.seconds
		local h = W.byPid[a.pid]
		if h then
			h._loc = Mock.Vector(a.x, a.y, 128)
			h._pinUntil = W.time + (a.seconds or 30)
		end
	elseif name == "channel" then
		local h = W.byPid[a.pid]
		if h then h._channeling = a.on ~= false end
	elseif name == "castable" then
		W.castable = a.on ~= false
	elseif name == "mode" then
		local h = W.byPid[a.pid]
		if h then h._mode, h._modeDesire = a.mode, a.desire or 0.5 end
	elseif name == "kills" then
		W.kills[a.pid] = (W.kills[a.pid] or 0) + (a.n or 1)
	elseif name == "camp_empty" then
		W.campEmpty[a.idx] = true
		for _, c in ipairs(W.creeps) do
			if c._kind == "neutral" and c ~= W.roshan then c._alive = false end
		end
	elseif name == "ancient_hp" then
		W.ancient[a.team]._hp = a.hp
		W.ancient[a.team]._alive = a.hp > 0
	else
		error("unknown event " .. tostring(name))
	end
end

function Game:schedule(t, name, a)
	self.scheduled[#self.scheduled + 1] = { t = t, name = name, a = a }
end

-- ------------------------------------------------------------------------------------------------ contracts
local function isNum(v) return type(v) == "number" and v == v end
local ENTRY_SET, ENTRY_REAL = {}, {}
for _, kind in ipairs(H.KINDS) do
	ENTRY_SET[kind] = "GetDesire[" .. kind .. "](set base)"
	ENTRY_REAL[kind] = "GetDesire[" .. kind .. "](real base)"
end

function Game:desire(B, kind, set)
	-- set == nil: a real call (upstream's GetDesire under the mock). set = { v = x }: the base is x.
	local env = B.env[kind]
	local f = env and rawget(env, "GetDesire")
	if type(f) ~= "function" then return nil, false end
	local P = B.probe[kind]
	if P ~= nil then P.set, P.base = set, nil end
	if P == nil and set ~= nil then return nil, false end
	local ok, v = self:call(set and ENTRY_SET[kind] or ENTRY_REAL[kind], B.unit, f)
	if P ~= nil then P.set = nil end
	if not ok then return nil, false end
	local base = P and P.base
	if set == nil and P ~= nil then
		local st = Diag.base[kind]
		if st == nil then st = { n = 0, max = -1e9, min = 1e9, ge09 = 0, not_number = 0, changed = 0 } Diag.base[kind] = st end
		st.n = st.n + 1
		if isNum(base) then
			if base > st.max then st.max = base end
			if base < st.min then st.min = base end
			if base >= 0.9 then st.ge09 = st.ge09 + 1 end
			if v ~= base then st.changed = st.changed + 1 end
		else
			st.not_number = st.not_number + 1
			if st.sample == nil then st.sample = tostring(base) end
		end
	end
	if not isNum(v) or v < 0 or v > 1.2 then
		local baseBad = not isNum(base) or base < 0 or base > 1.2
		local what = isNum(v) and (v < 0 and "below 0" or "above 1.2") or ("a " .. type(v) .. (v ~= v and " (NaN)" or ""))
		if set ~= nil and baseBad then
			-- the test fed a bad base on purpose: passing it through is not the hook's doing
			Diag.calls["bad base passed through"] = (Diag.calls["bad base passed through"] or 0) + 1
		else
			violation("desire " .. kind .. " is " .. what .. (baseBad and " (so was the base it was given)" or " (the base was a number in range)") .. (set and "" or " [real base]"),
				"returned " .. tostring(v) .. " for base " .. tostring(base), ctx(self, B.unit))
		end
	end
	return v, true, base
end

local SYNTH = { 0, 0.05, 0.25, 0.5, 0.75, 0.89, 0.9, 0.95, 1.0 }
H.SYNTH = SYNTH

local TRAIT_NAMES = { "aggr", "greed", "aware", "team" }
local DIRECT_KINDS = { "farm", "push_mid", "fight", "retreat", "roshan", "ward", "roam", "no_such_kind" }
local F_BASES = { 0, 0.4, 0.95 }
local ALLOW_KINDS = { "tp", "obs", "sentry", "dust", "no_such_thing" }
-- lean (the fuzz): the entry points that take a list of inputs are asked one input per frame, in rotation, instead
-- of all of them every frame
function Game:modules(T, B, lean)
	local S, F, bot, W = T.S, T.F, B.unit, self.W
	local turn = floor(W.time / 30) + bot._pid
	local game = self
	local function bad(key, detail) violation(key, tostring(detail), ctx(game, bot)) end
	if S ~= nil then
		local ok, mmr = self:call("S.MMR", bot, S.MMR, bot)
		local okS, s = self:call("S.Skill", bot, S.Skill, bot)
		if ok and okS then
			if mmr ~= nil and not (isNum(s) and s >= 0 and s <= 1) then bad("S.Skill is not a number in [0,1] for a bot that has an MMR", "MMR " .. tostring(mmr) .. " -> " .. tostring(s)) end
			if mmr == nil and s ~= nil then bad("S.Skill is not nil for a bot without an MMR", s) end
		end
		local okP, p = self:call("S.Persona", bot, S.Persona, bot)
		if okP then
			if type(p) ~= "table" then bad("S.Persona did not return a table", type(p))
			else
				for i = 1, 4 do
					local v = p[TRAIT_NAMES[i]]
					if not (isNum(v) and v >= 0 and v <= 1) then bad("S.Persona." .. TRAIT_NAMES[i] .. " is not a number in [0,1]", v) end
				end
				if not isNum(p.form) then bad("S.Persona.form is not a number", p.form) end
			end
		end
		if okS and isNum(s) then
			local okM, mis = self:call("S.Misread", bot, S.Misread, bot, s)
			if okM and not (mis == nil or mis == "over" or mis == "under") then bad("S.Misread returned something other than nil/over/under", mis) end
			local okB, band = self:call("S.Band", bot, S.Band, s)
			if okB and not (isNum(band) and band >= 0 and band <= 6 and band == floor(band)) then bad("S.Band is not an integer 0..6", band) end
			local okL, l = self:call("S.Learned", bot, S.Learned, "lh_shift", s, 0)
			if okL and not isNum(l) then bad("S.Learned returned a non-number with a number default", l) end
			local okC, c = self:call("S.LastHitChance", bot, S.LastHitChance, s)
			if okC and not (isNum(c) and c >= 0 and c <= 1) then bad("S.LastHitChance is not a number in [0,1]", c) end
			local okD, dn = self:call("S.DenyChance", bot, S.DenyChance, s)
			if okD and not isNum(dn) then bad("S.DenyChance is not a number", dn) end
		end
		local okPf, pf = self:call("S.PatienceFrom", bot, S.PatienceFrom)
		if okPf and not isNum(pf) then bad("S.PatienceFrom is not a number", pf) end
		local okK, kv = self:call("S.Knob", bot, S.Knob, "no_such_knob", 0.5)
		if okK and kv ~= 0.5 then bad("S.Knob did not return the default for a knob that is not set", kv) end
		local creeps = bot._alive and bot:GetNearbyLaneCreeps(1600, true) or nil
		local creep = creeps and creeps[1] or W.roshan
		local okT, got = self:call("S.TakeLastHit", bot, S.TakeLastHit, bot, creep)
		if okT and not (got == nil or got == creep) then bad("S.TakeLastHit returned something other than the creep or nil", got) end
		local okTl, lane = self:call("S.TeamLane", bot, S.TeamLane, bot)
		if okTl and not (lane == K.LANE_TOP or lane == K.LANE_MID or lane == K.LANE_BOT) then bad("S.TeamLane is not a lane", lane) end
		local okA, ahead = self:call("S.Ahead", bot, S.Ahead, bot)
		if okA and type(ahead) ~= "boolean" then bad("S.Ahead is not a boolean", ahead) end
		local okCl, cl = self:call("S.Closing", bot, S.Closing, bot)
		if okCl and not (cl == nil or cl == K.LANE_TOP or cl == K.LANE_MID or cl == K.LANE_BOT) then bad("S.Closing is neither nil nor a lane", cl) end
		local okAe, ae = self:call("S.TeamHasAegis", bot, S.TeamHasAegis, bot)
		if okAe and type(ae) ~= "boolean" then bad("S.TeamHasAegis is not a boolean", ae) end
		local okPc, pc = self:call("S.PreferCamps", bot, S.PreferCamps, bot)
		if okPc and type(pc) ~= "boolean" then bad("S.PreferCamps is not a boolean", pc) end
		self:call("S.Track", bot, S.Track, bot)
		local okLe, le = self:call("S.LaneEnd", bot, S.LaneEnd, bot)
		if okLe and not (le == nil or isNum(le)) then bad("S.LaneEnd is neither nil nor a number", le) end
		local okLa, la = self:call("S.Lapse", bot, S.Lapse, bot)
		if okLa and type(la) ~= "boolean" then bad("S.Lapse is not a boolean", la) end
		-- asked directly for every second bot only: it answers once a minute, and the others are asked through the
		-- Town Portal Scroll hook (botTick)
		if type(S.CloseTP) == "function" and (bot._pid % 2 == 1 or B.tp == nil) then
			local okTp, loc = self:call("S.CloseTP", bot, S.CloseTP, bot, nil)
			if okTp and not (loc == nil or (type(loc) == "table" and isNum(loc.x) and isNum(loc.y))) then bad("S.CloseTP is neither nil nor a location", loc) end
			if okTp and loc ~= nil then Diag.calls["S.CloseTP gave a location"] = (Diag.calls["S.CloseTP gave a location"] or 0) + 1 end
		end
		if type(S.HoldOffHighGround) == "function" and okS and isNum(s) then
			for lane = (lean and 1 + turn % 3 or 1), (lean and 1 + turn % 3 or 3) do
				local okH, hold = self:call("S.HoldOffHighGround", bot, S.HoldOffHighGround, bot, lane, s)
				if okH and type(hold) ~= "boolean" then bad("S.HoldOffHighGround is not a boolean", hold) end
				if okH and hold == true then Diag.calls["S.HoldOffHighGround said hold"] = (Diag.calls["S.HoldOffHighGround said hold"] or 0) + 1 end
			end
		end
		-- S.Desire with things a hook could hand it
		for i = (lean and 1 + turn % #DIRECT_KINDS or 1), (lean and 1 + turn % #DIRECT_KINDS or #DIRECT_KINDS) do
			local okD, d = self:call("S.Desire(direct)", bot, S.Desire, DIRECT_KINDS[i], bot, 0.5)
			if okD and not (isNum(d) and d >= 0 and d <= 1.2) then bad("S.Desire('" .. DIRECT_KINDS[i] .. "', bot, 0.5) is not a number in [0,1.2]", d) end
		end
		local okN, dnil = self:call("S.Desire(nil base)", bot, S.Desire, "farm", bot, nil)
		if okN and dnil ~= nil then bad("S.Desire with a nil base did not hand the nil back", dnil) end
	end
	if F ~= nil then
		for i = (lean and 1 + turn % #F_BASES or 1), (lean and 1 + turn % #F_BASES or #F_BASES) do
			local okD, d = self:call("F.Desire", bot, F.Desire, bot, F_BASES[i])
			if okD and not (d == nil or (isNum(d) and d >= 0 and d <= 1.2)) then bad("F.Desire is neither nil nor a number in [0,1.2]", d) end
			local okA, act = self:call("F.Active", bot, F.Active, bot)
			if okA then
				if type(act) ~= "boolean" then bad("F.Active is not a boolean", act) end
				if act then
					local key = "F.Think kind=" .. tostring(bot.kuroFarm and bot.kuroFarm.kind)
					Diag.calls[key] = (Diag.calls[key] or 0) + 1
					self:call("F.Think", bot, F.Think, bot)
				end
			end
		end
	end
	if T.B ~= nil and type(T.B.Allow) == "function" then
		for i = (lean and 1 + turn % #ALLOW_KINDS or 1), (lean and 1 + turn % #ALLOW_KINDS or #ALLOW_KINDS) do
			local okA, v = self:call("B.Allow", bot, T.B.Allow, bot, ALLOW_KINDS[i])
			if okA and type(v) ~= "boolean" then bad("B.Allow is not a boolean", v) end
			if okA and v == false then Diag.calls["B.Allow said no"] = (Diag.calls["B.Allow said no"] or 0) + 1 end
		end
	end
	if T.J ~= nil and type(T.J.IsInLaningPhase) == "function" then
		local ok, v = self:call("J.IsInLaningPhase", bot, T.J.IsInLaningPhase)
		if ok and type(v) ~= "boolean" then bad("J.IsInLaningPhase is not a boolean", v) end
	end
end

-- everything Dota would call for one bot in one frame
-- o.real: upstream's own code runs under the hooks. o.set: the hooks run on chosen bases. o.modules: our entry points.
function Game:botTick(T, B, o)
	local bot = B.unit
	local best, bestKind = -1, nil
	if o.modules then self:modules(T, B, o.lean) end
	for _, kind in ipairs(H.KINDS) do
		if o.real then
			local v = self:desire(B, kind, nil)
			if isNum(v) and v > best then best, bestKind = v, kind end
		end
		if o.set then
			if B.probe[kind] ~= nil then
				for _, base in ipairs(o.set) do
					local v = self:desire(B, kind, { v = base })
					if not o.real and isNum(v) and base == o.set[1 + (floor(self.W.time / 30) + bot._pid) % #o.set] and v > best then best, bestKind = v, kind end
				end
			end
		end
	end
	-- the farm file's Think, with our routine in front of it (asked again on a middling base first, since a base of
	-- 0.9 or more switches our routine off)
	local farm = B.env.farm and rawget(B.env.farm, "Think")
	if type(farm) == "function" and B.probe.farm_think ~= nil and B.probe.farm ~= nil then self:desire(B, "farm", { v = 0.3 }) end
	if type(farm) == "function" and B.probe.farm_think ~= nil and T.F ~= nil and bot.kuroFarm ~= nil then
		B.probe.farm_think.set = { v = nil }
		self:call("Think[farm](our routine active)", bot, farm)
		B.probe.farm_think.set = nil
	end
	if o.real and B.env.laning ~= nil then
		local f = rawget(B.env.laning, "GetDesire")
		if type(f) == "function" then
			local ok, v = self:call("GetDesire[laning overlay]", bot, f)
			if ok then
				if not isNum(v) or v < 0 or v > 1.2 then violation("desire laning (overlay file) is not a number in [0,1.2]", tostring(v), ctx(self, bot)) end
				if isNum(v) and v > best then best, bestKind = v, "laning" end
			end
		end
	end
	if bestKind ~= nil then bot._mode, bot._modeDesire = KIND_MODE[bestKind], best end
	if o.real and o.think and bestKind ~= nil and bot._alive then
		local env = B.env[bestKind]
		local f = env and rawget(env, "Think")
		if type(f) == "function" then self:call("Think[" .. bestKind .. "]", bot, f) end
	end
	if o.real and o.think and B.env.laning ~= nil and self.W.time < 12 * 60 and bot._alive and bestKind ~= "laning" then
		local f = rawget(B.env.laning, "Think")
		if type(f) == "function" then self:call("Think[laning]", bot, f) end
	end
	if B.tp ~= nil and B.probe.tp ~= nil then
		local scroll = bot._items and bot._items[15]
		if o.real and o.think and bot._alive then
			local ok, d = self:call("tpscroll rule(real)", bot, B.tp, scroll)
			if ok and not (isNum(d) and d >= 0 and d <= 1.2) then violation("the Town Portal Scroll rule's desire is not a number in [0,1.2] [real base]", tostring(d), ctx(self, bot)) end
		end
		B.probe.tp.set = { v = 0 }
		local ok, d, loc = self:call("tpscroll rule(hook only)", bot, B.tp, scroll)
		B.probe.tp.set = nil
		if ok then
			if not (isNum(d) and d >= 0 and d <= 1.2) then violation("the Town Portal Scroll hook's desire is not a number in [0,1.2]", tostring(d), ctx(self, bot)) end
			if isNum(d) and d > 0 then
				Diag.calls["tpscroll hook teleports"] = (Diag.calls["tpscroll hook teleports"] or 0) + 1
				if not (type(loc) == "table" and isNum(loc.x) and isNum(loc.y)) then violation("the Town Portal Scroll hook wants to teleport but gives no location", tostring(loc), ctx(self, bot)) end
			end
		end
	end
	if o.real and o.think and B.env.purchase ~= nil and bot._alive then
		local f = rawget(B.env.purchase, "ItemPurchaseThink")
		if type(f) == "function" then self:call("ItemPurchaseThink(real)", bot, f) end
	end
	if B.env.ability ~= nil then
		for _, pair in ipairs({ { "AbilityUsageThink", "ability" }, { "ItemUsageThink", "item" } }) do
			local f = rawget(B.env.ability, pair[1])
			local P = B.probe[pair[2]]
			if type(f) == "function" and P ~= nil then
				if o.real and o.think then
					self:call(pair[1] .. "(real)", bot, f)
				end
				P.set = { v = nil }
				local before = P.calls
				local ok = self:call(pair[1] .. "(hook only)", bot, f)
				P.set = nil
				if ok then
					local key = pair[1] .. (P.calls > before and " ran" or " lapsed")
					Diag.calls[key] = (Diag.calls[key] or 0) + 1
				end
			end
		end
	end
end

function Game:tick(dt, o)
	local W = self.W
	Mock.setWorld(W)
	Mock.step(W, dt)
	local sched = self.scheduled
	if #sched > 0 then
		for i = #sched, 1, -1 do
			if sched[i].t <= W.time then
				local e = table.remove(sched, i)
				self:event(e.name, e.a)
			end
		end
	end
	if self.onTick then self:onTick() end
	if o.quiet then return end                  -- the world moves on, no script is called
	for _, T in ipairs(self.teams) do
		local tt = T.teamDesires and rawget(T.teamDesires, "TeamThink")
		if type(tt) == "function" then self:call("TeamThink", nil, tt) end
		for _, B in ipairs(T.bots) do self:botTick(T, B, o) end
	end
end

function Game:run(untilTime, dt, o)
	while self.W.time < untilTime do self:tick(dt, o) end
end

-- ------------------------------------------------------------------------------------------------ fuzz
-- Lineups for the fuzz run. base: the lineup file as the app writes it (a table). knobs: every knob name our Lua
-- reads, with its default. Three kinds, by game number:
--   lineup  what the app writes for a ladder game: skill by hero and team, four traits per hero, learned corrections
--   knobs   the same plus every knob moved around its default and every switch flipped (test games do this)
--   broken  a lineup file that is wrong: missing or mistyped entries, values far out of range
local FLAGS = { persona = true, calls = true, closing = true, roshan = true, objectives = true, split = true, trace = true, step = true,
	close_tp = true, highground = true, builds = true }
local function copy(t)
	local o = {}
	for k, v in pairs(t) do o[k] = type(v) == "table" and copy(v) or v end
	return o
end
local knobOrder = nil
function H.fuzzLineup(base, knobs, heroes, g, rng)
	local c = copy(base)
	if knobOrder == nil or knobOrder.of ~= knobs then           -- the same order on every runtime
		knobOrder = { of = knobs }
		for name in pairs(knobs) do knobOrder[#knobOrder + 1] = name end
		table.sort(knobOrder)
	end
	local kind = (g % 4 <= 1) and "lineup" or (g % 4 == 2 and "knobs" or "broken")
	local skill, traits, kn = {}, {}, {}
	local sumR, sumD = 0, 0
	for i, h in ipairs(heroes) do
		local mmr = floor(rng() * rng() * 9000)
		if rng() < 0.15 then mmr = floor(5200 + rng() * 800) end
		skill[h] = mmr
		if i <= 5 then sumR = sumR + mmr else sumD = sumD + mmr end
		traits[h] = { aggr = floor(rng() * 100) / 100, greed = floor(rng() * 100) / 100, aware = floor(rng() * 100) / 100, team = floor(rng() * 100) / 100 }
	end
	skill.radiant, skill.dire = sumR / 5, sumD / 5
	for band = 0, 6 do
		if rng() < 0.5 then kn["lh_shift@" .. band] = -0.25 + rng() * 0.4 end
		if rng() < 0.5 then kn["farm_mult@" .. band] = 0.6 + rng() end
	end
	if kind ~= "lineup" then
		for _, name in ipairs(knobOrder) do
			local def = knobs[name]
			if rng() < 0.6 then
				if FLAGS[name] then kn[name] = rng() < 0.5 and 0 or 1
				elseif def == false then kn[name] = 6 + rng() * 10                       -- lane_end_lo / lane_end_hi: no default
				else kn[name] = def * (0.6 + rng() * 0.65) end
			end
		end
		if rng() < 0.5 then kn.camps_from = rng() end
		if rng() < 0.5 then kn.lane_end_lo, kn.lane_end_hi = 10 + rng() * 6, 6 + rng() * 6 end
	end
	c.KuroSkill, c.KuroTraits, c.KuroKnobs = skill, traits, kn
	if kind == "broken" then
		local junk = { "x", -1, 1e9, true, {}, 0, "0.5", -0.5, 7 }
		local function j() return junk[1 + floor(rng() * #junk * 0.999999)] end
		for _, h in ipairs(heroes) do
			local r = rng()
			if r < 0.2 then skill[h] = nil elseif r < 0.4 then skill[h] = j() end
			r = rng()
			if r < 0.2 then traits[h] = nil elseif r < 0.35 then traits[h] = j() elseif r < 0.6 then traits[h].aggr = j() traits[h].aware = j() traits[h].team = nil end
		end
		if rng() < 0.3 then skill.radiant = nil end
		if rng() < 0.3 then skill.dire = j() end
		for _, name in ipairs(knobOrder) do
			if rng() < 0.25 then kn[name] = j() end
		end
		local r = rng()
		if r < 0.1 then c.KuroSkill = nil elseif r < 0.2 then c.KuroTraits = j() elseif r < 0.3 then c.KuroKnobs = j() elseif r < 0.35 then c.KuroSkill = j() end
	end
	return c, kind
end

-- Random events on a coarse clock (one tick every o.dt simulated seconds, 120 by default). One call plays `games`
-- games of 60 simulated minutes.
function H.fuzz(o)
	local rng = Mock.newRng(o.seed or 12345)
	local function pick(list) return list[1 + floor(rng() * #list * 0.999999)] end
	local stats = { games = 0, ticks = 0, events = 0, lineup = 0, knobs = 0, broken = 0 }
	local heroes = {}
	for _, h in ipairs(o.radiant) do heroes[#heroes + 1] = h end
	for _, h in ipairs(o.dire) do heroes[#heroes + 1] = h end
	for g = (o.first or 1), (o.first or 1) + o.games - 1 do
		local seed = (o.seed or 12345) * 1000 + g
		local cz, kind = H.fuzzLineup(o.base, o.knobs, heroes, g, rng)
		stats[kind] = stats[kind] + 1
		H.tag = kind == "broken" and " [broken lineup file]" or ""
		local game = H.newGame({ seed = seed, radiant = o.radiant, dire = o.dire, customize = function() return cz end,
			light = o.light, set_assigned_role = (g % 3 ~= 0), no_selection = o.no_selection, profile = kind,
			humans = (g % 7 == 0) and { [floor(rng() * 5)] = true } or nil })
		local W = game.W
		W.time = 0
		local dt = o.dt or 120
		local opts = { real = not o.light, think = not o.light, modules = true, lean = o.light }
		while W.time < 3600 do
			-- the clock moves first and the events land on the new frame, so the scripts see heroes that have just
			-- died (with a coarse clock every respawn timer would otherwise have run out before they look)
			Mock.setWorld(W)
			Mock.step(W, dt)
			local nEv = floor(rng() * (2 + dt / 30))
			for _ = 1, nEv do
				local r = rng()
				local pid = floor(rng() * 10)
				stats.events = stats.events + 1
				if r < 0.30 then game:event("kill", { pid = pid, by = (pid + 5) % 10 })
				elseif r < 0.38 then game:event("kill_n", { team = pick({ K.TEAM_RADIANT, K.TEAM_DIRE }), n = 1 + floor(rng() * 5) })
				elseif r < 0.46 then game:event("low_hp", { pid = pid, frac = rng() * 0.6, seconds = 20 + rng() * 120 })
				elseif r < 0.56 then game:event("foes_near", { pid = pid, n = 1 + floor(rng() * 4), dist = 200 + rng() * 1500, seconds = 20 + rng() * 120 })
				elseif r < 0.66 then game:event("front", { lane = 1 + floor(rng() * 3), amount = rng() })
				elseif r < 0.72 then game:event("tower", { team = pick({ K.TEAM_RADIANT, K.TEAM_DIRE }), id = floor(rng() * 11), gone = rng() < 0.5 })
				elseif r < 0.76 then game:event("roshan_kill", { pid = rng() < 0.8 and pid or nil })
				elseif r < 0.80 then game:event("aegis", { pid = pid })
				elseif r < 0.84 then game:event("respawn", { pid = pid })
				elseif r < 0.88 then game:event("gather", { team = pick({ K.TEAM_RADIANT, K.TEAM_DIRE }), lane = 1 + floor(rng() * 3), seconds = 120 })
				elseif r < 0.91 then game:event("channel", { pid = pid, on = rng() < 0.5 })
				elseif r < 0.94 then game:event("castable", { on = rng() < 0.7 })
				elseif r < 0.955 then game:event("kills", { pid = pid, n = floor(rng() * 12) })
				elseif r < 0.96 then game:event("root", { pid = pid, on = rng() < 0.5 })
				elseif r < 0.965 then game:event("modifier", { pid = pid, name = "modifier_teleporting", on = rng() < 0.5 })
				elseif r < 0.97 then game:event("level", { pid = pid, level = rng() < 0.7 and (1 + floor(rng() * 30)) or nil })
				else game:event("camp_empty", { idx = 1 + floor(rng() * 18) }) end
			end
			-- every hook on two base desires chosen afresh each tick (one low or middling, one urgent now and then)
			opts.set = { floor(rng() * 90) / 100, rng() < 0.3 and (0.9 + floor(rng() * 11) / 100) or floor(rng() * 60) / 100 }
			game:tick(0, opts)
			stats.ticks = stats.ticks + 1
		end
		stats.games = stats.games + 1
	end
	H.tag = ""
	return stats
end

-- ------------------------------------------------------------------------------------------------ JSON out
local function esc(s)
	return (s:gsub('[%c"\\]', function(c)
		if c == '"' then return '\\"' elseif c == "\\" then return "\\\\" elseif c == "\n" then return "\\n" elseif c == "\t" then return "\\t" end
		return string.format("\\u%04x", c:byte())
	end))
end
function json(v, depth)
	depth = depth or 0
	local t = type(v)
	if t == "nil" then return "null" end
	if t == "boolean" then return v and "true" or "false" end
	if t == "number" then
		if v ~= v or v == math.huge or v == -math.huge then return '"' .. tostring(v) .. '"' end
		if v == floor(v) and math.abs(v) < 1e15 then return string.format("%d", v) end
		return string.format("%.6g", v)
	end
	if t == "string" then return '"' .. esc(v) .. '"' end
	if t == "table" then
		if depth > 8 then return '"<deep>"' end
		local n = #v
		local parts = {}
		if n > 0 and next(v, n) == nil then
			for i = 1, n do parts[i] = json(v[i], depth + 1) end
			return "[" .. table.concat(parts, ",") .. "]"
		end
		for k, x in pairs(v) do
			local tx = type(x)
			if tx ~= "function" and tx ~= "userdata" and tx ~= "thread" then
				parts[#parts + 1] = '"' .. esc(tostring(k)) .. '":' .. json(x, depth + 1)
			end
		end
		table.sort(parts)
		return "{" .. table.concat(parts, ",") .. "}"
	end
	return '"<' .. t .. '>"'
end
-- ------------------------------------------------------------------------------------------------ coverage
-- Which of our own lines ran (slow: a line hook; used by `harness.py coverage`, not by the test suite).
function H.coverageStart()
	H.hit = {}
	local ours, hit, getinfo = Mock.ours, H.hit, debug.getinfo
	debug.sethook(function(_, line)
		local src = getinfo(2, "S").source
		local key = src:sub(2)
		if ours[key] ~= nil then
			local t = hit[key]
			if t == nil then t = {} hit[key] = t end
			t[line] = true
		end
	end, "l")
end
function H.coverageStop()
	debug.sethook()
	local out = {}
	for key, lines in pairs(H.hit or {}) do
		local list = {}
		for n in pairs(lines) do list[#list + 1] = n end
		table.sort(list)
		out[key] = list
	end
	return json(out)
end

H.json = json
function H.diag() return json(Diag) end
function H.resetDiag() Diag.reset() end

return H
