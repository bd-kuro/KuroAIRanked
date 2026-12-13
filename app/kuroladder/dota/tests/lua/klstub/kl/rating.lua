-- Test stand-in for the core's kl/rating.lua helpers the roles use (Noise, Roll, Reacted, Lapsed, Profile).
local U = require(GetScriptDirectory() .. "/kl/util")
local M = {}
local function perfect() return U.knob("kl_perfect", 0) == 1 end
M.IsPerfect = perfect
function M.Profile(bot) return bot.klProfile or { s = 0.5, react = 0.3 } end
function M.Noise(bot, key, hold)
	if perfect() then return 0 end
	local m = U.mem(bot)
	m.noise = m.noise or {}
	local e = m.noise[key]
	local t = GameTime()
	if e == nil or t >= e[2] or t < e[3] then
		e = { U.gauss(bot), t + (hold or 1), t }
		m.noise[key] = e
	end
	return e[1]
end
function M.Roll(bot, key, p, hold)
	if p <= 0 then return false end
	if p >= 1 then return true end
	local m = U.mem(bot)
	m.roll = m.roll or {}
	local e = m.roll[key]
	local t = GameTime()
	if e == nil or t >= e[2] or t < e[3] then
		e = { U.rand(bot) < p, t + (hold or 1), t }
		m.roll[key] = e
	end
	return e[1]
end
function M.Reacted(bot, key, since) return true end
function M.Lapsed(bot) return false end
return M
