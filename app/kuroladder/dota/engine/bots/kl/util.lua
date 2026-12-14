-- KuroLadder engine: shared helpers (knobs, maths, geometry, timers, trace). No game decisions live here.
local U = {}

local C = nil
do
	local ok, c = pcall(require, "game/Customize/general")
	if ok and type(c) == "table" then C = c end
end
U.Customize = C

local floor, sqrt, max, min, abs, log, cos, sin, exp = math.floor, math.sqrt, math.max, math.min, math.abs, math.log, math.cos, math.sin, math.exp
local PI = 3.14159265358979

function U.knob(name, default)
	local k = C and C.KuroKnobs
	if type(k) == "table" then
		local v = tonumber(k[name])
		if v ~= nil then return v end
	end
	return default
end

U.nilSites, U.nilCount = {}, 0
function U.clamp(v, a, b) if v < a then return a end if v > b then return b end return v end
function U.lerp(a, b, f) return a + (b - a) * f end
function U.sigmoid(x) return 1 / (1 + exp(-x)) end

-- ---------------------------------------------------------------------------------------- units and geometry
-- A unit the bot may use: there, alive, in sight, and with a place. (E2: a creep handle that was alive and not null
-- answered GetLocation() with nil on some frames; such a handle is treated as gone.)
function U.seen(u)
	if u == nil then return false end
	-- something that is not a unit handle at all (E2: a record table reached here): written down once per call
	-- site for the trace, and "not there"
	if type(u) == "table" and (rawget(u, "enemy") == true or rawget(u, "ally") == true) then U.oddUnit(u) return false end
	local isNull = u.IsNull
	if type(isNull) ~= "function" then U.oddUnit(u) return false end
	return not isNull(u) and u:IsAlive() and u:CanBeSeen() and u:GetLocation() ~= nil
end
function U.oddUnit(u)
	U.nilCount = U.nilCount + 1
	local i = debug and debug.getinfo and debug.getinfo(3, "Sl")
	if i ~= nil then
		local key = "notunit " .. tostring(i.short_src):gsub("^.*[/\\]", "") .. ":" .. tostring(i.currentline)
		if U.nilSites[key] == nil then U.nilSites[key] = 0 U.nilNew = key end
		U.nilSites[key] = U.nilSites[key] + 1
	end
end
U.valid = U.seen
-- A missing place is "very far", never an error (E1: a nil reached here from a cached record and took three bots
-- off the engine). The first time each call site passes a nil it is written down for the trace (U.nilSites).
local function nilDist()
	U.nilCount = U.nilCount + 1
	local i = debug and debug.getinfo and debug.getinfo(3, "Sl")
	if i ~= nil then
		local key = tostring(i.short_src):gsub("^.*[/\\]", "") .. ":" .. tostring(i.currentline)
		if U.nilSites[key] == nil then U.nilSites[key] = 0 U.nilNew = key end
		U.nilSites[key] = U.nilSites[key] + 1
	end
	return 1e9
end
function U.dist(a, b)
	if a == nil or b == nil then local far = nilDist() return far end
	local dx, dy = a.x - b.x, a.y - b.y
	return sqrt(dx * dx + dy * dy)
end
function U.dist2(a, b)
	if a == nil or b == nil then local far = nilDist() return far end
	local dx, dy = a.x - b.x, a.y - b.y
	return dx * dx + dy * dy
end
function U.vec(x, y) return Vector(x, y, 0) end
-- the point `d` units from a toward b (past b when d is larger than the gap)
function U.toward(a, b, d)
	if a == nil or b == nil then nilDist() return a or b end
	local dx, dy = b.x - a.x, b.y - a.y
	local l = sqrt(dx * dx + dy * dy)
	if l < 0.001 then return Vector(a.x, a.y, 0) end
	return Vector(a.x + dx / l * d, a.y + dy / l * d, 0)
end
function U.away(a, from, d) return U.toward(a, from, -d) end
function U.dir(a, b)
	if a == nil or b == nil then nilDist() return 0, 0, 0 end
	local dx, dy = b.x - a.x, b.y - a.y
	local l = sqrt(dx * dx + dy * dy)
	if l < 0.001 then return 0, 0, 0 end
	return dx / l, dy / l, l
end
-- degrees between the unit's facing and the direction to loc (0 = facing it)
function U.angleTo(unit, loc)
	local p = unit:GetLocation()
	local dx, dy = loc.x - p.x, loc.y - p.y
	if dx * dx + dy * dy < 1 then return 0 end
	local want = math.atan2(dy, dx) * 180 / PI
	local d = abs((want - unit:GetFacing()) % 360)
	if d > 180 then d = 360 - d end
	return d
end
-- seconds to turn to face loc (Dota: 0.03 s per `turn rate` radians)
function U.turnTime(unit, loc, turnRate)
	local deg = U.angleTo(unit, loc)
	if deg <= 11.5 then return 0 end                -- the game lets an order start within 11.5 degrees
	return 0.03 * ((deg - 11.5) * PI / 180) / (turnRate or 0.6)
end
function U.hull(u)
	local ok, r = pcall(u.GetBoundingRadius, u)
	if ok and type(r) == "number" and r > 0 then return r end
	return 24
