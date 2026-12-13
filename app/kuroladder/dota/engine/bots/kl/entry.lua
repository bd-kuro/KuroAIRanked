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
local Minion = nil
local function minion()
	if Minion == nil then Minion = require(GetScriptDirectory() .. "/kl/minion/init") end
	return Minion
end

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
	-- a hero-like unit of an engine bot (Spirit Bear, Tempest Double, Meepo clone): the minion layer plays it under
	-- full takeover (kl/minion/sub.lua); never the full loop (no role, no shop, no skill points of its own)
	local okS, kind, owner = pcall(function()
		if U.knob("kl_takeover", 1) ~= 1 or U.knob("kl_minion", 1) ~= 1 then return nil end
		return minion().SubOf(bot)
	end)
	if okS and kind ~= nil and owner ~= nil then
		local on = M.Active(owner) == true
		bot.klSub = on and kind or nil
		if on then bot.klActive = true bot.klErrors = 0 return true end
		if GameTime() > 5 then bot.klActive = false end
		return false
	end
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
			if not Heroes.Has(bot:GetUnitName()) then
				local _, _, why = Heroes.Load(bot:GetUnitName())
				bot.klNoModule = why or "none"
				return
			end
		end
		if not load() then return end
		a = true
	end)
	if not ok then a = false bot.klActiveError = tostring(err) end
	if not a and brainErr ~= nil then bot.klActiveError = brainErr end
	bot.klActive = a
	if a then bot.klErrors = 0 end
	return a
end

