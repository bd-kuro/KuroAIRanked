-- Offline mock of the Dota 2 bot scripting API for KuroLadder's Lua harness (Lua 5.1 / LuaJIT).
--
-- One shared world (clock, heroes, towers, lane fronts, Roshan, creeps) and one global environment per team, the way
-- Dota gives each team its own script VM. Three kinds of API entries:
--   modelled  driven by the simulated world (clock, alive/dead, health, positions, towers, lane fronts, items ...)
--   constant  a real API name that returns a fixed, plausible value of the right type; every call is counted
--   unknown   a name this mock does not know at all: reads return nil (as Lua would) and are recorded with the
--             file and line that read them
-- Nothing here knows about pathing, vision, projectiles, damage or the real behaviour of abilities and items.
local Mock = {}

local floor, sqrt, max, min, abs = math.floor, math.sqrt, math.max, math.min, math.abs
local getinfo = debug.getinfo

-- --------------------------------------------------------------------------------------------- diagnostics
local Diag = {}
Mock.Diag = Diag
function Diag.reset()
	Diag.unknown_globals = {}      -- "name @ file:line" -> { n, ours }
	Diag.unknown_methods = {}      -- same, for unit / ability methods
	Diag.constant_calls = {}       -- API name -> { n, ours = n from our lines, where = first caller in our lines }
	Diag.swallowed = {}            -- errors caught by a pcall in the scripts: key -> { n, msg, at, trace, ours }
	Diag.errors = {}               -- errors that reached the harness: key -> { n, entry, msg, trace, ours, first }
	Diag.violations = {}           -- contract failures: key -> { n, detail, first }
	Diag.calls = {}                -- entry point -> number of calls
	Diag.actions = {}              -- action name -> count
	Diag.chat = {}                 -- last chat lines (capped)
	Diag.pings = {}                -- map pings: { pid, x, y, normal, time } (capped)
	Diag.prints = 0
	Diag.base = {}                 -- per hooked mode: what upstream's own GetDesire returned under the mock
	Diag.lines = {}                -- [KUROLADDER] console lines (capped)
	Diag.notes = {}
end
Diag.reset()

-- which lines are ours: source -> true (whole file) or { [line] = true }
Mock.ours = {}
local function isOurs(src, line)
	local o = Mock.ours[src]
	if o == nil then return false end
	if o == true then return true end
	return o[line] == true
end
Mock.isOurs = isOurs

local function callerOf(level)
	local i = getinfo(level + 1, "Sl")
	if i == nil then return "?", 0 end
	local src = i.source or "?"
	if src:sub(1, 1) == "@" then src = src:sub(2) end
	return src, i.currentline or 0
end

local function bump(tbl, key)
	local e = tbl[key]
	if e == nil then e = { n = 0 } tbl[key] = e end
	e.n = e.n + 1
	return e
end

local function noteUnknown(tbl, name, level)
	local src, line = callerOf(level + 1)
	local e = bump(tbl, name .. " @ " .. src .. ":" .. line)
	if e.n == 1 then e.name, e.src, e.line, e.ours = name, src, line, isOurs(src, line) end
end

local function constantCall(name)
	local e = Diag.constant_calls[name]
	if e == nil then e = { n = 0, ours = 0 } Diag.constant_calls[name] = e end
	e.n = e.n + 1
	-- who called is looked up for the first calls of each name and then for a sample (looking it up every time
	-- costs more than everything else in the mock); a caller in our own lines calls again and again, so it is seen
	if e.n > 40 and e.n % 61 ~= 0 then return end
	local src, line = callerOf(3)
	if isOurs(src, line) then
		e.ours = e.ours + 1
		if e.where == nil then e.where = src .. ":" .. line end
	end
end

-- --------------------------------------------------------------------------------------------- vectors
local VecMT = {}
local function Vector(x, y, z) return setmetatable({ x = x or 0, y = y or 0, z = z or 0 }, VecMT) end
Mock.Vector = Vector
local VecM = {}
function VecM.Length(v) return sqrt(v.x * v.x + v.y * v.y + v.z * v.z) end
function VecM.Length2D(v) return sqrt(v.x * v.x + v.y * v.y) end
function VecM.Normalized(v)
	local l = sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
	if l == 0 then return Vector(0, 0, 0) end
	return Vector(v.x / l, v.y / l, v.z / l)
end
function VecM.Dot(a, b) return a.x * b.x + a.y * b.y + a.z * b.z end
function VecM.Cross(a, b) return Vector(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x) end
VecMT.__index = function(v, k)
	local m = VecM[k]
	if m ~= nil then return m end
	if k == 1 then return rawget(v, "x") elseif k == 2 then return rawget(v, "y") elseif k == 3 then return rawget(v, "z") end
	return nil
end
VecMT.__add = function(a, b) return Vector(a.x + b.x, a.y + b.y, a.z + b.z) end
VecMT.__sub = function(a, b) return Vector(a.x - b.x, a.y - b.y, a.z - b.z) end
VecMT.__mul = function(a, b)
	if type(a) == "number" then return Vector(a * b.x, a * b.y, a * b.z) end
	if type(b) == "number" then return Vector(a.x * b, a.y * b, a.z * b) end
	return Vector(a.x * b.x, a.y * b.y, a.z * b.z)
end
VecMT.__div = function(a, b) return Vector(a.x / b, a.y / b, a.z / b) end
VecMT.__unm = function(a) return Vector(-a.x, -a.y, -a.z) end
VecMT.__eq = function(a, b) return a.x == b.x and a.y == b.y and a.z == b.z end
VecMT.__tostring = function(a) return string.format("Vector(%.0f, %.0f, %.0f)", a.x, a.y, a.z) end

local function dist(a, b)
	local dx, dy = a.x - b.x, a.y - b.y
	return sqrt(dx * dx + dy * dy)
end

