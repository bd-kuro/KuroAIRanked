-- Small world for testing the engine's role brains (bots/kl/roles) one decision at a time: the API functions the
-- roles call, a clock, units and items, and a ctx builder that matches INTERFACES.md section 2. Core modules come
-- from the engine tree when they exist there, else from the core's worktree (KL_CORE, optional), else from the
-- stand-ins in tests/lua/klstub. Nothing here simulates a game: each test sets the scene and asks one question.
local H = {}
local sqrt = math.sqrt

H.time = 0
H.knobs = {}
H.customize = { KuroKnobs = H.knobs, KuroLineupId = "T" }
H.lists = {}
H.stock = {}
H.front = {}
H.visible = {}           -- { {loc, r} } places our team sees; or H.allVisible = true
H.allVisible = false
H.roshKill = 0
H.camps = {}
H.team = 2

-- ---------------------------------------------------------------------------------------------- vectors
local VecMT = {}
VecMT.__index = VecMT
function Vector(x, y, z) return setmetatable({ x = x or 0, y = y or 0, z = z or 0 }, VecMT) end
function VecMT.Length2D(v) return sqrt(v.x * v.x + v.y * v.y) end
VecMT.__add = function(a, b) return Vector(a.x + b.x, a.y + b.y, a.z + b.z) end
VecMT.__sub = function(a, b) return Vector(a.x - b.x, a.y - b.y, a.z - b.z) end
local function dist(a, b) return sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2) end
H.dist = dist

-- ---------------------------------------------------------------------------------------------- constants
TEAM_RADIANT, TEAM_DIRE = 2, 3
LANE_TOP, LANE_MID, LANE_BOT = 1, 2, 3
UNIT_LIST_ALL, UNIT_LIST_ALLIED_WARDS, UNIT_LIST_ENEMY_WARDS, UNIT_LIST_NEUTRAL_CREEPS = 0, 3, 9, 10
BOT_MODE_NONE, BOT_MODE_LANING, BOT_MODE_ATTACK, BOT_MODE_ROAM, BOT_MODE_RETREAT = 0, 1, 2, 3, 4
BOT_MODE_RUNE, BOT_MODE_FARM, BOT_MODE_WARD, BOT_MODE_DEFEND_ALLY, BOT_MODE_ROSHAN = 11, 12, 15, 17, 18

-- ---------------------------------------------------------------------------------------------- the map
-- Lane paths (a = 0 at the Radiant end); approximate 7.4x shapes, enough for distances.
H.LANES = {
	[1] = { Vector(-6600, -4200), Vector(-6300, 5900), Vector(4200, 6200) },
	[2] = { Vector(-4500, -4100), Vector(4200, 3700) },
	[3] = { Vector(-4200, -6600), Vector(6200, -6300), Vector(6400, 4100) },
}
local function along(pts, a)
	local total = 0
	local seg = {}
	for i = 1, #pts - 1 do seg[i] = dist(pts[i], pts[i + 1]) total = total + seg[i] end
	local want = a * total
	for i = 1, #pts - 1 do
		if want <= seg[i] or i == #pts - 1 then
			local f = math.min(1, want / seg[i])
			return Vector(pts[i].x + (pts[i + 1].x - pts[i].x) * f, pts[i].y + (pts[i + 1].y - pts[i].y) * f, 0)
		end
		want = want - seg[i]
	end
end
function GetLocationAlongLane(lane, a) return along(H.LANES[lane], a) end
function GetLaneFrontAmount(team, lane, ignore) return (H.front[team] and H.front[team][lane]) or 0.5 end
function GetLaneFrontLocation(team, lane, delta)
	local a = GetLaneFrontAmount(team, lane)
	if team == TEAM_DIRE then a = 1 - a end
	return GetLocationAlongLane(lane, a)
end
H.ANCIENT = { [2] = Vector(-6700, -6200, 0), [3] = Vector(6600, 6000, 0) }
function DotaTime() return H.time end
function GameTime() return H.time + 1000 end           -- a different origin, as in the game
function GetScriptDirectory() return "bots" end
function GetTeam() return H.team end
function GetOpposingTeam() return H.team == 2 and 3 or 2 end
function GetNeutralSpawners() return H.camps end
function GetItemStockCount(name) return H.stock[name] or 0 end
function GetRoshanKillTime() return H.roshKill end
function GetUnitList(kind) return H.lists[kind] or {} end
function IsLocationVisible(loc)
	if H.allVisible then return true end
	for _, v in ipairs(H.visible) do if dist(v[1], loc) <= v[2] then return true end end
	return false
