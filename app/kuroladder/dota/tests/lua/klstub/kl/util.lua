-- Test stand-in for the core's kl/util.lua (used only when the engine tree does not have the real one yet). Same
-- functions and meanings as INTERFACES.md section 0 / the core's util; knobs come from game/Customize/general.
local U = {}
local C = nil
do
	local ok, c = pcall(require, "game/Customize/general")
	if ok and type(c) == "table" then C = c end
end
U.Customize = C
local sqrt, cos, log = math.sqrt, math.cos, math.log
local PI = 3.14159265358979
function U.knob(name, default)
	local k = C and C.KuroKnobs
	if type(k) == "table" then
		local v = tonumber(k[name])
		if v ~= nil then return v end
	end
	return default
end
function U.clamp(v, a, b) if v < a then return a end if v > b then return b end return v end
function U.lerp(a, b, f) return a + (b - a) * f end
function U.sigmoid(x) return 1 / (1 + math.exp(-x)) end
function U.valid(u) return u ~= nil and not u:IsNull() and u:IsAlive() end
function U.seen(u) return u ~= nil and not u:IsNull() and u:IsAlive() and u:CanBeSeen() end
function U.dist(a, b) local dx, dy = a.x - b.x, a.y - b.y return sqrt(dx * dx + dy * dy) end
function U.dist2(a, b) local dx, dy = a.x - b.x, a.y - b.y return dx * dx + dy * dy end
function U.vec(x, y) return Vector(x, y, 0) end
function U.toward(a, b, d)
	local dx, dy = b.x - a.x, b.y - a.y
	local l = sqrt(dx * dx + dy * dy)
	if l < 0.001 then return Vector(a.x, a.y, 0) end
	return Vector(a.x + dx / l * d, a.y + dy / l * d, 0)
end
function U.away(a, from, d) return U.toward(a, from, -d) end
function U.angleTo(unit, loc)
	local p = unit:GetLocation()
	local dx, dy = loc.x - p.x, loc.y - p.y
	if dx * dx + dy * dy < 1 then return 0 end
	local want = math.atan2(dy, dx) * 180 / PI
	local d = math.abs((want - unit:GetFacing()) % 360)
	if d > 180 then d = 360 - d end
	return d
end
function U.mem(bot)
	local m = bot.klMem
	if m == nil then m = { every = {} } bot.klMem = m end
	return m
end
function U.every(mem, key, seconds)
	local t = GameTime()
	local e = mem.every
	local last = e[key]
	if last ~= nil and t - last < seconds and t >= last then return false end
	e[key] = t
	return true
end
local function hash(str)
	local h = 5381
	for i = 1, #str do h = (h * 33 + str:byte(i)) % 2147483647 end
	return h
end
U.hash = hash
function U.rng(bot)
	local r = bot.klRng
	if r == nil then
		local id = (C and tostring(C.KuroLineupId)) or "kl"
		r = { s = hash(id .. ":" .. tostring(bot:GetPlayerID()) .. ":" .. bot:GetUnitName()) % 2147483646 + 1 }
		bot.klRng = r
	end
	return r
end
function U.rand(bot)
	local r = U.rng(bot)
	r.s = (r.s * 16807) % 2147483647
	return (r.s - 1) / 2147483646
end
function U.gauss(bot)
	local a, b = U.rand(bot), U.rand(bot)
	if a < 1e-9 then a = 1e-9 end
	return sqrt(-2 * log(a)) * cos(2 * PI * b)
end
U.PING = {}
function U.note(bot, text, kind, value)
	if U.knob("trace", 0) == 1 then pcall(bot.ActionImmediate_Chat, bot, text, true) end
end
function U.short(name) return (string.gsub(name or "", "^npc_dota_hero_", "")) end
return U
