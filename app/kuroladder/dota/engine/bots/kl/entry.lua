-- KuroLadder engine: the way in. Decides which bots run the engine, wraps every mode file (mode mirroring: the one
-- Valve mode that matches what the engine is doing reports a high desire, the rest 0), and falls back to the old
-- base when the engine fails: an error is counted and traced, that frame goes to the old base, and after
-- kl_max_errors the bot stays on the old base for the rest of the game.
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
local Brain, Heroes, Items, brainErr = nil, nil, nil, nil
local function load()
	if Brain == nil then
		local ok, b = pcall(require, GetScriptDirectory() .. "/kl/brain")
		if ok and type(b) == "table" then
			Brain = b
			Items = require(GetScriptDirectory() .. "/kl/mech/items")
		else
			Brain, brainErr = false, tostring(b)
		end
	end
	return Brain
end
M.VERSION = "kl-0.1"

-- "kl" or "base" for this bot from the lineup (Customize.KuroEngine), else nil.
local function listed(bot)
	local C = U.Customize
	local t = C and C.KuroEngine
	if type(t) == "string" then return t end
	if type(t) ~= "table" then return nil end
	local v = t[bot:GetUnitName()]
	if v == nil then v = t[bot:GetTeam() == TEAM_RADIANT and "radiant" or "dire"] end
	if v == nil then v = t.default end
	return v
end

-- Does this bot run the engine? Decided once, when its first file loads.
function M.Active(bot)
	if bot == nil then return false end
	local a = bot.klActive
	if a ~= nil then return a end
	a = false
	local ok, err = pcall(function()
		if not bot:IsHero() or bot:IsIllusion() then return end
		local C = U.Customize
		if C == nil or type(C.KuroSkill) ~= "table" then return end           -- no lineup skill: the old base as it is
		local knob = U.knob("engine", 1)
		if knob == 0 then return end
		local want = listed(bot)
		if want == "base" then return end
		if want ~= "kl" and knob ~= 2 then
			-- the default rule: heroes that have their own module
			if Heroes == nil then Heroes = require(GetScriptDirectory() .. "/kl/heroes/init") end
			if not Heroes.Has(bot:GetUnitName()) then return end
		end
		if not load() then return end
		a = true
	end)
	if not ok then a = false end
	bot.klActive = a
	if a then bot.klErrors = 0 end
	return a
end

local function fail(bot, where, err)
	bot.klErrors = (bot.klErrors or 0) + 1
	bot.klLastError = where .. ": " .. tostring(err)
	local m = U.mem(bot)
	m.failFrame = GameTime()
	if bot.klErrors <= 3 or bot.klErrors == U.knob("kl_max_errors", 5) then
		U.note(bot, "KLE " .. where .. " " .. string.sub(tostring(err), -70), U.PING.engine_error, bot.klErrors)
	end
	if bot.klErrors >= U.knob("kl_max_errors", 5) then bot.klActive = false end
end
M.Fail = fail

-- GetDesire of a wrapped mode file. kind: "laning" "attack" "retreat" "farm" "push_top" ... d0, t0: the file's own
-- GetDesire and Think (either may be nil).
function M.ModeDesire(kind, bot, d0, t0)
	if not bot.klActive then
		if d0 ~= nil then return d0() end
		return 0
	end
	local m = U.mem(bot)
	local base = m.base
	if base == nil then base = {} m.base = base end
	if base[kind] == nil then base[kind] = { desire = d0, think = t0 } end
	if m.failFrame == GameTime() then
		if d0 ~= nil then return d0() end
		return 0
	end
	local ok, want = pcall(Brain.Decide, bot)
	if not ok then
		fail(bot, "decide", want)
		if d0 ~= nil then return d0() end
		return 0
	end
	if want == nil then                               -- dead: nothing to mirror
		if d0 ~= nil then return d0() end
		return 0
	end
	if want == kind then return U.knob("kl_mode_desire", 0.95) end
	return 0
end

function M.ModeThink(kind, bot, t0)
	if not bot.klActive or U.mem(bot).failFrame == GameTime() then
		if t0 ~= nil then return t0() end
		return
	end
	local ok, err = pcall(Brain.Act, bot)
	if not ok then
		fail(bot, "act", err)
		if t0 ~= nil then return t0() end
	end
end

-- From AbilityUsageThink, which Dota calls every frame whatever mode won: if the engine's mode did not get to
-- think (a Valve mode without a script file took the frame), the engine acts from here.
function M.AbilityThink(bot)
	if not bot.klActive then return false end
	local m = U.mem(bot)
	local t = GameTime()
	if bot:IsAlive() and m.actAt ~= nil and t - m.actAt > U.knob("kl_watchdog", 0.4) then
		m.watchdog = (m.watchdog or 0) + 1
		local ok, err = pcall(Brain.Act, bot)
		if not ok then fail(bot, "watchdog", err) end
	end
	return true
end
-- May the old base use items this frame? Not while the bot is inside a swing, a cast or a combo.
function M.ItemsFree(bot)
	if not bot.klActive then return true end
	local ok, busy = pcall(Brain.Busy, bot)
	return not (ok and busy)
end
-- Is this item's active the engine's for this bot right now? (The old base's rule for it is then skipped.)
function M.OwnsItem(bot, name)
	if not bot.klActive or Items == nil then return false end
	if Items.OWNED[name] then return true end
	if name == "item_tpscroll" or name == "item_travel_boots" or name == "item_travel_boots_2" then
		local it = U.mem(bot).intent
		return it ~= nil and it.kind ~= "base"
	end
	return false
end

return M