end

-- ---------------------------------------------------------------------------------------------- units, items, abilities
local Unit = {}
Unit.__index = Unit
local Item = {}
Item.__index = Item
function H.item(name, o)
	o = o or {}
	return setmetatable({ name = name, castable = o.castable ~= false, charges = o.charges or 1, toggle = o.toggle or false }, Item)
end
function Item:GetName() return self.name end
function Item:IsFullyCastable() return self.castable end
function Item:GetCurrentCharges() return self.charges end
function Item:GetToggleState() return self.toggle end
function Item:IsNull() return false end

function H.unit(o)
	local u = setmetatable({ name = o.name or "npc_dota_hero_lion", team = o.team or H.team, loc = o.loc or Vector(0, 0, 0),
		hp = o.hp or 600, maxHp = o.maxHp or 600, alive = o.alive ~= false, seen = o.seen ~= false, pid = o.pid or 0,
		slots = {}, abilities = {}, facing = o.facing or 0, hitAt = o.hitAt, stunned = o.stunned, hexed = o.hexed, gone = false }, Unit)
	for slot, name in pairs(o.items or {}) do u.slots[slot] = (type(name) == "table") and name or H.item(name) end
	for i, name in ipairs(o.abilities or {}) do u.abilities[i] = (type(name) == "table") and name or H.item(name) end
	return u
end
function Unit:GetLocation() return self.loc end
function Unit:GetUnitName() return self.name end
function Unit:GetTeam() return self.team end
function Unit:GetPlayerID() return self.pid end
function Unit:IsNull() return self.gone end
function Unit:IsAlive() return self.alive end
function Unit:CanBeSeen() return self.seen end
function Unit:GetHealth() return self.hp end
function Unit:GetMaxHealth() return self.maxHp end
function Unit:GetFacing() return self.facing end
function Unit:IsStunned() return self.stunned == true end
function Unit:IsHexed() return self.hexed == true end
function Unit:IsRooted() return false end
function Unit:WasRecentlyDamagedByAnyHero(t) return self.hitAt ~= nil and H.time - self.hitAt <= (t or 1) end
function Unit:FindItemSlot(name)
	for slot = 0, 16 do local it = self.slots[slot] if it ~= nil and it.name == name then return slot end end
	return -1
end
function Unit:GetItemInSlot(slot) return self.slots[slot] end
function Unit:GetAbilityInSlot(i) return self.abilities[i + 1] end
function Unit:GetAbilityByName(name)
	for _, a in ipairs(self.abilities) do if a.name == name then return a end end
	return nil