end
-- edge to edge: how far apart the two hulls are (what the game compares with attack and cast range)
function U.gap(a, b)
	return U.dist(a:GetLocation(), b:GetLocation()) - U.hull(a) - U.hull(b)
end
-- attack reach from centre to centre
function U.reach(a, b)
	return a:GetAttackRange() + U.hull(a) + U.hull(b)
end
function U.inReach(a, b, pad)
	return U.dist(a:GetLocation(), b:GetLocation()) <= U.reach(a, b) + (pad or 0)
end

-- ---------------------------------------------------------------------------------------- per-bot memory and timers
function U.mem(bot)
	local m = bot.klMem
	if m == nil then m = { every = {} } bot.klMem = m end
	return m
end
-- true at most once per `seconds` for this key (first call is true)
function U.every(mem, key, seconds)
	local t = GameTime()
	local e = mem.every
	local last = e[key]
	if last ~= nil and t - last < seconds and t >= last then return false end
	e[key] = t
	return true
end

-- ---------------------------------------------------------------------------------------- deterministic randomness
-- One generator per bot, seeded from the lineup id, player id and hero: the same game replays the same way, and
-- nothing here touches Dota's own RandomFloat stream (which the old base uses).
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
function U.rand(bot)                               -- 0..1 (Park-Miller, exact in doubles)
	local r = U.rng(bot)
	r.s = (r.s * 16807) % 2147483647
	return (r.s - 1) / 2147483646
end
function U.gauss(bot)                              -- N(0,1), Box-Muller
	local a, b = U.rand(bot), U.rand(bot)
	if a < 1e-9 then a = 1e-9 end
	return sqrt(-2 * log(a)) * cos(2 * PI * b)
end

-- ---------------------------------------------------------------------------------------- trace (kuro/skill.lua style)
local KS = nil
local function skill()
	if KS == nil then
		local ok, m = pcall(require, GetScriptDirectory() .. "/kuro/skill")
		KS = (ok and type(m) == "table") and m or false
	end
	return KS
end
U.skill = skill
U.PING = { lh_seen = 16, lh_tried = 17, lh_miss = 18, deny_chances = 19, denies = 20, fights_joined = 21, fights_won = 22, intent = 23, engine_error = 24 }
-- An engine event as a map ping a replay keeps (knob trace_ping = 1). Kinds 16..24 use the columns of kuro/skill's
-- kinds 1..9, half a row higher (tools/replay_trace.py ENGINE_KINDS), and go through the same one-ping-a-second queue.
function U.code(bot, kind, value)
	if U.knob("trace_ping", 0) ~= 1 or kind == nil then return end
	local v = math.max(0, math.min(599, math.floor((tonumber(value) or 0) + 0.5)))
	local q = bot.kuroPingQ
	if q == nil then q = {} bot.kuroPingQ = q end
	if #q >= 60 then table.remove(q, 1) end
	q[#q + 1] = { -8200 + 50 * (kind - 15), -8200 + 25 * v + 12, false }
	local S = skill()
	if S and S.FlushPings then S.FlushPings(bot) end
end
function U.note(bot, text, kind, value)
	if U.knob("trace", 0) == 1 then pcall(bot.ActionImmediate_Chat, bot, text, true) end
	U.code(bot, kind, value)
end

-- Is x one of the engine's hero records (an enemy view record or an ally record) rather than a unit handle?
function U.isRec(x)
	return type(x) == "table" and (rawget(x, "enemy") == true or rawget(x, "ally") == true)
end

-- The position (1..5) a unit of our team plays: kuro/skill's Position (the lobby's role assignment), else the
-- handle's own assignedRole, else nil. (L4: reading only assignedRole off a team-mate's handle gave nil in the real
-- game, so supports never knew who their core was and farmed the lane.)
function U.position(unit)
	if unit == nil then return nil end
	local S = skill()
	if S and S.Position then
		local ok, p = pcall(S.Position, unit)
		if ok and type(p) == "number" then return p end
	end
	local r = tonumber(unit.assignedRole)
	if r ~= nil and r >= 1 and r <= 5 then return math.floor(r) end
	return nil
end

-- Roshan's pit at game time t (DotaTime). One rule for every layer (review 15: the team state and the vision layer
-- both had it the wrong way round, and every Roshan call of F19a went to the empty pit). As the F19a replay shows
-- and Liquipedia states: by day the Dire-side pit (top left, north-west), at night the Radiant-side one (bottom right,
-- south-east); he first moves at 15:00 and before that stays in the top-left pit. Day and night run five minutes
-- each from 0:00 (day), so from 15:00 he is bottom right while t % 600 >= 300. (Only the natural cycle moves him.)
local PIT_TL, PIT_BR = nil, nil
function U.RoshPit(t)
	if PIT_TL == nil then PIT_TL, PIT_BR = Vector(-2984, 2349, 1092), Vector(2980, -2816, 1107) end
	t = t or DotaTime()
	if t < U.knob("kl_rosh_first_move", 900) then return PIT_TL end
	if t % 600 >= 300 then return PIT_BR end
	return PIT_TL
end

function U.short(name) return (string.gsub(name or "", "^npc_dota_hero_", "")) end

return U
