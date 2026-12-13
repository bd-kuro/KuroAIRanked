-- Test environment for the core role brains (kl/roles/cores.lua, pos1.lua, pos2.lua, pos3.lua): a small world the
-- tests set by hand (clock, lane fronts, camps, runes, unit lists, outposts), fake units with the methods the role
-- files and the core's helpers call, and a builder for the `ctx` a decision tick gets (INTERFACES.md section 2).
-- Python (test_roles_core.py) sets package.path so that `bots/kl/x` resolves to engine/bots/kl/x.lua first, then the
-- overlay (bots/kuro/...), then tests/lua/kl_stubs (fallbacks for core files not yet on the branch).
local Env = {}

-- ---------------------------------------------------------------------------------------------- vectors
local VecMT = {}
local function Vector(x, y, z) return setmetatable({ x = x or 0, y = y or 0, z = z or 0 }, VecMT) end
VecMT.__index = { Length2D = function(v) return math.sqrt(v.x * v.x + v.y * v.y) end }
VecMT.__add = function(a, b) return Vector(a.x + b.x, a.y + b.y, a.z + b.z) end
VecMT.__sub = function(a, b) return Vector(a.x - b.x, a.y - b.y, a.z - b.z) end
VecMT.__mul = function(a, b)
	if type(a) == "number" then return Vector(a * b.x, a * b.y, a * b.z) end
	return Vector(a.x * b, a.y * b, a.z * b)
end
VecMT.__eq = function(a, b) return a.x == b.x and a.y == b.y end
VecMT.__tostring = function(a) return string.format("Vector(%.0f, %.0f)", a.x, a.y) end
Vector = Vector
_G.Vector = Vector
Env.V = Vector

-- ---------------------------------------------------------------------------------------------- constants
local K = {
	TEAM_RADIANT = 2, TEAM_DIRE = 3, TEAM_NEUTRAL = 4, LANE_NONE = 0, LANE_TOP = 1, LANE_MID = 2, LANE_BOT = 3,
	RUNE_POWERUP_1 = 0, RUNE_POWERUP_2 = 1, RUNE_BOUNTY_1 = 2, RUNE_BOUNTY_2 = 3, RUNE_BOUNTY_3 = 4, RUNE_BOUNTY_4 = 5,
	RUNE_STATUS_UNKNOWN = 0, RUNE_STATUS_AVAILABLE = 1, RUNE_STATUS_MISSING = 2,
	UNIT_LIST_ALL = 0, UNIT_LIST_ALLIES = 1, UNIT_LIST_ALLIED_HEROES = 2, UNIT_LIST_ENEMIES = 6, UNIT_LIST_ENEMY_HEROES = 7,
	UNIT_LIST_ENEMY_CREEPS = 8, UNIT_LIST_NEUTRAL_CREEPS = 10, UNIT_LIST_ENEMY_BUILDINGS = 11,
	BOT_MODE_NONE = 0,
}
for k, v in pairs(K) do _G[k] = v end
Env.K = K