end
function Unit:ActionImmediate_Chat(text) H.chat[#H.chat + 1] = text end
H.chat = {}

-- ---------------------------------------------------------------------------------------------- modules
-- require("bots/kl/x"): the engine tree, then KL_CORE (the core's worktree), then the stand-ins
H.paths = {}
local function exists(p) local f = io.open(p, "r") if f then f:close() return true end return false end
local function loader(name)
	if name == "game/Customize/general" then return function() return H.customize end end
	local rel = name:match("^bots/(.*)$")
	if rel == nil then return nil end
	for _, root in ipairs(H.paths) do
		local p = root .. "/" .. rel .. ".lua"
		if exists(p) then
			local f, err = loadfile(p)
			if f == nil then error(err) end
			return f
		end
	end
	return "\n\tno engine file " .. rel
end
function H.init(paths)
	H.paths = paths
	local list = package.loaders or package.searchers
	table.insert(list, 2, loader)
end
function H.req(name) return require("bots/kl/" .. name) end

-- ---------------------------------------------------------------------------------------------- ctx
-- A ctx as the brain builds it (INTERFACES section 2), from a short description. s = rating 0..1, perfect = true
-- for the engine's best (kl_perfect).
local bots = 0
function H.bot(o)
	bots = bots + 1
	o = o or {}
	o.pid = o.pid or bots
	o.name = o.name or ("npc_dota_hero_" .. (o.short or "lion"))
	return H.unit(o)
end
function H.ctx(o)
	o = o or {}
	local bot = o.bot or H.bot({ pid = o.pid, loc = o.loc, items = o.items, abilities = o.abilities, short = o.short, facing = o.facing })
	local P = { s = o.s or 1, react = o.react or 0.2, aggr = o.aggr or 0.5, bias = 0, perfect = o.perfect, memHalf = 25 }
	if o.perfect == nil and (o.s or 1) >= 1 then P.perfect = true end
	local loc = bot.loc
	local me = { loc = loc, hp = 500 * (o.hpPct or 1), maxHp = 500, hpPct = o.hpPct or 1, mana = 300, maxMana = 300,
		manaPct = o.manaPct or 1, level = o.level or 5, gold = o.gold or 600, melee = o.melee or false, range = o.range or 600,
		hull = 24, ms = o.ms or 300, ap = 0.3, aps = 1.6, lastHitByHero = o.lastHitByHero or 99 }
	local ctx = { bot = bot, t = H.time, team = o.team or H.team, pid = bot.pid, name = bot.name, short = (bot.name:gsub("npc_dota_hero_", "")),
		pos = o.pos or 5, lane = o.lane or LANE_BOT, P = P, me = me, mem = {}, allies = o.allies or {}, foes = o.foes or {},
		creeps = { enemy = {}, ally = {}, neutral = o.neutral or {} }, towers = {}, view = o.view, base = H.ANCIENT[o.team or H.team],
		W = { allies = {}, plan = o.plan } }
	for _, a in ipairs(ctx.allies) do ctx.W.allies[a.pid] = a end
	for _, a in ipairs(o.farAllies or {}) do ctx.W.allies[a.pid] = a end
	ctx.fight = { odds = o.odds or 0.5 }
	ctx.act = H.recorder(o.actReturn)
	return ctx
end
-- an ally record (section 3 "A") with its unit
function H.ally(o)
	local u = H.unit({ name = o.name or "npc_dota_hero_juggernaut", pid = o.pid, loc = o.loc, hp = (o.hpPct or 1) * 1000, maxHp = 1000,
		hitAt = o.hitAt, stunned = o.stunned, hexed = o.hexed, facing = o.facing })
	return { pid = o.pid, name = u.name, unit = u, alive = o.alive ~= false, loc = o.loc, hp = u.hp, maxHp = 1000, hpPct = o.hpPct or 1,
		level = o.level or 5, pos = o.pos, intent = o.intent }
end
-- an enemy record (section 3 "E") as this bot knows it
function H.enemy(o)
	local u = o.unit
	if u == nil and o.live ~= false then u = H.unit({ name = o.name or "npc_dota_hero_axe", team = 3, pid = o.pid, loc = o.loc }) end
	return { pid = o.pid, name = o.name or "npc_dota_hero_axe", alive = o.alive ~= false, live = o.live ~= false, unit = (o.live ~= false) and u or nil,
		loc = o.loc, melee = o.melee, at = o.at or GameTime(), lostAt = o.lostAt, kc = o.kc, items = o.items or {}, enemy = true, guessR = o.guessR, p = o.p }
end
function H.recorder(ret)
	local log = {}
	local r = { log = log }
	local function rec(op, a, b) log[#log + 1] = { op = op, a = a, b = b } return ret == nil and true or ret end
	r.move = function(loc) return rec("move", loc) end
	r.safeMove = function(loc) return rec("safeMove", loc) end
	r.attack = function(u, o) return rec("attack", u, o) end
	r.amove = function(loc) return rec("amove", loc) end
	r.cast = function(o) log[#log + 1] = { op = "cast", a = o } return "cast" end
	r.item = function(name, f) log[#log + 1] = { op = "item", a = name, b = f } return "cast" end
	r.stop = function() return rec("stop") end
	return r
end
function H.last(ctx) return ctx.act.log[#ctx.act.log] end

-- the usual camps: each team's pull camp by its safe lane, a large, a medium and an ancient camp
function H.defaultCamps()
	H.camps = {
		{ type = "small", team = 2, location = Vector(3100, -5300, 0) },
		{ type = "large", team = 2, location = Vector(-1000, -4300, 0) },
		{ type = "medium", team = 2, location = Vector(500, -3500, 0) },
		{ type = "ancient", team = 2, location = Vector(-3000, -400, 0) },
		{ type = "small", team = 3, location = Vector(-3600, 5300, 0) },
		{ type = "large", team = 3, location = Vector(1000, 4300, 0) },
		{ type = "ancient", team = 3, location = Vector(3000, 400, 0) },
	}
end
function H.reset()
	H.time = 0
	for k in pairs(H.knobs) do H.knobs[k] = nil end
	H.lists, H.stock, H.front, H.visible, H.allVisible, H.roshKill, H.chat, H.team = {}, {}, {}, {}, false, 0, {}, 2
	H.defaultCamps()
	local S = package.loaded["bots/kl/roles/support"]
	if S then S.Reset() end
end
H.defaultCamps()
return H