-- --------------------------------------------------------------------------------------------- constants
local K = {
	TEAM_RADIANT = 2, TEAM_DIRE = 3, TEAM_NEUTRAL = 4, TEAM_NONE = 5,
	LANE_NONE = 0, LANE_TOP = 1, LANE_MID = 2, LANE_BOT = 3,
	BOT_MODE_NONE = 0, BOT_MODE_LANING = 1, BOT_MODE_ATTACK = 2, BOT_MODE_ROAM = 3, BOT_MODE_RETREAT = 4,
	BOT_MODE_SECRET_SHOP = 5, BOT_MODE_SIDE_SHOP = 6, BOT_MODE_PUSH_TOWER_TOP = 8, BOT_MODE_PUSH_TOWER_MID = 9,
	BOT_MODE_PUSH_TOWER_BOT = 10, BOT_MODE_DEFEND_TOWER_TOP = 11, BOT_MODE_DEFEND_TOWER_MID = 12,
	BOT_MODE_DEFEND_TOWER_BOT = 13, BOT_MODE_ASSEMBLE = 14, BOT_MODE_TEAM_ROAM = 16, BOT_MODE_FARM = 17,
	BOT_MODE_DEFEND_ALLY = 18, BOT_MODE_EVASIVE_MANEUVERS = 19, BOT_MODE_ROSHAN = 20, BOT_MODE_ITEM = 21,
	BOT_MODE_WARD = 22, BOT_MODE_RUNE = 7, BOT_MODE_COMPANION = 23, BOT_MODE_TUTORIAL_BOSS = 24,
	BOT_MODE_MINION = 25, BOT_MODE_OUTPOST = 26, BOT_MODE_ASSEMBLE_WITH_HUMANS = 15,
	BOT_MODE_DESIRE_NONE = 0, BOT_MODE_DESIRE_VERYLOW = 0.1, BOT_MODE_DESIRE_LOW = 0.25, BOT_MODE_DESIRE_MODERATE = 0.5,
	BOT_MODE_DESIRE_HIGH = 0.75, BOT_MODE_DESIRE_VERYHIGH = 0.9, BOT_MODE_DESIRE_ABSOLUTE = 1.0,
	BOT_ACTION_DESIRE_NONE = 0, BOT_ACTION_DESIRE_VERYLOW = 0.1, BOT_ACTION_DESIRE_LOW = 0.25,
	BOT_ACTION_DESIRE_MODERATE = 0.5, BOT_ACTION_DESIRE_HIGH = 0.75, BOT_ACTION_DESIRE_VERYHIGH = 0.9,
	BOT_ACTION_DESIRE_ABSOLUTE = 1.0,
	BOT_ACTION_TYPE_NONE = 0, BOT_ACTION_TYPE_IDLE = 1, BOT_ACTION_TYPE_MOVE_TO = 2, BOT_ACTION_TYPE_MOVE_TO_DIRECTLY = 3,
	BOT_ACTION_TYPE_ATTACK = 4, BOT_ACTION_TYPE_ATTACKMOVE = 5, BOT_ACTION_TYPE_USE_ABILITY = 6,
	BOT_ACTION_TYPE_PICK_UP_RUNE = 7, BOT_ACTION_TYPE_PICK_UP_ITEM = 8, BOT_ACTION_TYPE_DROP_ITEM = 9,
	BOT_ACTION_TYPE_SHRINE = 10, BOT_ACTION_TYPE_DELAY = 11,
	TOWER_TOP_1 = 0, TOWER_TOP_2 = 1, TOWER_TOP_3 = 2, TOWER_MID_1 = 3, TOWER_MID_2 = 4, TOWER_MID_3 = 5,
	TOWER_BOT_1 = 6, TOWER_BOT_2 = 7, TOWER_BOT_3 = 8, TOWER_BASE_1 = 9, TOWER_BASE_2 = 10,
	BARRACKS_TOP_MELEE = 0, BARRACKS_TOP_RANGED = 1, BARRACKS_MID_MELEE = 2, BARRACKS_MID_RANGED = 3,
	BARRACKS_BOT_MELEE = 4, BARRACKS_BOT_RANGED = 5,
	SHRINE_BASE_1 = 0, SHRINE_BASE_2 = 1, SHRINE_BASE_3 = 2, SHRINE_BASE_4 = 3, SHRINE_BASE_5 = 4, SHRINE_JUNGLE_1 = 5, SHRINE_JUNGLE_2 = 6,
	GAME_STATE_INIT = 0, GAME_STATE_WAIT_FOR_PLAYERS_TO_LOAD = 1, GAME_STATE_HERO_SELECTION = 2,
	GAME_STATE_STRATEGY_TIME = 3, GAME_STATE_PRE_GAME = 4, GAME_STATE_GAME_IN_PROGRESS = 5, GAME_STATE_POST_GAME = 6,
	GAME_STATE_DISCONNECT = 7, GAME_STATE_TEAM_SHOWCASE = 8, GAME_STATE_CUSTOM_GAME_SETUP = 9, GAME_STATE_WAIT_FOR_MAP_TO_LOAD = 10,
	GAME_STATE_LAST = 11,
	GAMEMODE_NONE = 0, GAMEMODE_AP = 1, GAMEMODE_CM = 2, GAMEMODE_RD = 3, GAMEMODE_SD = 4, GAMEMODE_AR = 5,
	GAMEMODE_REVERSE_CM = 8, GAMEMODE_MO = 11, GAMEMODE_CD = 16, GAMEMODE_ABILITY_DRAFT = 18, GAMEMODE_ARDM = 20,
	GAMEMODE_1V1MID = 21, GAMEMODE_ALL_DRAFT = 22, GAMEMODE_TURBO = 23,
	HEROPICK_STATE_NONE = 0, HEROPICK_STATE_AP_SELECT = 1, HEROPICK_STATE_SD_SELECT = 2, HEROPICK_STATE_CM_INTRO = 5,
	HEROPICK_STATE_CM_CAPTAINPICK = 6, HEROPICK_STATE_CM_BAN1 = 7, HEROPICK_STATE_CM_SELECT1 = 21, HEROPICK_STATE_CM_PICK = 31,
	UNIT_LIST_ALL = 0, UNIT_LIST_ALLIES = 1, UNIT_LIST_ALLIED_HEROES = 2, UNIT_LIST_ALLIED_CREEPS = 3,
	UNIT_LIST_ALLIED_WARDS = 4, UNIT_LIST_ALLIED_BUILDINGS = 5, UNIT_LIST_ENEMIES = 6, UNIT_LIST_ENEMY_HEROES = 7,
	UNIT_LIST_ENEMY_CREEPS = 8, UNIT_LIST_ENEMY_WARDS = 9, UNIT_LIST_NEUTRAL_CREEPS = 10, UNIT_LIST_ENEMY_BUILDINGS = 11,
	UNIT_LIST_ALLIED_OTHER = 12, UNIT_LIST_ENEMY_OTHER = 13,
	DIFFICULTY_INVALID = -1, DIFFICULTY_PASSIVE = 0, DIFFICULTY_EASY = 1, DIFFICULTY_MEDIUM = 2, DIFFICULTY_HARD = 3, DIFFICULTY_UNFAIR = 4,
	ATTRIBUTE_INVALID = -1, ATTRIBUTE_STRENGTH = 0, ATTRIBUTE_AGILITY = 1, ATTRIBUTE_INTELLECT = 2, ATTRIBUTE_ALL = 3,
	ITEM_SLOT_TYPE_INVALID = -1, ITEM_SLOT_TYPE_MAIN = 0, ITEM_SLOT_TYPE_BACKPACK = 1, ITEM_SLOT_TYPE_STASH = 2,
	PURCHASE_ITEM_SUCCESS = -1, PURCHASE_ITEM_OUT_OF_STOCK = 82, PURCHASE_ITEM_DISALLOWED_ITEM = 78,
	PURCHASE_ITEM_INSUFFICIENT_GOLD = 63, PURCHASE_ITEM_NOT_AT_HOME_SHOP = 67, PURCHASE_ITEM_NOT_AT_SIDE_SHOP = 66,
	PURCHASE_ITEM_NOT_AT_SECRET_SHOP = 62, PURCHASE_ITEM_INVALID_ITEM_NAME = 33,
	DAMAGE_TYPE_PHYSICAL = 1, DAMAGE_TYPE_MAGICAL = 2, DAMAGE_TYPE_PURE = 4, DAMAGE_TYPE_ALL = 7,
	ABILITY_BEHAVIOR_NONE = 0, ABILITY_BEHAVIOR_HIDDEN = 1, ABILITY_BEHAVIOR_PASSIVE = 2, ABILITY_BEHAVIOR_NO_TARGET = 4,
	ABILITY_BEHAVIOR_UNIT_TARGET = 8, ABILITY_BEHAVIOR_POINT = 16, ABILITY_BEHAVIOR_AOE = 32, ABILITY_BEHAVIOR_NOT_LEARNABLE = 64,
	ABILITY_BEHAVIOR_CHANNELLED = 128, ABILITY_BEHAVIOR_ITEM = 256, ABILITY_BEHAVIOR_TOGGLE = 512, ABILITY_BEHAVIOR_DIRECTIONAL = 1024,
	ABILITY_BEHAVIOR_IMMEDIATE = 2048, ABILITY_BEHAVIOR_AUTOCAST = 4096, ABILITY_BEHAVIOR_ATTACK = 131072,
	ABILITY_TARGET_TEAM_NONE = 0, ABILITY_TARGET_TEAM_FRIENDLY = 1, ABILITY_TARGET_TEAM_ENEMY = 2, ABILITY_TARGET_TEAM_BOTH = 3, ABILITY_TARGET_TEAM_CUSTOM = 4,
	ABILITY_TARGET_TYPE_NONE = 0, ABILITY_TARGET_TYPE_HERO = 1, ABILITY_TARGET_TYPE_CREEP = 2, ABILITY_TARGET_TYPE_BUILDING = 4,
	ABILITY_TARGET_TYPE_COURIER = 16, ABILITY_TARGET_TYPE_OTHER = 32, ABILITY_TARGET_TYPE_TREE = 64, ABILITY_TARGET_TYPE_BASIC = 18, ABILITY_TARGET_TYPE_ALL = 55,
	ABILITY_TARGET_FLAG_NONE = 0, ABILITY_TARGET_FLAG_MAGIC_IMMUNE_ENEMIES = 16, ABILITY_TARGET_FLAG_NOT_MAGIC_IMMUNE_ALLIES = 32,
	ABILITY_TARGET_FLAG_INVULNERABLE = 64, ABILITY_TARGET_FLAG_NOT_ANCIENTS = 512,
	RUNE_POWERUP_1 = 0, RUNE_POWERUP_2 = 1, RUNE_BOUNTY_1 = 2, RUNE_BOUNTY_2 = 3, RUNE_BOUNTY_3 = 4, RUNE_BOUNTY_4 = 5,
	RUNE_STATUS_UNKNOWN = 0, RUNE_STATUS_AVAILABLE = 1, RUNE_STATUS_MISSING = 2,
	RUNE_INVALID = -1, RUNE_DOUBLEDAMAGE = 0, RUNE_HASTE = 1, RUNE_ILLUSION = 2, RUNE_INVISIBILITY = 3, RUNE_REGENERATION = 4,
	RUNE_BOUNTY = 5, RUNE_ARCANE = 6, RUNE_WATER = 7,
	SHOP_HOME = 0, SHOP_SIDE = 1, SHOP_SECRET = 2, SHOP_SIDE2 = 3, SHOP_SECRET2 = 4,
	COURIER_ACTION_BURST = 0, COURIER_ACTION_ENEMY_SECRET_SHOP = 1, COURIER_ACTION_RETURN = 2, COURIER_ACTION_SECRET_SHOP = 3,
	COURIER_ACTION_SIDE_SHOP = 4, COURIER_ACTION_SIDE_SHOP2 = 5, COURIER_ACTION_TAKE_STASH_ITEMS = 6, COURIER_ACTION_TAKE_AND_TRANSFER_ITEMS = 7,
	COURIER_ACTION_TRANSFER_ITEMS = 8, COURIER_ACTION_RETURN_STASH_ITEMS = 9,
	COURIER_STATE_IDLE = 0, COURIER_STATE_AT_BASE = 1, COURIER_STATE_MOVING = 2, COURIER_STATE_DELIVERING_ITEMS = 3,
	COURIER_STATE_RETURNING_TO_BASE = 4, COURIER_STATE_DEAD = 5,
	ACTIVITY_IDLE = 1500, ACTIVITY_IDLE_RARE = 1501, ACTIVITY_RUN = 1502, ACTIVITY_ATTACK = 1503, ACTIVITY_ATTACK2 = 1504,
	ACTIVITY_ATTACK_EVENT = 1505, ACTIVITY_DIE = 1506, ACTIVITY_FLINCH = 1507, ACTIVITY_FLAIL = 1508, ACTIVITY_DISABLED = 1509,
	ACTIVITY_CAST_ABILITY_1 = 1510, ACTIVITY_CAST_ABILITY_2 = 1511, ACTIVITY_CAST_ABILITY_3 = 1512, ACTIVITY_CAST_ABILITY_4 = 1513,
	ACTIVITY_CAST_ABILITY_5 = 1514, ACTIVITY_CAST_ABILITY_6 = 1515, ACTIVITY_OVERRIDE_ABILITY_1 = 1516, ACTIVITY_OVERRIDE_ABILITY_2 = 1517,
	ACTIVITY_OVERRIDE_ABILITY_3 = 1518, ACTIVITY_OVERRIDE_ABILITY_4 = 1519, ACTIVITY_CHANNEL_ABILITY_1 = 1520, ACTIVITY_CHANNEL_ABILITY_2 = 1521,
	ACTIVITY_CHANNEL_ABILITY_3 = 1522, ACTIVITY_CHANNEL_ABILITY_4 = 1523, ACTIVITY_CHANNEL_ABILITY_5 = 1524, ACTIVITY_CHANNEL_ABILITY_6 = 1525,
	ACTIVITY_CHANNEL_END_ABILITY_1 = 1526, ACTIVITY_CONSTANT_LAYER = 1532, ACTIVITY_CAPTURE = 1533, ACTIVITY_SPAWN = 1534,
	ACTIVITY_KILLTAUNT = 1535, ACTIVITY_TAUNT = 1536,
	GLYPH_COOLDOWN = 300, PING_ATTACK = 0, PING_LOCATION = 1,
	TIME_OF_DAY_DAY = 0, TIME_OF_DAY_NIGHT = 1,
	AVOIDANCE_ZONE_NONE = 0,
	ANCIENT = 0,
}
Mock.K = K

