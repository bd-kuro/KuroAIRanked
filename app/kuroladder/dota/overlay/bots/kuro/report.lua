-- KuroLadder report hook (test version 0.1). Prints status lines to the console only.
-- Lines start with "[KUROLADDER]" so the app can find them in console.log.
local R = {}
local VERSION = "4.0"
local loaded = false
local lastBeat = -1000
local ended = false

local function safe(f, ...)
	local ok, v = pcall(f, ...)
	if ok then return v end
	return nil
end

local function num(v)
	if v == nil then return "null" end
	return string.format("%.0f", v)
end

local function teamName(t)
	if t == TEAM_RADIANT then return "radiant" end
	if t == TEAM_DIRE then return "dire" end
	return tostring(t)
end

local function playersLine()
	local parts = {}
	local ids = safe(GetTeamPlayers, GetTeam()) or {}
	for i, pid in ipairs(ids) do
		local unit = safe(GetTeamMember, i)
		local hero = safe(GetSelectedHeroName, pid) or "?"
		local bot = safe(IsPlayerBot, pid)
		local lh, dn, nw, lvl = nil, nil, nil, nil
		if unit ~= nil then
			lh = safe(function() return unit:GetLastHits() end)
			dn = safe(function() return unit:GetDenies() end)
			nw = safe(function() return unit:GetNetWorth() end)
			lvl = safe(function() return unit:GetLevel() end)
		end
		parts[#parts + 1] = string.format('{"pid":%s,"bot":%s,"hero":"%s","k":%s,"d":%s,"a":%s,"lh":%s,"dn":%s,"nw":%s,"lvl":%s}',
			num(pid), tostring(bot == true), tostring(hero),
			num(safe(GetHeroKills, pid)), num(safe(GetHeroDeaths, pid)), num(safe(GetHeroAssists, pid)),
			num(lh), num(dn), num(nw), num(lvl))
	end
	return "[" .. table.concat(parts, ",") .. "]"
end

-- gg = ff (13 Dec 2026, Will): when the person playing types "gg" (or "ff") in chat, their team concedes. The app
-- counts it as a loss the moment it reads this line, so they can leave straight away. Only a human can do it: bots
-- never concede, and a bot typing gg (they do, after a game) means nothing here.
local GG_WORDS = { ["gg"] = true, ["ff"] = true, ["gg wp"] = true, ["ggwp"] = true, ["gg go next"] = true, ["/ff"] = true }
local conceded = false
local lastChat = nil
local chatAt = nil

local function onChat(c)
	if conceded or type(c) ~= "table" then return end
	local pid, text = c.player_id, c.string
	if pid == nil or type(text) ~= "string" then return end
	if safe(IsPlayerBot, pid) ~= false then return end
	-- (one message can arrive through more than one installed callback)
	local now = safe(GameTime) or 0
	if lastChat ~= nil and lastChat[1] == pid and lastChat[2] == text and now - lastChat[3] < 1 then return end
	lastChat = { pid, text, now }
	local words = string.lower(text):gsub("^%s+", ""):gsub("%s+$", "")
	if not GG_WORDS[words] then
		-- anything else the person on this team types may be an order to the bots (kuro/skill.lua M.HumanChat)
		if safe(GetTeamForPlayer, pid) == GetTeam() then
			-- the engine's team brain (kl/team/orders.lua) parses it (knob kl_orders_own, default 1); with
			-- kl_orders_own 0, or the engine off for everyone (knob engine 0), kuro/skill.lua does, for the old base
			local own = true
			local okC, C = pcall(require, "game/Customize/general")
			local K = okC and type(C) == "table" and type(C.KuroKnobs) == "table" and C.KuroKnobs or {}
			if tonumber(K.kl_orders_own) == 0 or tonumber(K.engine) == 0 then own = false end
			local heard = false
			if not own then
				local okS, S = pcall(require, GetScriptDirectory() .. "/kuro/skill")
				if okS and type(S) == "table" and type(S.HumanChat) == "function" then pcall(S.HumanChat, text) heard = true end
			end
			if not heard then
				local okK, O = pcall(require, GetScriptDirectory() .. "/kl/team/orders")
				if okK and type(O) == "table" and type(O.HumanChat) == "function" then pcall(O.HumanChat, text) end
			end
		end
		return
	end
	conceded = true
	local mine = safe(GetTeamForPlayer, pid) == GetTeam()
	if mine then
		print(string.format('[KUROLADDER] GG {"team":"%s","pid":%s,"time":%s}', teamName(GetTeam()), num(pid), num(safe(DotaTime))))
	end
	local unit = safe(GetTeamMember, 2) or safe(GetTeamMember, 1)
	if unit ~= nil and safe(function() return unit:IsBot() end) then
		safe(function() unit:ActionImmediate_Chat(mine and "gg" or "gg wp", true) end)
	end
end

function R.Think()
	local team = teamName(GetTeam())
	if not loaded then
		loaded = true
		safe(InstallChatCallback, onChat)
		local lineup, lineupId = "none", "none"
		local ok, c = pcall(require, "game/Customize/general")
		if ok and type(c) == "table" then
			local names = (GetTeam() == TEAM_RADIANT) and c.Radiant_Names or c.Dire_Names
			if type(names) == "table" then lineup = table.concat(names, "|") end
			if type(c.KuroLineupId) == "string" then lineupId = c.KuroLineupId end
		end
		print(string.format('[KUROLADDER] LOADED {"v":"%s","team":"%s","mode":%s,"lineup_id":"%s","lineup":"%s","http":"%s","http_vm":"%s","http_remote":"%s"}',
			VERSION, team, num(safe(GetGameMode)), lineupId, lineup,
			type(CreateHTTPRequest), type(CreateHTTPRequestScriptVM), type(CreateRemoteHTTPRequest)))
	end
	if ended then return end
	-- The base script installs its own chat callbacks (hero selection; later one bot's "reply to the person"), and the
	-- engine keeps one: ours was replaced, so gg and orders were never heard (T1, 13 Dec). On the person's team, once
	-- the game is on, ours is put back every few seconds.
	do
		local t0 = safe(DotaTime) or -1
		if t0 >= 0 and (chatAt == nil or t0 - chatAt >= 3 or t0 < chatAt) then
			chatAt = t0
			local human = false
			for i = 1, 5 do
				local m = safe(GetTeamMember, i)
				if m ~= nil and safe(function() return m:IsBot() end) == false then human = true end
			end
			if human then safe(InstallChatCallback, onChat) end
		end
	end
	local t = safe(DotaTime) or 0
	local state = safe(GetGameState)
	local anc = safe(GetAncient, GetTeam())
	local hp = nil
	if anc ~= nil then hp = safe(function() return anc:GetHealth() end) end
	local finished = (state == GAME_STATE_POST_GAME) or (hp ~= nil and hp <= 0 and t > 60)
	if finished then
		ended = true
		local lost = (hp ~= nil and hp <= 0)
		print(string.format('[KUROLADDER] END {"team":"%s","time":%s,"ancient_hp":%s,"state":%s,"lost":%s,"players":%s}',
			team, num(t), num(hp), num(state), tostring(lost), playersLine()))
		return
	end
	if t - lastBeat >= 60 then
		lastBeat = t
		print(string.format('[KUROLADDER] BEAT {"team":"%s","time":%s,"state":%s,"ancient_hp":%s,"players":%s}',
			team, num(t), num(state), num(hp), playersLine()))
	end
end

return R