-- the map (the mock's: Radiant bottom-left, Dire top-right)
Env.BASE = { [2] = Vector(-5900, -5300, 0), [3] = Vector(5500, 5000, 0) }
Env.FOUNTAIN = { [2] = Vector(-7200, -6700, 0), [3] = Vector(7200, 6500, 0) }

-- ---------------------------------------------------------------------------------------------- the world the tests set
Env.T = {}
Env.notes = {}
Env.C = { KuroKnobs = {} }
package.loaded["game/Customize/general"] = Env.C
-- kuro/skill.lua stand-in: rating, persona, trace
package.loaded["bots/kuro/skill"] = {
	Skill = function(bot) return bot._skill end,
	MMR = function(bot) return bot._skill and bot._skill * 8000 or nil end,          -- rating.lua: s = MMR / 8000
	Persona = function(bot) return bot._persona end,
	Note = function(bot, text) Env.notes[#Env.notes + 1] = text end,
}

function GameTime() return Env.T.time end
function DotaTime() return Env.T.time end
function GetScriptDirectory() return "bots" end
function GetTeam() return Env.T.team end
function GetOpposingTeam() return 5 - Env.T.team end
function GetLaneFrontLocation(team, lane, delta) local f = Env.T.fronts[lane] return f and f.loc or nil end
function GetLaneFrontAmount(team, lane, ignoreTowers) local f = Env.T.fronts[lane] return f and f.amount or 0.5 end
function GetNeutralSpawners() return Env.T.camps end
function GetRuneSpawnLocation(id) return Env.T.runes[id] end
function GetRuneStatus(id) return Env.T.runeStatus[id] or K.RUNE_STATUS_UNKNOWN end
function GetItemCost(name) return Env.T.cost[name] or 0 end
function GetUnitList(kind) return Env.T.lists[kind] or {} end
function GetOutposts() return Env.T.outposts end
function GetHeroDeaths(pid) return 0 end
function IsLocationVisible(loc) return true end
function GetAncient(team) return Env.unit({ name = "npc_dota_fort", loc = Env.BASE[team], team = team }) end

-- ---------------------------------------------------------------------------------------------- fake units
local UnitM = {}
UnitM.__index = UnitM
function UnitM:IsNull() return false end
function UnitM:IsAlive() return self._alive ~= false end
function UnitM:CanBeSeen() return self._seen ~= false end
function UnitM:GetLocation() return self._loc end
function UnitM:GetHealth() return self._hp or 500 end
function UnitM:GetMaxHealth() return self._maxHp or 500 end
function UnitM:GetMana() return 300 end
function UnitM:GetMaxMana() return 400 end
function UnitM:GetUnitName() return self._name or "unit" end
function UnitM:GetPlayerID() return self._pid or -1 end
function UnitM:GetTeam() return self._team or 2 end
function UnitM:GetLevel() return self._level or 1 end
function UnitM:IsTower() return self._tower == true end
function UnitM:IsHero() return self._hero == true end
function UnitM:IsInvulnerable() return false end
function UnitM:GetAttackRange() return self._range or 150 end
function UnitM:GetBoundingRadius() return 24 end
function UnitM:GetArmor() return 3 end
function UnitM:GetMagicResist() return 0.25 end
function UnitM:GetAttackDamage() return self._dmg or 60 end
function UnitM:GetSecondsPerAttack() return 1.5 end
function UnitM:GetDeaths() return self._deaths or 0 end
function UnitM:GetLastHits() return self._lh or 0 end
function UnitM:ActionImmediate_Chat(text) Env.notes[#Env.notes + 1] = text end
function UnitM:FindItemSlot(name)
	local s = self._items and self._items[name]
	if s == nil then return -1 end
	return s
end
function UnitM:GetItemInSlot(slot)
	for name, s in pairs(self._items or {}) do
		if s == slot then
			local ready = not (self._cooling and self._cooling[name])
			return { GetName = function() return name end, IsFullyCastable = function() return ready end }
		end
	end
	return nil
end
function UnitM:HasModifier(name) return self._mods ~= nil and self._mods[name] == true end
function UnitM:GetAbilityByName(name)
	local lvl = self._abilities and self._abilities[name]
	if lvl == nil then return nil end
	return { GetLevel = function() return lvl end, GetName = function() return name end }
end

-- o: name, loc, hp, maxHp, team, pid, level, items = { name = slot }, mods = { name = true }, abilities = { name = level },
--    alive, seen, tower, hero, range, dmg, deaths, lh
function Env.unit(o)
	o = o or {}
	local u = setmetatable({}, UnitM)
	u._name, u._loc, u._hp, u._maxHp, u._team, u._pid = o.name, o.loc or Vector(0, 0, 0), o.hp, o.maxHp, o.team, o.pid
	u._level, u._items, u._mods, u._abilities = o.level, o.items or {}, o.mods or {}, o.abilities or {}
	u._alive, u._seen, u._tower, u._hero, u._range, u._dmg = o.alive, o.seen, o.tower, o.hero, o.range, o.dmg
	u._deaths, u._lh, u._cooling = o.deaths, o.lh, o.cooling
	return u
end

-- ---------------------------------------------------------------------------------------------- reset and ctx
function Env.reset(o)
	o = o or {}
	Env.T = { time = o.time or 600, team = o.team or 2, fronts = {}, camps = {}, runes = {}, runeStatus = {}, lists = {}, outposts = {}, cost = {} }
	for k in pairs(Env.C.KuroKnobs) do Env.C.KuroKnobs[k] = nil end
	for k, v in pairs(o.knobs or {}) do Env.C.KuroKnobs[k] = v end
	Env.notes = {}
	local CC = require("bots/kl/roles/cores")
	CC.ResetCamps()
	CC.ResetObjects()
	-- default lane fronts: the meeting points in the middle of each lane
	Env.T.fronts[K.LANE_TOP] = { loc = Vector(-6200, 3000, 0), amount = 0.5 }
	Env.T.fronts[K.LANE_MID] = { loc = Vector(-300, -300, 0), amount = 0.5 }
	Env.T.fronts[K.LANE_BOT] = { loc = Vector(3000, -6200, 0), amount = 0.5 }
end

local pidN = 0
-- o: pos, team, t, skill (0..1, nil = kl_perfect), persona, name, loc, hpPct, manaPct, level, ms, gold, melee, range,
--    dmg, aps, items, mods, abilities, lane, deaths, lh, cooling
function Env.ctx(o)
	o = o or {}
	local U = require("bots/kl/util")
	local Rating = require("bots/kl/rating")
	pidN = pidN + 1
	local team = o.team or Env.T.team
	local name = o.name or "npc_dota_hero_juggernaut"
	local maxHp = o.maxHp or 1200
	local bot = Env.unit({ name = name, loc = o.loc or Vector(0, 0, 0), hp = (o.hpPct or 1) * maxHp, maxHp = maxHp, team = team, pid = o.pid or pidN,
		level = o.level or 10, items = o.items, mods = o.mods, abilities = o.abilities, hero = true, range = o.range or ((o.melee == false) and 550 or 150),
		dmg = o.dmg or 70, deaths = o.deaths, lh = o.lh, cooling = o.cooling })
	bot._skill = o.skill
	bot._persona = o.persona or { aggr = 0.5, greed = 0.5, aware = 0.5, team = 0.5, form = 0 }
	if o.skill == nil then Env.C.KuroKnobs.kl_perfect = 1 else Env.C.KuroKnobs.kl_perfect = nil end
	local ctx = { bot = bot, mem = U.mem(bot), team = team, enemyTeam = 5 - team, pid = bot._pid, name = name, short = U.short(name),
		pos = o.pos or 1, t = Env.T.time, base = Env.BASE[team], enemyBase = Env.BASE[5 - team], fountain = Env.FOUNTAIN[team],
		stats = { left = 0, errors = 0 }, view = {}, allies = {}, foes = {}, creeps = { enemy = {}, ally = {}, neutral = {} }, towers = {} }
	ctx.lane = o.lane or ((ctx.pos == 1 and (team == 2 and K.LANE_BOT or K.LANE_TOP)) or (ctx.pos == 2 and K.LANE_MID) or (team == 2 and K.LANE_TOP or K.LANE_BOT))
	ctx.P = Rating.Profile(bot)
	ctx.W = { allies = {}, enemies = {}, events = {}, missing = 0 }
	ctx.me = { loc = bot._loc, hp = bot._hp, maxHp = maxHp, hpPct = o.hpPct or 1, mana = 300, maxMana = 400, manaPct = o.manaPct or 1,
		level = o.level or 10, gold = o.gold or 0, melee = o.melee ~= false, range = bot._range, hull = 24, dmg = o.dmg or 70,
		aps = o.aps or 1.2, ms = o.ms or 320, lastHitByHero = 99 }
	ctx.W.allies[ctx.pid] = { pid = ctx.pid, unit = bot, alive = true, loc = bot._loc, pos = ctx.pos, hp = bot._hp, hpPct = o.hpPct or 1, level = ctx.me.level }
	return ctx
end

-- an enemy as this bot knows it. o: pid, name, loc, live (in sight now, default true), lostAgo (s since lost),
-- level, hp, maxHp, melee, range, items = { name = true }, alive
function Env.enemy(ctx, o)
	local t = Env.T.time
	local live = o.live ~= false
	local v = { enemy = true, pid = o.pid or (100 + #ctx.foes + (function() local n = 0 for _ in pairs(ctx.view) do n = n + 1 end return n end)()),
		name = o.name or "npc_dota_hero_axe", alive = o.alive ~= false, live = live, visible = live, loc = o.loc, level = o.level or 8,
		hp = o.hp or 900, maxHp = o.maxHp or 1000, mana = 200, maxMana = 400, dmg = o.dmg or 60, aps = 1.4, armor = 3, magicRes = 0.25,
		melee = o.melee ~= false, range = o.range or 150, ms = 300, items = o.items or {}, cds = {}, castSeen = {}, at = t,
		lostAt = (not live) and (t - (o.lostAgo or 0)) or nil, forgot = false }
	if live then v.unit = Env.unit({ name = v.name, loc = o.loc, hp = v.hp, maxHp = v.maxHp, team = ctx.enemyTeam, pid = v.pid, hero = true }) end
	if not live then v.at = t - (o.lostAgo or 0) end
	ctx.view[v.pid] = v
	if v.alive and v.loc and (live or (o.lostAgo or 99) < 2) and Env.dist(v.loc, ctx.me.loc) <= 1600 then ctx.foes[#ctx.foes + 1] = v end
	return v
end

-- an ally on the blackboard. o: pid, pos, loc, hpPct, level, intent = { kind, loc, target }
function Env.ally(ctx, o)
	local pid = o.pid or (200 + #ctx.allies + 1 + (o.pos or 0) * 10)
	local u = Env.unit({ name = o.name or "npc_dota_hero_lion", loc = o.loc, hp = 600 * (o.hpPct or 1), maxHp = 600, team = ctx.team, pid = pid, hero = true, level = o.level or 8 })
	local a = { pid = pid, unit = u, alive = o.alive ~= false, loc = o.loc, pos = o.pos, hp = 600 * (o.hpPct or 1), maxHp = 600, hpPct = o.hpPct or 1,
		level = o.level or 8, intent = o.intent, name = o.name or "npc_dota_hero_lion" }
	ctx.W.allies[pid] = a
	if a.alive and Env.dist(o.loc, ctx.me.loc) <= 1600 then ctx.allies[#ctx.allies + 1] = a end
	return a
end

function Env.creep(ctx, side, loc, hp)
	local c = Env.unit({ name = "npc_dota_creep", loc = loc, hp = hp or 400, maxHp = 550, team = side == "enemy" and ctx.enemyTeam or (side == "ally" and ctx.team or 4) })
	ctx.creeps[side][#ctx.creeps[side] + 1] = c
	return c
end
function Env.camp(team, tier, loc, idx)
	local c = { idx = idx or (#Env.T.camps + 1), team = team, type = tier, location = loc }
	Env.T.camps[#Env.T.camps + 1] = c
	return c
end

function Env.dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return math.sqrt(dx * dx + dy * dy)
end
function Env.find(out, kind, pat)
	for _, it in ipairs(out) do
		if it.kind == kind and (pat == nil or (it.why and it.why:find(pat, 1, true))) then return it end
	end
	return nil
end
function Env.check(cond, msg)
	if not cond then error(msg or "check failed", 2) end
end
function Env.noted(pat)
	for _, n in ipairs(Env.notes) do if n:find(pat, 1, true) then return true end end
	return false
end
-- a fight read the role sees as ctx.fight
function Env.fight(odds, extra)
	local F = { odds = odds, oddsTrue = odds, us = { n = 1, hp = 1000, dps = 60, burst = 150, lock = 1, tower = 0, heroes = {} },
		them = { n = 1, hp = 1000, dps = 60, burst = 150, lock = 1, tower = 0, heroes = {} }, ttk = {}, seen = 1 }
	for k, v in pairs(extra or {}) do F[k] = v end
	return F
end
-- replace a module function for one test; Env.restore() puts everything back
local patches = {}
function Env.patch(modname, fname, fn)
	local m = require(modname)
	patches[#patches + 1] = { m, fname, m[fname] }
	m[fname] = fn
end
function Env.restore()
	for i = #patches, 1, -1 do local p = patches[i] p[1][p[2]] = p[3] end
	patches = {}
end

return Env