-- --------------------------------------------------------------------------------------------- map
local RAD, DIRE = K.TEAM_RADIANT, K.TEAM_DIRE
local FOUNTAIN = { [RAD] = Vector(-7200, -6700, 384), [DIRE] = Vector(7200, 6500, 384) }
local ANCIENT_LOC = { [RAD] = Vector(-5900, -5300, 256), [DIRE] = Vector(5500, 5000, 256) }
local ROSHAN_LOC = Vector(-2800, 2300, 160)
-- lane paths from the Radiant base to the Dire base
local PATH = {
	[K.LANE_TOP] = { Vector(-6400, -4600), Vector(-6200, 5700), Vector(4600, 5800) },
	[K.LANE_MID] = { Vector(-4700, -4200), Vector(4200, 3700) },
	[K.LANE_BOT] = { Vector(-4500, -6200), Vector(6100, -6000), Vector(6300, 4000) },
}
local PATH_LEN = {}
for lane, p in pairs(PATH) do
	local l = 0
	for i = 1, #p - 1 do l = l + dist(p[i], p[i + 1]) end
	PATH_LEN[lane] = l
end
local function alongRadiant(lane, a)          -- a: 0 at the Radiant end .. 1 at the Dire end
	local p = PATH[lane]
	if p == nil then return Vector(0, 0, 0) end
	a = max(0, min(1, a))
	local want = a * PATH_LEN[lane]
	for i = 1, #p - 1 do
		local seg = dist(p[i], p[i + 1])
		if want <= seg or i == #p - 1 then
			local f = seg > 0 and min(1, want / seg) or 0
			return Vector(p[i].x + (p[i + 1].x - p[i].x) * f, p[i].y + (p[i + 1].y - p[i].y) * f, 128)
		end
		want = want - seg
	end
	return p[#p]
end
local function alongTeam(team, lane, a)
	if team == DIRE then a = 1 - a end
	return alongRadiant(lane, a)
end
local function amountAlong(team, lane, loc)   -- nearest point on the path: amount (from this team's base), distance
	local p, bestD, bestA, walked = PATH[lane], 1e9, 0, 0
	if p == nil then return 0, 1e9 end
	for i = 1, #p - 1 do
		local ax, ay, bx, by = p[i].x, p[i].y, p[i + 1].x, p[i + 1].y
		local seg = dist(p[i], p[i + 1])
		local f = ((loc.x - ax) * (bx - ax) + (loc.y - ay) * (by - ay)) / (seg * seg)
		f = max(0, min(1, f))
		local px, py = ax + (bx - ax) * f, ay + (by - ay) * f
		local d = sqrt((loc.x - px) ^ 2 + (loc.y - py) ^ 2)
		if d < bestD then bestD, bestA = d, (walked + seg * f) / PATH_LEN[lane] end
		walked = walked + seg
	end
	if team == DIRE then bestA = 1 - bestA end
	return bestA, bestD
end
Mock.alongTeam, Mock.FOUNTAIN, Mock.ROSHAN_LOC = alongTeam, FOUNTAIN, ROSHAN_LOC

local TOWER_AT = {   -- tower id -> lane, amount from its own base
	[0] = { K.LANE_TOP, 0.40 }, [1] = { K.LANE_TOP, 0.25 }, [2] = { K.LANE_TOP, 0.11 },
	[3] = { K.LANE_MID, 0.38 }, [4] = { K.LANE_MID, 0.24 }, [5] = { K.LANE_MID, 0.11 },
	[6] = { K.LANE_BOT, 0.40 }, [7] = { K.LANE_BOT, 0.25 }, [8] = { K.LANE_BOT, 0.11 },
}
local TOWER_NAME = { [0] = "tower1_top", "tower2_top", "tower3_top", "tower1_mid", "tower2_mid", "tower3_mid", "tower1_bot", "tower2_bot", "tower3_bot", "tower4", "tower4" }
local CAMPS = {      -- team side, type, location
	{ RAD, "small", Vector(-3000, -4700) }, { RAD, "medium", Vector(-1900, -4100) }, { RAD, "large", Vector(-500, -3300) },
	{ RAD, "large", Vector(-4300, -400) }, { RAD, "medium", Vector(-3700, 900) }, { RAD, "ancient", Vector(-4900, 300) },
	{ RAD, "large", Vector(1300, -4500) }, { RAD, "medium", Vector(300, -2400) }, { RAD, "ancient", Vector(3700, -4200) },
	{ DIRE, "small", Vector(2900, 4600) }, { DIRE, "medium", Vector(1500, 3900) }, { DIRE, "large", Vector(400, 3200) },
	{ DIRE, "large", Vector(4200, 600) }, { DIRE, "medium", Vector(3500, -700) }, { DIRE, "ancient", Vector(4500, -300) },
	{ DIRE, "large", Vector(-1500, 4300) }, { DIRE, "medium", Vector(-400, 2300) }, { DIRE, "ancient", Vector(-3900, 4300) },
}

-- --------------------------------------------------------------------------------------------- heroes
-- name, attack range, primary attribute, abilities (slots 0..5)
local HEROES = {
	npc_dota_hero_juggernaut = { 150, 1, { "juggernaut_blade_fury", "juggernaut_healing_ward", "juggernaut_blade_dance", "generic_hidden", "generic_hidden", "juggernaut_omni_slash" } },
	npc_dota_hero_lina = { 670, 2, { "lina_dragon_slave", "lina_light_strike_array", "lina_fiery_soul", "generic_hidden", "generic_hidden", "lina_laguna_blade" } },
	npc_dota_hero_centaur = { 150, 0, { "centaur_hoof_stomp", "centaur_double_edge", "centaur_return", "generic_hidden", "generic_hidden", "centaur_stampede" } },
	npc_dota_hero_lion = { 600, 2, { "lion_impale", "lion_voodoo", "lion_mana_drain", "generic_hidden", "generic_hidden", "lion_finger_of_death" } },
	npc_dota_hero_crystal_maiden = { 600, 2, { "crystal_maiden_crystal_nova", "crystal_maiden_frostbite", "crystal_maiden_brilliance_aura", "generic_hidden", "generic_hidden", "crystal_maiden_freezing_field" } },
	npc_dota_hero_phantom_assassin = { 150, 1, { "phantom_assassin_stifling_dagger", "phantom_assassin_phantom_strike", "phantom_assassin_blur", "generic_hidden", "generic_hidden", "phantom_assassin_coup_de_grace" } },
	npc_dota_hero_zuus = { 380, 2, { "zuus_arc_lightning", "zuus_lightning_bolt", "zuus_heavenly_jump", "generic_hidden", "generic_hidden", "zuus_thundergods_wrath" } },
	npc_dota_hero_axe = { 150, 0, { "axe_berserkers_call", "axe_battle_hunger", "axe_counter_helix", "generic_hidden", "generic_hidden", "axe_culling_blade" } },
	npc_dota_hero_witch_doctor = { 600, 2, { "witch_doctor_paralyzing_cask", "witch_doctor_voodoo_restoration", "witch_doctor_maledict", "generic_hidden", "generic_hidden", "witch_doctor_death_ward" } },
	npc_dota_hero_lich = { 550, 2, { "lich_frost_nova", "lich_frost_shield", "lich_sinister_gaze", "generic_hidden", "generic_hidden", "lich_chain_frost" } },
	-- mids whose hero files are ours (tests of their spell logic)
	npc_dota_hero_ember_spirit = { 150, 1, { "ember_spirit_searing_chains", "ember_spirit_sleight_of_fist", "ember_spirit_flame_guard", "ember_spirit_activate_fire_remnant", "generic_hidden", "ember_spirit_fire_remnant" } },
	npc_dota_hero_dragon_knight = { 150, 0, { "dragon_knight_breathe_fire", "dragon_knight_dragon_tail", "dragon_knight_dragon_blood", "generic_hidden", "generic_hidden", "dragon_knight_elder_dragon_form" } },
}
Mock.HEROES = HEROES
local RESPAWN = { 12, 15, 18, 21, 24, 26, 28, 30, 32, 34, 36, 44, 46, 48, 50, 52, 54, 65, 70, 75, 80, 85, 90, 95, 100, 100, 100, 100, 100, 100 }
Mock.RESPAWN = RESPAWN

-- --------------------------------------------------------------------------------------------- handles
local World = nil            -- the world of the game being played
local nextHandle = 0

-- abilities and items
local Ability = {}
local AbilityMT = { __index = Ability }
setmetatable(Ability, { __index = function(_, k)
	if type(k) == "string" and k:byte(1) == 95 then return nil end
	if type(k) == "string" and k:match("^%u") then noteUnknown(Diag.unknown_methods, "ability:" .. k, 2) end
	return nil
end })
local function newAbility(owner, name, slot, isItem)
	return setmetatable({ _name = name, _owner = owner, _slot = slot, _item = isItem or false, _passive = false, _extra = false, _talent = false }, AbilityMT)
end
function Ability:GetName() return self._name end
function Ability:IsNull() return false end
function Ability:IsItem() return self._item end
function Ability:IsTalent() return self._talent == true or self._name:sub(1, 14) == "special_bonus_" end
function Ability:IsHidden() return self._name == "generic_hidden" or self._extra == true end
function Ability:IsPassive() return self._passive == true end
function Ability:IsUltimate() return self._slot == 5 and not self._item end
function Ability:GetCaster() return self._owner end
function Ability:GetLevel()
	if self._item then return 1 end
	if self._name == "generic_hidden" or self._extra then return 0 end
	if self._slot >= 6 then return (self._owner._level or 1) >= 10 + 5 * floor((self._slot - 6) / 2) and self._slot % 2 == 0 and 1 or 0 end
	local lvl = self._owner._level or 1
	if self._slot == 5 then return min(3, floor(lvl / 6)) end
	return min(4, floor((lvl + 1) / 2))
end
function Ability:IsTrained() return self:GetLevel() > 0 end
function Ability:GetMaxLevel() return self._slot == 5 and 3 or 4 end
function Ability:CanAbilityBeUpgraded() return false end
function Ability:IsFullyCastable()
	if self._castable ~= nil then return self._castable == true and self:GetLevel() > 0 and self._owner._alive end
	return World.castable == true and self:GetLevel() > 0 and self._owner._alive
end
function Ability:IsCooldownReady() return World.castable == true end
function Ability:GetCooldownTimeRemaining() return World.castable and 0 or 5 end
-- Values a test can set per ability (_special[key], _castRange, _manaCost, _castPoint, _charges, _castable); unset
-- they answer what the constants answered before (0, 600, 80, 0.3, 1), so upstream code sees no change.
function Ability:GetSpecialValueInt(key) local t = self._special return (t ~= nil and tonumber(t[key])) or 0 end
function Ability:GetSpecialValueFloat(key) local t = self._special return (t ~= nil and tonumber(t[key])) or 0 end
function Ability:GetCastRange() return self._castRange or 600 end
function Ability:GetManaCost() return self._manaCost or 80 end
function Ability:GetCastPoint() return self._castPoint or 0.3 end
function Ability:GetCurrentCharges() return self._charges or 1 end
local ABILITY_CONSTANTS = {
	GetCooldown = 10, GetBehavior = 0, GetDamageType = 2,
	GetTargetTeam = 2, GetTargetType = 1, GetTargetFlags = 0,
	GetAbilityDamage = 100, GetChannelTime = 0, GetDuration = 0, GetInitialCharges = 1,
	GetSecondaryCharges = 0, GetToggleState = false, GetAutoCastState = false, IsActivated = true, IsToggle = false,
	IsStolen = false, IsOwnersManaEnough = true, IsInAbilityPhase = false, IsChanneling = false,
	IsCombineLocked = false, IsAttributeBonus = false, GetEstimatedDamageToTarget = 0, GetAOERadius = 0,
	GetHeroLevelRequiredToUpgrade = 1, IsHiddenWhenStolen = false, IsOwnersGoldEnough = true, GetPowerTreadsStat = 0,
	ToggleAutoCast = "nil", CanBeDisassembled = false, IsStealable = true, ProcsMagicStick = true, IsSeasonal = false,
	GetAbilityIndex = 0, GetCharges = 1,
}
for name, v in pairs(ABILITY_CONSTANTS) do
	local key = "ability:" .. name
	if v == "nil" then v = nil end
	Ability[name] = function() constantCall(key) return v end
end

-- units
local Unit = {}
local UnitMT = { __index = Unit }
setmetatable(Unit, { __index = function(_, k)
	if type(k) ~= "string" or k:byte(1) == 95 then return nil end
	if type(k) == "string" and (k:match("^Get%u") or k:match("^Is%u") or k:match("^Has%u") or k:match("^Action") or k:match("^Was%u")
		or k:match("^Can%u") or k:match("^Set%u") or k:match("^Num%u") or k:match("^Find%u")) then
		noteUnknown(Diag.unknown_methods, "unit:" .. k, 2)
	end
	return nil
end })
UnitMT.__tostring = function(u) return "unit<" .. tostring(u._name) .. "#" .. tostring(u._handle) .. ">" end

local function newUnit(kind, name, team, loc, hp)
	nextHandle = nextHandle + 1
	return setmetatable({ _kind = kind, _name = name, _team = team, _loc = loc, _hp = hp, _maxHp = hp, _alive = true,
		_handle = nextHandle, _level = 1, _pid = -1, _gone = false, _mods = false, _human = false, _aegis = false,
		_ancient = false, _channeling = false, _rooted = false, _levelFix = false, _target = false, _attackTarget = false, _hitByHero = false,
		_hitByTower = false, _hitByCreep = false, _mode = 0, _modeDesire = 0 }, UnitMT)
end
Mock.newUnit = newUnit

function Unit:GetUnitName() return self._name end
function Unit:GetTeam() return self._team end
function Unit:GetPlayerID() return self._pid end
function Unit:IsAlive() return self._alive end
function Unit:IsNull() return self._gone == true end
function Unit:IsHero() return self._kind == "hero" end
function Unit:IsIllusion() return false end
function Unit:IsCreep() return self._kind == "creep" or self._kind == "neutral" end
function Unit:IsTower() return self._kind == "tower" end
function Unit:IsBuilding() return self._kind == "tower" or self._kind == "barracks" or self._kind == "ancient" end
function Unit:IsFort() return self._kind == "ancient" end
function Unit:IsCourier() return false end
function Unit:IsAncientCreep() return self._ancient == true end
function Unit:IsBot() return self._kind == "hero" and not self._human end
function Unit:IsInvulnerable() return false end
function Unit:GetHealth() return self._alive and self._hp or 0 end
function Unit:GetMaxHealth() return self._maxHp end
function Unit:GetMana() return self._mana or 0 end
function Unit:GetMaxMana() return self._maxMana or 0 end
function Unit:GetLevel() return self._level end
function Unit:GetLocation() return self._loc end
function Unit:GetGold() return self._gold or 0 end
function Unit:GetNetWorth() return self._netWorth or 0 end
function Unit:GetLastHits() return self._lastHits or 0 end
function Unit:GetDenies() return self._denies or 0 end
function Unit:GetAttackRange() return self._range or 150 end
function Unit:GetAttackDamage() return self._damage or 50 end
function Unit:GetPrimaryAttribute() return self._attr or 0 end
function Unit:GetAssignedLane() return self._lane or K.LANE_MID end
function Unit:GetActiveMode() return self._mode or K.BOT_MODE_NONE end
function Unit:GetActiveModeDesire() return self._modeDesire or 0 end
function Unit:GetTarget() return self._target or nil end
function Unit:SetTarget(u) self._target = u or false end
function Unit:GetAttackTarget() return self._attackTarget or nil end
function Unit:IsChanneling() return self._channeling == true end
function Unit:IsRooted() return self._rooted == true end
-- Seen by the team of the bot that is thinking: its own heroes always, anything else while it is alive.
-- (Whether Dota says false for a dead ally is not known. With false, Open Hyper AI's own utils.lua:1698 takes the
-- length of nil inside the roshan, ward and laning GetDesire; see the report.)
function Unit:CanBeSeen()
	if self._hidden then
		local c = World.current
		if c ~= nil and c._team ~= self._team then return false end       -- out of the other team's sight
	end
	if self._alive then return true end
	local cur = World.current
	if World.dead_allies_unseen then return false end
	return self._kind == "hero" and cur ~= nil and cur._team == self._team
end
function Unit:DistanceFromFountain() return dist(self._loc, FOUNTAIN[self._team] or self._loc) end
function Unit:DistanceFromSecretShop() return 3000 end
function Unit:DistanceFromSideShop() return 3000 end
function Unit:GetDifficulty() return K.DIFFICULTY_UNFAIR end
function Unit:WasRecentlyDamagedByAnyHero(t) return (self._hitByHero and World.time - self._hitByHero <= (t or 1)) or false end
function Unit:WasRecentlyDamagedByHero(h, t)
	-- _hitByPid[pid] = time: damage by that hero (tests set it); otherwise any hero's hit counts
	if self._hitByPid ~= nil and h ~= nil and h._pid ~= nil then
		local at = self._hitByPid[h._pid]
		return (at ~= nil and World.time - at <= (t or 1)) or false
	end
	return (self._hitByHero and World.time - self._hitByHero <= (t or 1)) or false
end
function Unit:WasRecentlyDamagedByTower(t) return (self._hitByTower and World.time - self._hitByTower <= (t or 1)) or false end
function Unit:WasRecentlyDamagedByCreep(t) return (self._hitByCreep and World.time - self._hitByCreep <= (t or 1)) or false end
function Unit:HasModifier(name) return self._mods and self._mods[name] == true or false end
function Unit:GetFacing() return self._facing or 0 end

local function nearby(self, list, radius, pred)
	local out, here = {}, self._loc
	for _, u in pairs(list) do
		if u._alive and not u._gone and pred(u) then
			local d = dist(here, u._loc)
			if d <= radius then out[#out + 1] = { u, d } end
		end
	end
	table.sort(out, function(a, b) return a[2] < b[2] end)
	for i = 1, #out do out[i] = out[i][1] end
	return out
end
function Unit:GetNearbyHeroes(radius, bEnemies, mode)
	radius = min(radius or 1600, 1600)                 -- the real API caps this at 1600
	local team = self._team
	return nearby(self, World.heroes, radius, function(u)
		if bEnemies then return u._team ~= team and not u._hidden end
		return u._team == team
	end)
end
local function creepList(self, radius, bEnemies, kinds)
	local team = self._team
	return nearby(self, World.creeps, min(radius or 1600, 1600), function(u)
		if not kinds[u._kind] then return false end
		if u._kind == "neutral" then return true end
		if bEnemies then return u._team ~= team end
		return u._team == team
	end)
end
local LANE_ONLY, NEUTRAL_ONLY, ANY_CREEP = { creep = true }, { neutral = true }, { creep = true, neutral = true }
function Unit:GetNearbyLaneCreeps(radius, bEnemies) return creepList(self, radius, bEnemies, LANE_ONLY) end
function Unit:GetNearbyNeutralCreeps(radius) return creepList(self, radius, true, NEUTRAL_ONLY) end
function Unit:GetNearbyCreeps(radius, bEnemies) return creepList(self, radius, bEnemies, bEnemies and ANY_CREEP or LANE_ONLY) end
function Unit:GetNearbyTowers(radius, bEnemies)
	local team = self._team
	return nearby(self, World.towerList, min(radius or 1600, 1600), function(u)
		if bEnemies then return u._team ~= team end
		return u._team == team
	end)
end
function Unit:GetNearbyBarracks(radius, bEnemies)
	local team = self._team
	return nearby(self, World.barracksList, min(radius or 1600, 1600), function(u)
		if bEnemies then return u._team ~= team end
		return u._team == team
	end)
end
function Unit:GetNearbyTrees() return {} end
function Unit:GetNearbyShrines() return {} end
function Unit:GetNearbyFillers() return {} end

-- items: slots 0-5 inventory, 6-8 backpack, 9-14 stash, 15 TP, 16 neutral
function Unit:FindItemSlot(name)
	local it = self._items
	if it == nil then return -1 end
	for slot = 0, 16 do
		if it[slot] ~= nil and it[slot]._name == name then return slot end
	end
	return -1
end
function Unit:GetItemInSlot(slot)
	local it = self._items
	if it == nil then return nil end
	return it[slot]
end
function Unit:GetItemSlotType(slot)
	if slot == nil or slot < 0 then return K.ITEM_SLOT_TYPE_INVALID end
	if slot <= 5 then return K.ITEM_SLOT_TYPE_MAIN end
	if slot <= 8 then return K.ITEM_SLOT_TYPE_BACKPACK end
	if slot <= 14 then return K.ITEM_SLOT_TYPE_STASH end
	return K.ITEM_SLOT_TYPE_MAIN
end
function Unit:GetAbilityByName(name)
	local ab = self._abilities
	if ab == nil or type(name) ~= "string" then return nil end
	local a = ab.byName[name]
	if a == nil and ab.prefix ~= nil and name:sub(1, #ab.prefix) == ab.prefix then
		-- an ability of this hero the mock has no slot for (shard / scepter / innate): it exists, unlearned and hidden
		a = setmetatable({ _name = name, _owner = self, _slot = -1, _item = false, _extra = true, _passive = false }, AbilityMT)
		ab.byName[name] = a
	end
	return a
end
function Unit:GetAbilityInSlot(slot)
	local ab = self._abilities
	if ab == nil then return nil end
	return ab.bySlot[slot]
end

-- actions: recorded, never simulated
local function action(name)
	return function(self, a, b, c)
		local e = Diag.actions[name]
		Diag.actions[name] = (e or 0) + 1
		self._lastAction, self._lastActionAt, self._lastActionArg = name, World.time, a
	end
end
for _, name in ipairs({ "MoveToLocation", "MoveDirectly", "MoveToUnit", "AttackUnit", "AttackMove", "UseAbility", "UseAbilityOnEntity",
	"UseAbilityOnLocation", "UseAbilityOnTree", "PickUpRune", "PickUpItem", "DropItem", "UseShrine", "Delay", "MovePath" }) do
	Unit["Action_" .. name] = action("Action_" .. name)
	Unit["ActionPush_" .. name] = action("ActionPush_" .. name)
	Unit["ActionQueue_" .. name] = action("ActionQueue_" .. name)
end
Unit.Action_ClearActions = action("Action_ClearActions")
for _, name in ipairs({ "PurchaseItem", "SellItem", "DisassembleItem", "SetItemCombineLock", "SwapItems", "Courier", "Buyback", "Glyph",
	"LevelAbility", "SwapItems" }) do
	Unit["ActionImmediate_" .. name] = action("ActionImmediate_" .. name)
end
function Unit:ActionImmediate_Ping(x, y, normal)
	Diag.actions.ActionImmediate_Ping = (Diag.actions.ActionImmediate_Ping or 0) + 1
	self._lastAction, self._lastActionAt, self._lastActionArg = "ActionImmediate_Ping", World.time, x
	local p = Diag.pings
	if p ~= nil and #p < 2000 then p[#p + 1] = { pid = self._pid, x = x, y = y, normal = normal == true, time = World.time } end
end
function Unit:ActionImmediate_Chat(text, all)
	Diag.actions.ActionImmediate_Chat = (Diag.actions.ActionImmediate_Chat or 0) + 1
	if type(text) ~= "string" then
		local e = bump(Diag.violations, "chat text is not a string: " .. type(text))
		e.detail = "ActionImmediate_Chat called with " .. tostring(text)
	end
	local c = Diag.chat
	if #c < 400 then c[#c + 1] = string.format("%.0f %s %s: %s", World.time, self._team == RAD and "R" or "D", self._name:sub(15), tostring(text)) end
	World.chatCount = (World.chatCount or 0) + 1
end
-- Buying: the mock has a shop only for what a test stocks (World.stock[name] = count, World.cost[name]); anything
-- else is refused the way it always was (not enough gold). A bought item lands in the first empty slot.
function Unit:ActionImmediate_PurchaseItem(name)
	Diag.actions.ActionImmediate_PurchaseItem = (Diag.actions.ActionImmediate_PurchaseItem or 0) + 1
	local W = World
	local stock = W.stock and W.stock[name]
	if stock == nil then return K.PURCHASE_ITEM_INSUFFICIENT_GOLD end
	if stock <= 0 then return K.PURCHASE_ITEM_OUT_OF_STOCK end
	local cost = (W.cost and W.cost[name]) or 500
	if (self._gold or 0) < cost then return K.PURCHASE_ITEM_INSUFFICIENT_GOLD end
	self._gold = self._gold - cost
	W.stock[name] = stock - 1
	W.bought = W.bought or {}
	W.bought[#W.bought + 1] = { pid = self._pid, name = name, time = W.time }
	self._items = self._items or {}
	for slot = 0, 8 do
		if self._items[slot] == nil then self._items[slot] = newAbility(self, name, slot, true) break end
	end
	return K.PURCHASE_ITEM_SUCCESS
end
function Unit:GetCurrentMovementSpeed() return self._speed or 320 end
function Unit:GetSecondsPerAttack() return self._attackTime or 1.3 end
function Unit:GetAttackPoint() return self._attackPoint or 0.4 end
function Unit:GetActualIncomingDamage(d) return type(d) == "number" and d or 0 end      -- no armour in the mock
function Unit:GetCourierValue() return self._courierValue or 0 end
-- where a unit will be in t seconds: units move only by the test's hand here (_vel, a Vector per second, if set)
function Unit:GetExtrapolatedLocation(t)
	local v = self._vel
	if v == nil or type(t) ~= "number" then return self._loc end
	return Vector(self._loc.x + v.x * t, self._loc.y + v.y * t, self._loc.z or 0)
end

-- real unit API names this mock answers with a constant of the right type (every call is counted)
local UNIT_CONSTANTS = {
	GetHealthRegen = 5, GetManaRegen = 2, GetArmor = 5, GetMagicResist = 0.25, GetSpellAmp = 0, GetEvasion = 0,
	GetBaseDamage = 50, GetBaseDamageVariance = 4, GetAttackSpeed = 110,
	GetLastAttackTime = 0, GetAttackProjectileSpeed = 900, GetBaseMovementSpeed = 300,
	GetBoundingRadius = 24, GetCurrentVisionRange = 1800, GetDayTimeVisionRange = 1800, GetNightTimeVisionRange = 800,
	GetAcquisitionRange = 800, GetAnimActivity = 1500, GetAnimCycle = 0, GetMovementDirectionStability = 1,
	GetStunDuration = 0, GetSlowDuration = 0, GetRemainingLifespan = 0, GetRespawnTime = 0, GetBuybackCost = 9999,
	GetBuybackCooldown = 0, HasBuyback = false, GetStashValue = 0, GetBountyXP = 0,
	GetBountyGoldMin = 0, GetBountyGoldMax = 0, GetXPNeededToLevel = 100, GetAbilityPoints = 0, GetAbilityTarget = "nil",
	GetCurrentActionType = 1, NumQueuedActions = 0, GetQueuedActionType = 0, GetCurrentActiveAbility = "nil",
	GetMostRecentPing = "ping", GetIncomingTrackingProjectiles = "list", GetModifierList = "list", NumModifiers = 0,
	GetModifierName = "nil", GetModifierStackCount = 0, GetModifierRemainingDuration = 0, GetModifierByName = -1,
	GetModifierAuxiliaryUnits = "list", GetNearbyAllHeroes = "list",
	GetEstimatedDamageToTarget = 100, GetOffensivePower = 100, GetRawOffensivePower = 100,
	GetAttackCombatProficiency = 1, GetDefendCombatProficiency = 1, GetUnitPotentialValue = 0,
	GetNextItemPurchaseValue = 0, SetNextItemPurchaseValue = "nil", GetTalent = "nil", GetHeroLevelRequiredToUpgrade = 1,
	IsStunned = false, IsHexed = false, IsSilenced = false, IsMuted = false, IsDisarmed = false,
	IsNightmared = false, IsBlind = false, IsBlockDisabled = false, IsEvadeDisabled = false, IsDominated = false,
	IsMagicImmune = false, IsAttackImmune = false, IsInvisible = false, IsUnableToMiss = false, IsSpeciallyDeniable = false,
	IsDeniable = false, IsCastingAbility = false, IsUsingAbility = false, IsInAbilityPhase = false, HasScepter = false,
	HasInvisibility = false, HasSilence = false, HasBlink = false, HasMinistunOnAttack = false, IsMinion = false,
	IsIdle = false, IsFacingLocation = true, IsLocationInRange = false, UsingItemBreaksInvisibility = false,
	CanBeSeenByEnemy = true, GetVelocity = "vec", GetExtrapolatedXYLocation = "loc",
	GetMovementDirectionStabilityRaw = 1, FindAoELocation = "aoe", GetGroundHeight = 128,
	GetAnimSequence = 0, IsDisabled = false, IsImmobile = false, GetNearbyTreesCount = 0, GetAttackCapability = 1,
	GetHealthDeficit = 0, IsStrongIllusion = false, IsClone = false, IsTempestDouble = false, IsSummoned = false,
	IsConsideredHero = false, IsRealHero = true, HasShard = false, GetUnitLabel = "", IsRanged = false,
	GetBaseHealthRegen = 2, GetIdealSpeed = 320, GetMoveSpeed = 320, IsFrozen = false, IsFeared = false, IsTaunted = false,
	IsPhaseShifted = false, IsOutOfGame = false, IsCurrentlyHorizontalMotionControlled = false, IsUnselectable = false,
	IsCommandRestricted = false, GetLifesteal = 0, GetStatusResist = 0, GetAttributeValue = 20,
}
for name, v in pairs(UNIT_CONSTANTS) do
	local key = "unit:" .. name
	Unit[name] = function(self, a1)
		constantCall(key)
		if v == "nil" then return nil end
		if v == "list" then return {} end
		if v == "vec" then return Vector(0, 0, 0) end
		if v == "loc" then return self._loc end
		if v == "arg1" then return type(a1) == "number" and a1 or 0 end
		if v == "ping" then return self._ping or { location = self._loc, time = -1000, normal_ping = true, player_id = self._pid } end
		if v == "aoe" then return { count = 0, targetloc = self._loc } end
		return v
	end
end
Mock.Unit, Mock.Ability, Mock.UNIT_CONSTANTS, Mock.ABILITY_CONSTANTS = Unit, Ability, UNIT_CONSTANTS, ABILITY_CONSTANTS
-- Open Hyper AI replaces some unit methods on the class itself (aba_global_overrides.lua). The class is put back
-- as it was at the start of every game, so wrappers do not pile up from game to game.
local PRISTINE = {}
for k, v in pairs(Unit) do PRISTINE[k] = v end
local function restoreUnitClass()
	for k in pairs(Unit) do if PRISTINE[k] == nil then Unit[k] = nil end end
	for k, v in pairs(PRISTINE) do Unit[k] = v end
end

-- --------------------------------------------------------------------------------------------- the world
-- A small deterministic generator, so a seed gives the same game on every Lua runtime.
local function newRng(seed)
	local s = (seed or 1) % 2147483647
	if s <= 0 then s = s + 2147483646 end
	return function()
		s = (s * 48271) % 2147483647
		return (s - 1) / 2147483646
	end
end
Mock.newRng = newRng

local ROLE_LANE = {      -- role -> lane, per team (carry and hard support in the safe lane)
	[RAD] = { K.LANE_BOT, K.LANE_MID, K.LANE_TOP, K.LANE_TOP, K.LANE_BOT },
	[DIRE] = { K.LANE_TOP, K.LANE_MID, K.LANE_BOT, K.LANE_BOT, K.LANE_TOP },
}

-- cfg: seed, radiant = { hero names by role }, dire = { ... }, humans = { [pid] = true }
function Mock.newWorld(cfg)
	restoreUnitClass()
	local W = { time = -90, state = K.GAME_STATE_HERO_SELECTION, rng = newRng(cfg.seed or 1), scriptRng = newRng((cfg.seed or 1) * 7 + 3),
		heroes = {}, byPid = {}, players = { [RAD] = {}, [DIRE] = {} }, picks = {}, selected = {},
		towers = { [RAD] = {}, [DIRE] = {} }, barracks = { [RAD] = {}, [DIRE] = {} }, towerList = {}, barracksList = {},
		ancient = {}, creeps = {}, front = { [K.LANE_TOP] = 0.5, [K.LANE_MID] = 0.5, [K.LANE_BOT] = 0.5 },
		roshanKill = 0, roshanKills = 0, castable = true, kills = {}, deaths = {}, assists = {}, human = cfg.humans or {},
		mode = cfg.gameMode or K.GAMEMODE_AP, waveAt = -1000, neutralMinute = -1, campEmpty = {}, cfg = cfg }
	for i = 0, 9 do
		local team = i < 5 and RAD or DIRE
		W.players[team][#W.players[team] + 1] = i
		W.kills[i], W.deaths[i], W.assists[i] = 0, 0, 0
		if W.human[i] then W.selected[i] = cfg.human_hero or "npc_dota_hero_sniper" end    -- the person has picked
	end
	for _, team in ipairs({ RAD, DIRE }) do
		local side = team == RAD and "goodguys" or "badguys"
		for id = 0, 10 do
			local loc
			if id <= 8 then loc = alongTeam(team, TOWER_AT[id][1], TOWER_AT[id][2])
			else loc = ANCIENT_LOC[team] + Vector(id == 9 and -250 or 250, id == 9 and 250 or -250, 0) end
			local t = newUnit("tower", "npc_dota_" .. side .. "_" .. TOWER_NAME[id], team, loc, id <= 2 and 1800 or 2500)
			t._towerId = id
			W.towers[team][id] = t
			W.towerList[#W.towerList + 1] = t
		end
		for id = 0, 5 do
			local lane = id <= 1 and K.LANE_TOP or id <= 3 and K.LANE_MID or K.LANE_BOT
			local b = newUnit("barracks", "npc_dota_" .. side .. (id % 2 == 0 and "_melee_rax_" or "_range_rax_") .. (id <= 1 and "top" or id <= 3 and "mid" or "bot"),
				team, alongTeam(team, lane, 0.08) + Vector(id % 2 == 0 and 120 or -120, 0, 0), 2200)
			W.barracks[team][id] = b
			W.barracksList[#W.barracksList + 1] = b
		end
		W.ancient[team] = newUnit("ancient", "npc_dota_" .. side .. "_fort", team, ANCIENT_LOC[team], 4500)
	end
	W.roshan = newUnit("neutral", "npc_dota_roshan", K.TEAM_NEUTRAL, ROSHAN_LOC, 6000)
	W.intended = { [RAD] = cfg.radiant, [DIRE] = cfg.dire }
	World = W
	Mock.World = W
	return W
end

function Mock.setWorld(W) World = W Mock.World = W end

-- Put the ten heroes on the map (after hero selection). names: pid -> hero name; roles: pid -> 1..5
function Mock.spawnHeroes(W, names, roles)
	for pid = 0, 9 do
		local team = pid < 5 and RAD or DIRE
		local name = names[pid]
		local spec = HEROES[name] or { 150, 0, {} }
		local h = newUnit("hero", name, team, FOUNTAIN[team], 600)
		h._pid, h._role, h._range, h._attr = pid, roles[pid], spec[1], spec[2]
		h._lane = ROLE_LANE[team][roles[pid]] or K.LANE_MID
		h._mana, h._maxMana, h._gold, h._netWorth, h._damage = 300, 300, 600, 600, 55
		h._human = W.human[pid] == true
		h._items = {}
		h._items[15] = newAbility(h, "item_tpscroll", 15, true)
		h._items[0] = newAbility(h, "item_tango", 0, true)
		h._items[1] = newAbility(h, "item_branches", 1, true)
		local byName, bySlot = {}, {}
		for i, an in ipairs(spec[3]) do
			local a = newAbility(h, an, i - 1, false)
			if i == 3 then a._passive = true end
			bySlot[i - 1] = a
			byName[an] = a
		end
		for i = 1, 8 do                                   -- eight talents, in the slots after the abilities
			local a = newAbility(h, "special_bonus_unique_" .. name:sub(15) .. "_" .. i, 5 + i, false)
			bySlot[5 + i] = a
			byName[a._name] = a
		end
		h._abilities = { byName = byName, bySlot = bySlot, prefix = name:sub(15) .. "_" }
		W.heroes[#W.heroes + 1] = h
		W.byPid[pid] = h
		W.selected[pid] = name
	end
end

local function spawnWave(W)
	for i = #W.creeps, 1, -1 do                 -- the previous wave is gone
		local c = W.creeps[i]
		if c._kind == "creep" then
			c._alive, c._gone = false, true
			table.remove(W.creeps, i)
		end
	end
	for lane, a in pairs(W.front) do
		local mid = alongRadiant(lane, a)
		for _, team in ipairs({ RAD, DIRE }) do
			local side = team == RAD and "goodguys" or "badguys"
			for n = 1, 4 do
				local c = newUnit("creep", "npc_dota_creep_" .. side .. (n == 4 and "_ranged" or "_melee"), team,
					mid + Vector((W.rng() - 0.5) * 300, (W.rng() - 0.5) * 300, 0), n == 4 and 300 or 550)
				c._hp = max(1, floor(c._maxHp * W.rng()))
				c._lane = lane
				W.creeps[#W.creeps + 1] = c
			end
		end
	end
end

local function spawnNeutrals(W)
	for i = #W.creeps, 1, -1 do
		if W.creeps[i]._kind == "neutral" and W.creeps[i] ~= W.roshan then
			W.creeps[i]._alive, W.creeps[i]._gone = false, true
			table.remove(W.creeps, i)
		end
	end
	for idx, camp in ipairs(CAMPS) do
		if not W.campEmpty[idx] then
			for n = 1, 3 do
				local c = newUnit("neutral", "npc_dota_neutral_" .. camp[2] .. "_" .. n, K.TEAM_NEUTRAL,
					camp[3] + Vector((n - 2) * 90, (W.rng() - 0.5) * 120, 0), camp[2] == "ancient" and 1400 or 700)
				c._ancient = camp[2] == "ancient"
				W.creeps[#W.creeps + 1] = c
			end
		end
	end
end

local function levelAt(t, role)
	local perMin = role <= 3 and 0.62 or 0.5
	return max(1, min(30, 1 + floor(max(0, t) / 60 * perMin)))
end

-- Where a hero stands when nothing has pinned it: its lane during the lanes, then somewhere new each minute.
local function place(W, h)
	if h._pinUntil ~= nil and W.time < h._pinUntil then return end
	local r = W.rng
	if W.time < 600 then
		h._loc = alongTeam(h._team, h._lane, (h._team == RAD and W.front[h._lane] or 1 - W.front[h._lane]) - 0.03) + Vector((r() - 0.5) * 400, (r() - 0.5) * 400, 0)
		return
	end
	local minute = floor(W.time / 60)
	if h._spotMinute ~= minute then
		h._spotMinute = minute
		local roll = r()
		if roll < 0.5 then
			local lane = 1 + floor(r() * 3)
			h._spot = alongTeam(h._team, lane, (h._team == RAD and W.front[lane] or 1 - W.front[lane]) - 0.03)
		elseif roll < 0.8 then
			local own = {}
			for _, c in ipairs(CAMPS) do if c[1] == h._team then own[#own + 1] = c[3] end end
			h._spot = own[1 + floor(r() * #own)]
		elseif roll < 0.9 then
			h._spot = ROSHAN_LOC
		else
			h._spot = FOUNTAIN[h._team]
		end
	end
	h._loc = h._spot + Vector((r() - 0.5) * 500, (r() - 0.5) * 500, 0)
end

-- A hero that is not in the world (for asking kuro/builds.lua about heroes the ten-hero game does not have):
-- abilities = { three basic names, the ultimate }, talents = eight names (tier 1 left, tier 1 right, ...).
function Mock.looseHero(name, team, pid, abilities, talents)
	local h = newUnit("hero", name, team, FOUNTAIN[team], 600)
	h._pid, h._role, h._items = pid, 1, {}
	local byName, bySlot = {}, {}
	local slots = { [0] = abilities[1], abilities[2], abilities[3], "generic_hidden", "generic_hidden", abilities[4] }
	for slot = 0, 5 do
		local a = newAbility(h, slots[slot], slot, false)
		bySlot[slot] = a
		byName[slots[slot]] = a
	end
	for i = 1, 8 do
		local a = newAbility(h, talents[i], 5 + i, false)
		a._talent = true
		bySlot[5 + i] = a
		byName[talents[i]] = a
	end
	h._abilities = { byName = byName, bySlot = bySlot }
	return h
end

function Mock.kill(W, h, by)
	if not h._alive then return end
	h._alive, h._hp = false, 0
	h._respawnAt = W.time + (RESPAWN[h._level] or 100)
	h._loc = FOUNTAIN[h._team]
	W.deaths[h._pid] = W.deaths[h._pid] + 1
	if by ~= nil then W.kills[by._pid] = W.kills[by._pid] + 1 end
	if h._aegis then                                   -- the Aegis is used up: back in a few seconds
		h._aegis = false
		h._items[5] = nil
		h._respawnAt = W.time + 5
	end
end
function Mock.respawn(W, h)
	h._alive, h._hp, h._respawnAt, h._loc = true, h._maxHp, nil, FOUNTAIN[h._team]
	h._pinUntil, h._hpFracUntil = nil, nil
end
function Mock.giveAegis(W, h)
	for _, o in ipairs(W.heroes) do
		if o._aegis then o._aegis = false o._items[5] = nil end
	end
	h._aegis, h._aegisAt = true, W.time
	h._items[5] = newAbility(h, "item_aegis", 5, true)
end

-- advance the clock and everything that follows from it
function Mock.touch(W) W.stamp = (W.stamp or 0) + 1 end
function Mock.step(W, dt)
	W.stamp = (W.stamp or 0) + 1
	W.time = W.time + dt
	local t = W.time
	if t >= 0 then W.state = K.GAME_STATE_GAME_IN_PROGRESS elseif W.state ~= K.GAME_STATE_HERO_SELECTION then W.state = K.GAME_STATE_PRE_GAME end
	for _, h in ipairs(W.heroes) do
		h._level = h._levelFix or levelAt(t, h._role)
		h._maxHp = 500 + 110 * h._level
		h._maxMana = 250 + 60 * h._level
		h._netWorth = 600 + floor(max(0, t) / 60 * (h._role <= 3 and 520 or 280))
		h._lastHits = floor(max(0, t) / 60 * (h._role <= 3 and 6 or 1))
		h._damage = 50 + 6 * h._level
		if not h._alive and h._respawnAt ~= nil and t >= h._respawnAt then Mock.respawn(W, h) end
		if h._alive then
			if h._hpFracUntil ~= nil and t < h._hpFracUntil then h._hp = max(1, floor(h._maxHp * h._hpFrac))
			else h._hp, h._hpFracUntil = h._maxHp, nil end
			h._mana = h._maxMana
			place(W, h)
		end
		if h._aegis and t - h._aegisAt > 300 then h._aegis = false h._items[5] = nil end      -- it expires after five minutes
	end
	if t >= 0 and t - W.waveAt >= 30 then
		W.waveAt = t - (t % 30)
		spawnWave(W)
	end
	local minute = floor(t / 60)
	if t >= 60 and minute ~= W.neutralMinute then
		W.neutralMinute = minute
		W.campEmpty = {}
		spawnNeutrals(W)
	end
	local rAlive = W.roshanKill <= 0 or t - W.roshanKill > 11 * 60
	W.roshan._alive = rAlive
	W.roshan._hp = rAlive and W.roshan._maxHp or 0
end

-- LuaJIT's bit library for plain Lua 5.1 (32-bit, the operations Open Hyper AI uses)
do
	local function norm(x) x = x % 4294967296 if x >= 2147483648 then x = x - 4294967296 end return x end
	local function op(f)
		return function(a, b, ...)
			a, b = a % 4294967296, (b or 0) % 4294967296
			local r, p = 0, 1
			for _ = 1, 32 do
				local x, y = a % 2, b % 2
				if f(x, y) then r = r + p end
				a, b, p = (a - x) / 2, (b - y) / 2, p * 2
			end
			if select("#", ...) > 0 then return Mock.bit[f == Mock._and and "band" or f == Mock._or and "bor" or "bxor"](norm(r), ...) end
			return norm(r)
		end
	end
	Mock._and = function(x, y) return x == 1 and y == 1 end
	Mock._or = function(x, y) return x == 1 or y == 1 end
	Mock._xor = function(x, y) return x ~= y end
	Mock.bit = { band = nil, bor = nil, bxor = nil }
	Mock.bit.band, Mock.bit.bor, Mock.bit.bxor = op(Mock._and), op(Mock._or), op(Mock._xor)
	Mock.bit.bnot = function(a) return norm(4294967295 - (a % 4294967296)) end
	Mock.bit.lshift = function(a, n) return norm((a % 4294967296) * 2 ^ (n % 32)) end
	Mock.bit.rshift = function(a, n) return norm(floor((a % 4294967296) / 2 ^ (n % 32))) end
	Mock.bit.tobit = norm
end

-- --------------------------------------------------------------------------------------------- global API for one team
-- real global API names this mock answers with a constant (every call is counted)
local GLOBAL_CONSTANTS = {
	GetHeightLevel = 1, IsLocationPassable = true, IsRadiusVisible = true,
	GetGlyphCooldown = 0, GetNumCouriers = 0, GetCourier = "nil", GetCourierState = 1, IsCourierAvailable = false,
	IsFlyingCourier = true, GetDroppedItemList = "list", GetIncomingTeleports = "list", GetLinearProjectiles = "list",
	GetLinearProjectileByHandle = "nil", GetAvoidanceZones = "list", AddAvoidanceZone = 0, RemoveAvoidanceZone = "nil",
	GetAllTrees = "list", GetTreeLocation = "origin", GetRuneStatus = 0, GetRuneType = -1, GetRuneTimeSinceSeen = 0,
	GetRuneSpawnLocation = "origin", GetShopLocation = "origin", GetShrine = "nil", GetShrineCooldown = 0, IsShrineHealing = false,
	GetItemComponents = "list", IsItemPurchasedFromSecretShop = false,
	IsItemPurchasedFromSideShop = false, GetDefendLaneDesire = 0, GetPushLaneDesire = 0, GetFarmLaneDesire = 0,
	GetRoamDesire = 0, GetRoamTarget = "nil", GetRoshanDesire = 0, GetWorldBounds = "bounds", GetHeroPickState = 1,
	GetCMPhaseTimeRemaining = 0, IsInCMBanPhase = false, IsInCMPickPhase = false, GetCMCaptain = -1, IsCMPickedHero = false,
	IsCMBannedHero = false, SetCMCaptain = "nil", CMBanHero = "nil", CMPickHero = "nil",
	InstallDamageCallback = "nil",
	InstallCastCallback = "nil", InstallCourierDeathCallback = "nil", InstallRoshanDeathCallback = "nil",
	InstallRuneSpawnCallback = "nil", InstallTowerDeathCallback = "nil", InstallBarracksDeathCallback = "nil",
	InstallAncientDeathCallback = "nil", InstallHPChangeCallback = "nil", InstallOutpostCallback = "nil", InstallTeamPlayerCallback = "nil",
	DebugDrawCircle = "nil", DebugDrawLine = "nil", DebugDrawText = "nil", DebugPause = "nil",
	GetUnitPotentialValue = 0, GetBotAbilityByHandle = "nil", GetBotByHandle = "nil", IsTeamPlayer = true,
	GetDroppedItems = "list", GetLaneFrontProgress = 0.5, GetTowerAttackTarget = "nil",
	GetTimeOfDay = 0.3, GetItemDamage = 0, GetTeamPlayerCount = 5, GetOutposts = "list", GetWatchers = "list",
	SetNextItemPurchaseValue = "nil", GetPlayerName = "bot",
}
Mock.GLOBAL_CONSTANTS = GLOBAL_CONSTANTS

local NATIVE = { "assert", "error", "ipairs", "next", "pairs", "pcall", "print", "rawequal", "rawget", "rawset", "select",
	"setmetatable", "getmetatable", "tonumber", "tostring", "type", "unpack", "xpcall", "string", "table", "math", "os", "io",
	"coroutine", "debug", "collectgarbage", "getfenv", "setfenv", "loadstring", "load", "newproxy", "gcinfo", "bit", "jit", "_VERSION" }
-- names a script may probe that are not part of the bot API: reading them is not a finding
Mock.optional_globals = { CreateHTTPRequest = true, CreateHTTPRequestScriptVM = true, CreateRemoteHTTPRequest = true }

function Mock.newTeamEnv(W, team)
	local G = {}
	for _, n in ipairs(NATIVE) do G[n] = _G[n] end
	G._G = G
	G.math = setmetatable({}, { __index = math })       -- scripts may add to these; keep each team's copy apart
	G.string, G.table = string, setmetatable({}, { __index = table })
	for k, v in pairs(K) do G[k] = v end
	G.Vector = Vector
	G.CDOTA_Bot_Script = Unit            -- the unit class (both teams see the same one here; in Dota each team has its own VM)
	G.CDOTABaseAbility_BotScript = Ability
	if G.bit == nil then G.bit = Mock.bit end       -- Dota runs LuaJIT, which has `bit`; plain Lua 5.1 does not
	local other = team == RAD and DIRE or RAD
	local rnd = W.scriptRng

	function G.GetBot() return W.current end
	function G.GetTeam() return team end
	function G.GetOpposingTeam() return other end
	function G.GetScriptDirectory() return "bots" end
	function G.DotaTime() return W.time end
	function G.GameTime() return W.time + 90 end
	function G.RealTime() return W.time + 120 end
	function G.GetGameState() return W.state end
	function G.GetGameStateTimeRemaining() return max(0, -W.time) end
	function G.GetGameMode() return W.mode end
	function G.GetTeamPlayers(t)
		local out = {}
		for i, pid in ipairs(W.players[t] or {}) do out[i] = pid end
		return out
	end
	function G.GetTeamMember(i) return W.byPid[W.players[team][i] or -1] end
	function G.GetTeamForPlayer(pid) if pid == nil or pid < 0 or pid > 9 then return K.TEAM_NONE end return pid < 5 and RAD or DIRE end
	function G.IsPlayerBot(pid) return pid ~= nil and pid >= 0 and pid <= 9 and not W.human[pid] end
	-- chat: the callback is kept so a test can type into chat (W.chat(pid, text))
	function G.InstallChatCallback(f) W.chat_cbs = W.chat_cbs or {}; table.insert(W.chat_cbs, f) end
	function G.IsHeroAlive(pid) local h = W.byPid[pid] return h ~= nil and h._alive end
	function G.GetSelectedHeroName(pid) return W.selected[pid] or "" end
	function G.SelectHero(pid, name)
		W.picks[#W.picks + 1] = { pid, name }
		W.selected[pid] = name
	end
	function G.IsPlayerInHeroSelectionControl(pid) return (W.selected[pid] or "") == "" end
	function G.GetHeroKills(pid) return W.kills[pid] or 0 end
	function G.GetHeroDeaths(pid) return W.deaths[pid] or 0 end
	function G.GetHeroAssists(pid) return W.assists[pid] or 0 end
	function G.GetHeroLevel(pid) local h = W.byPid[pid] return h and h._level or 1 end
	function G.GetTower(t, id) local u = W.towers[t] and W.towers[t][id] if u ~= nil and u._gone then return nil end return u end
	function G.GetBarracks(t, id) local u = W.barracks[t] and W.barracks[t][id] if u ~= nil and u._gone then return nil end return u end
	function G.GetAncient(t) return W.ancient[t] end
	function G.GetLaneFrontAmount(t, lane, ignoreTowers)
		local a = W.front[lane]
		if a == nil then return 0 end
		return t == RAD and a or 1 - a
	end
	function G.GetLaneFrontLocation(t, lane, delta)
		local a = W.front[lane]
		if a == nil then return Vector(0, 0, 0) end
		a = t == RAD and a or 1 - a
		return alongTeam(t, lane, a + (delta or 0) / (PATH_LEN[lane] or 1))
	end
	function G.GetLocationAlongLane(lane, a) return alongTeam(team, lane, a) end
	function G.GetAmountAlongLane(lane, loc)
		local a, d = amountAlong(team, lane, loc)
		return { amount = a, distance = d }
	end
	function G.GetUnitToUnitDistance(a, b) return dist(a._loc, b._loc) end
	function G.GetUnitToUnitDistanceSqr(a, b) local d = dist(a._loc, b._loc) return d * d end
	function G.GetUnitToLocationDistance(a, loc) return dist(a._loc, loc) end
	function G.GetUnitToLocationDistanceSqr(a, loc) local d = dist(a._loc, loc) return d * d end
	function G.PointToLineDistance(a, b, p)
		local abx, aby = b.x - a.x, b.y - a.y
		local l2 = abx * abx + aby * aby
		local f = l2 > 0 and ((p.x - a.x) * abx + (p.y - a.y) * aby) / l2 or 0
		local c = Vector(a.x + abx * max(0, min(1, f)), a.y + aby * max(0, min(1, f)), 0)
		return { closest_point = c, within = f >= 0 and f <= 1, distance = dist(p, c) }
	end
	function G.GetRoshanKillTime() return W.roshanKill end
	-- this team sees a point when one of its living heroes is within 1200 of it (W.allVisible: everywhere)
	function G.IsLocationVisible(loc)
		if W.allVisible then return true end
		if loc == nil then return false end
		for _, h in ipairs(W.heroes) do
			if h._team == team and h._alive and dist(h._loc, loc) < 1200 then return true end
		end
		return false
	end
	-- where an enemy hero was last seen by this team, and how long ago (0 while it is in sight)
	function G.GetHeroLastSeenInfo(pid)
		local h = W.byPid[pid]
		if h == nil or h._team == team then return {} end
		if h._hidden then return { { location = h._seenLoc or h._loc, time_since_seen = W.time - (h._hiddenAt or W.time) } } end
		return { { location = h._loc, time_since_seen = 0 } }
	end
	function G.GetItemStockCount(name) return (W.stock and W.stock[name]) or 1 end
	function G.GetItemCost(name) return (W.cost and W.cost[name]) or 500 end
	function G.GetNeutralSpawners()
		local out = {}
		for i, c in ipairs(CAMPS) do out[i] = { idx = i, team = c[1], type = c[2], location = c[3], speed = "normal", min = c[3], max = c[3] } end
		return out
	end
	local listStamp, listCache = nil, {}
	function G.GetUnitList(kind)
		-- built once per frame and kind; callers get their own copy
		if listStamp ~= W.stamp then listStamp, listCache = W.stamp, {} end
		local have = listCache[kind]
		if have ~= nil then
			local copy = {}
			for i = 1, #have do copy[i] = have[i] end
			return copy
		end
		local out = {}
		listCache[kind] = out
		local function add(list, pred) for _, u in ipairs(list) do if not u._gone and pred(u) then out[#out + 1] = u end end end
		local mine = function(u) return u._team == team end
		local theirs = function(u) return u._team == other and u._alive and not u._hidden end
		if kind == K.UNIT_LIST_ALLIED_HEROES then add(W.heroes, mine)
		elseif kind == K.UNIT_LIST_ENEMY_HEROES then add(W.heroes, theirs)
		elseif kind == K.UNIT_LIST_ALLIED_CREEPS then add(W.creeps, function(u) return u._team == team and u._alive end)
		elseif kind == K.UNIT_LIST_ENEMY_CREEPS then add(W.creeps, function(u) return u._team == other and u._alive end)
		elseif kind == K.UNIT_LIST_NEUTRAL_CREEPS then add(W.creeps, function(u) return u._kind == "neutral" and u._alive end)
		elseif kind == K.UNIT_LIST_ALLIED_BUILDINGS then add(W.towerList, mine) add(W.barracksList, mine) out[#out + 1] = W.ancient[team]
		elseif kind == K.UNIT_LIST_ENEMY_BUILDINGS then add(W.towerList, theirs) add(W.barracksList, theirs) out[#out + 1] = W.ancient[other]
		elseif kind == K.UNIT_LIST_ALLIES then add(W.heroes, mine) add(W.creeps, function(u) return u._team == team and u._alive end)
		elseif kind == K.UNIT_LIST_ENEMIES then add(W.heroes, theirs) add(W.creeps, function(u) return u._team == other and u._alive end)
		elseif kind == K.UNIT_LIST_ALL then
			add(W.heroes, function(u) return u._team == team or u._alive end)
			add(W.creeps, function(u) return u._alive end)
		end
		local copy = {}
		for i = 1, #out do copy[i] = out[i] end
		return copy
	end
	function G.RandomFloat(a, b) return a + (b - a) * rnd() end
	function G.RandomInt(a, b) return a + floor((b - a + 1) * rnd() * 0.999999) end
	function G.RandomVector(len) local ang = rnd() * 6.283185 return Vector(math.cos(ang) * len, math.sin(ang) * len, 0) end
	function G.RollPercentage(p) return rnd() * 100 < p end
	function G.Min(a, b) return a < b and a or b end
	function G.Max(a, b) return a > b and a or b end
	function G.Clamp(v, a, b) return v < a and a or (v > b and b or v) end
	function G.RemapVal(v, a, b, c, d) if a == b then return v >= b and d or c end return c + (d - c) * (v - a) / (b - a) end
	function G.RemapValClamped(v, a, b, c, d)
		if a == b then return v >= b and d or c end
		local f = (v - a) / (b - a)
		f = f < 0 and 0 or (f > 1 and 1 or f)
		return c + (d - c) * f
	end
	local scriptPrint = W.cfg.echo and print or function() Diag.prints = Diag.prints + 1 end
	function G.print(...)
		Diag.prints = Diag.prints + 1
		local first = ...
		if type(first) == "string" and first:sub(1, 12) == "[KUROLADDER]" and #Diag.lines < 300 then Diag.lines[#Diag.lines + 1] = first end
		if W.cfg.echo then print(...) end
	end

	for name, v in pairs(GLOBAL_CONSTANTS) do
		G[name] = function(a1)
			constantCall(name)
			if v == "nil" then return nil end
			if v == "list" then return {} end
			if v == "origin" then return Vector(0, 0, 0) end
			if v == "bounds" then return { -8288, -8288, 8288, 8288 } end
			if v == "seen" then return {} end
			return v
		end
	end

	-- a name nobody defined: nil, as in Lua, and written down with the line that read it
	setmetatable(G, { __index = function(_, k)
		if type(k) == "string" and not Mock.optional_globals[k] then noteUnknown(Diag.unknown_globals, k, 2) end
		return nil
	end })
	return G
end

return Mock