-- An engine error: traced with where it came from, that frame goes to the old base. kl_max_errors (5) within a
-- minute rest the engine for that bot for kl_error_rest (60) seconds; then it tries again. (E1: counting for the
-- whole game put three bots on the old base for 70 minutes after one early bug.)
local function fail(bot, where, err)
	local t = GameTime()
	bot.klErrors = (bot.klErrors or 0) + 1
	bot.klLastError = where .. ": " .. tostring(err)
	local m = U.mem(bot)
	m.failFrame = t
	local times = m.errTimes or {}
	m.errTimes = times
	times[#times + 1] = t
	while #times > 0 and (t - times[1] > 60 or t < times[1]) do table.remove(times, 1) end
	local text = tostring(err)
	-- the innermost engine frames: "file:line < file:line"
	local chain = {}
	for file, line in text:gmatch("kl[/\\]([%w_/\\]+%.lua):(%d+)") do
		if #chain < 4 then chain[#chain + 1] = file:gsub("[/\\]", "/") .. ":" .. line end
	end
	if bot.klErrors <= 12 or bot.klErrors % 50 == 0 then
		local first = text:match("^[^\n]*") or text
		U.note(bot, "KLE " .. where .. " " .. string.sub(first, -60) .. " @ " .. table.concat(chain, " < "))
	end
	if #times >= U.knob("kl_max_errors", 5) then
		m.restUntil = t + U.knob("kl_error_rest", 60)
		m.errTimes = {}
		U.note(bot, "KLE resting the engine for this bot")
	end
end
local function resting(bot)
	local m = U.mem(bot)
	if m.restUntil == nil then return false end
	local t = GameTime()
	if t < m.restUntil and t > m.restUntil - 600 then return true end
	m.restUntil = nil
	return false
end
M.Resting = resting
-- the error with the engine frames it came through, innermost first (built by hand: Dota's traceback text was
-- showing one frame only)
local function trace(err)
	local out = tostring(err)
	if debug and debug.getinfo then
		for level = 2, 14 do
			local i = debug.getinfo(level, "Sl")
			if i == nil then break end
			local src = tostring(i.short_src or "")
			if src:find("kl[/\\]") and (i.currentline or 0) > 0 then out = out .. "\n" .. src .. ":" .. i.currentline end
		end
	end
	return out
end
M.Fail = fail

-- GetDesire of a wrapped mode file. kind: "laning" "attack" "retreat" "farm" "push_top" ... d0, t0: the file's own
-- GetDesire and Think (either may be nil).
function M.ModeDesire(kind, bot, d0, t0)
	if bot.klSub ~= nil then return 0 end                -- a hero-like unit: only its Think (the minion layer) plays it
	if not bot.klActive then
		if d0 ~= nil then return d0() end
		return 0
	end
	local m = U.mem(bot)
	local base = m.base
	if base == nil then base = {} m.base = base end
	if base[kind] == nil then base[kind] = { desire = d0, think = t0 } end
	if m.failFrame == GameTime() or resting(bot) then
		if d0 ~= nil then return d0() end
		return 0
	end
	local ok, want = xpcall(function() return Brain.Decide(bot) end, trace)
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
	if bot.klSub ~= nil then return end
	if not bot.klActive or U.mem(bot).failFrame == GameTime() or resting(bot) then
		if t0 ~= nil then return t0() end
		return
	end
	local ok, err = xpcall(function() return Brain.Act(bot) end, trace)
	if not ok then
		fail(bot, "act", err)
		if t0 ~= nil then return t0() end
	end
end

-- From AbilityUsageThink, which Dota calls every frame whatever mode won: if the engine's mode did not get to
-- think (a Valve mode without a script file took the frame), the engine acts from here.
function M.AbilityThink(bot)
	if bot.klSub ~= nil then return true end
	if not bot.klActive or resting(bot) then return false end
	local m = U.mem(bot)
	local t = GameTime()
	if U.nilNew ~= nil then
		U.note(bot, "KLN nil place at " .. U.nilNew)
		U.nilNew = nil
	end
	if bot:IsAlive() and m.actAt ~= nil and t - m.actAt > U.knob("kl_watchdog", 0.4) then
		m.watchdog = (m.watchdog or 0) + 1
		local ok, err = pcall(Brain.Act, bot)
		if not ok then fail(bot, "watchdog", err) end
	end
	return true
end
-- ------------------------------------------------------------------------------------------ full takeover
-- Knob kl_takeover (default 1): an engine bot is run from bot_generic.lua's Think alone. Valve's modes and the old
-- base decide nothing for it: the engine moves, fights, casts, levels up, buys and uses the courier itself, and an
-- engine error falls back to kl/own/safe.lua (walk to the tower, or attack-move to the lane), never to the old base.
function M.Takeover(bot)
	return M.Active(bot) and U.knob("kl_takeover", 1) == 1
end
local Own = nil
local function own()
	if Own == nil then
		Own = { Skills = require(GetScriptDirectory() .. "/kl/own/skills"), Shop = require(GetScriptDirectory() .. "/kl/own/shop"),
			Safe = require(GetScriptDirectory() .. "/kl/own/safe"), Inv = require(GetScriptDirectory() .. "/kl/own/inv"),
			Glyph = require(GetScriptDirectory() .. "/kl/own/glyph") }
	end
	return Own
end
-- The bot's own upkeep under takeover: skill points, the shop and courier, the inventory, and (once per team tick)
-- the glyph and the scan. Runs whatever the engine's loop did this frame, also while the engine rests after
-- errors: a bot in the fail-safe still levels up and buys.
local function ownCtx(bot)
	local okC, ctx = pcall(Brain.Context, bot)
	if okC and type(ctx) == "table" then return ctx end
	-- the context itself is what fails: the least the skill and shop code read
	local m = U.mem(bot)
	local Rating = require(GetScriptDirectory() .. "/kl/rating")
	local Stats = require(GetScriptDirectory() .. "/kl/stats")
	local hp, maxHp = bot:GetHealth(), math.max(1, bot:GetMaxHealth())
	local mana, maxMana = bot:GetMana(), math.max(1, bot:GetMaxMana())
	local pos = U.position(bot) or 1
	local okR, Roles = pcall(require, GetScriptDirectory() .. "/kl/roles/init")
	local okT, Team = pcall(require, GetScriptDirectory() .. "/kl/team/init")
	return { bot = bot, mem = m, P = Rating.Profile(bot), name = bot:GetUnitName(), short = U.short(bot:GetUnitName()), pid = bot:GetPlayerID(),
		team = bot:GetTeam(), pos = pos, t = DotaTime(), stats = Stats.Get(bot), foes = {}, allies = {}, creeps = { enemy = {}, ally = {}, neutral = {} },
		role = okR and Roles.Load and Roles.Load(pos) or nil, teamMod = okT and Team or nil,
		me = { loc = bot:GetLocation(), hp = hp, maxHp = maxHp, hpPct = hp / maxHp, mana = mana, maxMana = maxMana, manaPct = mana / maxMana,
			lastHitByHero = bot:TimeSinceDamagedByAnyHero() }, sit = "idle", W = { allies = {} } }
end
local function upkeep(bot, O)
	local ok, err = xpcall(function()
		local ctx = ownCtx(bot)
		O.Skills.Think(ctx)
		O.Shop.Think(ctx)
		O.Inv.Think(ctx)
		if bot:IsAlive() then O.Glyph.Think(ctx) end
	end, trace)
	if not ok then fail(bot, "own", err) end
end
M.Upkeep = upkeep
function M.TakeoverThink(bot)
	if not bot.klActive then return end
	local O = own()
	if bot.klSub ~= nil then
		-- a hero-like unit (bear, double, clone): the minion layer, its fail-safe the native one
		local okS, errS = xpcall(function() return minion().SubThink(bot) end, trace)
		if not okS then
			fail(bot, "sub", errS)
			O.Safe.Think(bot)
		end
		return
	end
	if resting(bot) then
		local m = U.mem(bot)
		if m.safeNoted ~= m.restUntil then
			m.safeNoted = m.restUntil
			U.note(bot, string.format("KLF fail-safe for %.0f s: %s", (m.restUntil or 0) - GameTime(), string.sub(tostring(bot.klLastError or "?"), -50)))
		end
		O.Safe.Think(bot)
		upkeep(bot, O)
		return
	end
	local ok, err = xpcall(function()
		if not bot:IsAlive() then
			Brain.Decide(bot)                              -- (keeps the clock of time spent dead)
			M.Buyback(bot)
		else
			Brain.Decide(bot)
			Brain.Act(bot)
		end
		if U.nilNew ~= nil then
			U.note(bot, "KLN nil place at " .. U.nilNew)
			U.nilNew = nil
		end
	end, trace)
	if not ok then
		fail(bot, "think", err)
		O.Safe.Think(bot)
	end
	upkeep(bot, O)
end
-- Illusions and summons of a takeover bot: the minion layer (kl/minion/init.lua; knob kl_minion 0 = off). If it
-- raises, the unit hits what the hero is hitting, else stays with it (the v1 behaviour); the error is traced (KLE
-- minion) and counted apart, so a unit's bug never rests the hero's own engine.
local function minionBasic(bot, unit)
	local t = GameTime()
	if unit.klMinionAt ~= nil and t - unit.klMinionAt < 0.4 and t >= unit.klMinionAt then return end
	unit.klMinionAt = t
	local target = bot:GetAttackTarget()
	if target ~= nil and not target:IsNull() and target:IsAlive() and target:CanBeSeen() then
		unit:Action_AttackUnit(target, false)
		return
	end
	local hl, ul = bot:GetLocation(), unit:GetLocation()
	if hl ~= nil and ul ~= nil and U.dist(hl, ul) > 350 then unit:Action_MoveToLocation(hl) end
end
function M.MinionThink(bot, unit)
	if unit == nil or unit:IsNull() or not unit:IsAlive() then return end
	if U.knob("kl_minion", 1) == 1 and not resting(bot) then
		local ok, err = xpcall(function() return minion().Think(bot, unit) end, trace)
		if ok then return end
		-- counted apart from the hero's own errors (a unit's bug never rests the hero's engine); traced like them
		bot.klMinionErrors = (bot.klMinionErrors or 0) + 1
		if bot.klMinionErrors <= 6 or bot.klMinionErrors % 100 == 0 then
			local text = tostring(err)
			local chain = {}
			for file, line in text:gmatch("kl[/\\]([%w_/\\]+%.lua):(%d+)") do
				if #chain < 4 then chain[#chain + 1] = file:gsub("[/\\]", "/") .. ":" .. line end
			end
			U.note(bot, "KLE minion " .. string.sub(text:match("^[^\n]*") or text, -60) .. " @ " .. table.concat(chain, " < "))
		end
	end
	pcall(minionBasic, bot, unit)
end
-- Is the old base's purchase / level-up / courier / item code switched off for this bot?
function M.OwnsAll(bot)
	return bot.klActive == true and U.knob("kl_takeover", 1) == 1
end

-- From BuybackUsageThink: the team brain decides buybacks for an engine bot. Returns true when the engine has
-- answered (bought back or decided not to); false = let the old base's rule run.
function M.Buyback(bot)
	if not bot.klActive or resting(bot) then return false end
	if bot:IsAlive() then return true end
	local ok, res = pcall(function()
		local Team = require(GetScriptDirectory() .. "/kl/team/init")
		if type(Team.Buyback) ~= "function" then return nil end
		local want = Team.Buyback(bot)
		if want == true and bot:HasBuyback() then
			bot:ActionImmediate_Buyback()
			U.note(bot, "KLB buyback")
		end
		return true
	end)
	return ok and res == true
end
-- May the old base use items this frame? Not while the bot is inside a swing, a cast or a combo.
function M.ItemsFree(bot)
	if M.OwnsAll(bot) then return false end
	if not bot.klActive or resting(bot) then return true end
	local ok, busy = pcall(Brain.Busy, bot)
	return not (ok and busy)
end
-- Is this item's active the engine's for this bot right now? (The old base's rule for it is then skipped.)
function M.OwnsItem(bot, name)
	if not bot.klActive or Items == nil or resting(bot) then return false end
	if Items.OWNED[name] then return true end
	if name == "item_tpscroll" or name == "item_travel_boots" or name == "item_travel_boots_2" then
		local it = U.mem(bot).intent
		return it ~= nil and it.kind ~= "base"
	end
	return false
end

return M
