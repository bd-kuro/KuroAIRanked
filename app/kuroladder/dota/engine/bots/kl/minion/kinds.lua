-- KuroLadder engine, minion layer: what a controlled unit is. Every unit a bot controls (illusions, summons,
-- dominated creeps, wards that are units, the hero-like units that run their own bot script) is put in one kind,
-- and the kind says how a player uses it: who it hits, whether it may be sent away on its own (split-push, farm,
-- scout), and which of its spells are worth what.
--
-- Names are the game's internal unit names (7.42a). Summons are matched by a part of the name because the game
-- numbers them by level (npc_dota_lycan_wolf1..6, npc_dota_beastmaster_boar_1..4, npc_dota_lone_druid_bear1..4,
-- npc_dota_visage_familiar1..3, npc_dota_warlock_golem_1..3, npc_dota_brewmaster_earth_1..3 ...).
-- GUESS (unverified in the client): the exact spelling of the 7.42 Beastmaster hawk/raptor and Thunderhide units,
-- the Brewmaster Void spirit and Warlock's minor imps; each is matched loosely ("raptor", "hawk", "thunderhide",
-- "brewmaster_void", "imp").
local M = {}

-- kind -> how the layer plays it
--   split   may be sent away from the hero to push / farm a lane or camp of its own
--   scout   may be sent to a vision spot
--   heroes  prefers hero targets in a fight (a slow on attack, a root, a disable)
--   ranged  stands behind the front line
--   static  cannot move (attacking wards, Ice Spire)
--   front   walks in first (a tank)
--   leash   how far from the hero it fights by default
M.KIND = {
	illusion   = { split = true, scout = true, leash = 1300 },
	wolf       = { split = true, scout = true, heroes = true, leash = 1400 },           -- invisible after 2 s still (7.42)
	boar       = { heroes = true, leash = 1300 },                                       -- slow on attack
	hawk       = { scout = true, leash = 2500, flying = true },
	brute      = { front = true, leash = 1300 },                                        -- golem, thunderhide, treants
	swarm      = { split = true, leash = 1500 },                                        -- spiderlings, spiderites
	eidolon    = { split = true, ranged = true, leash = 1400 },
	familiar   = { scout = true, heroes = true, leash = 1800, flying = true },
	imp        = { heroes = true, leash = 1600 },                                       -- explodes on death: run into heroes
	creep      = { split = true, leash = 1400 },                                        -- dominated / persuaded neutrals
	skeleton   = { leash = 1300 },
	spirit     = { ranged = true, leash = 1300 },                                       -- forged spirits
	brew_earth = { front = true, leash = 99999 },
	brew_storm = { ranged = true, leash = 99999 },
	brew_fire  = { heroes = true, leash = 99999 },
	brew_void  = { leash = 99999 },
	sigil      = { leash = 1600, flying = true },                                       -- follows the enemy it slows
	healward   = { leash = 900 },
	ward       = { static = true },                                                     -- serpent, plague, death ward: they shoot
	static     = { static = true },                                                     -- nether ward, Ice Spire: nothing to order
	skip       = { skip = true },                                                       -- autonomous (zombies, tombstone, sun)
	fighter    = { leash = 1300 },                                                      -- anything else that walks and hits
	-- hero-like units with a bot script of their own (or, failing that, given to MinionThink)
	bear       = { sub = true },
	tempest    = { sub = true },
	clone      = { sub = true },
}

-- name patterns, first match wins (plain find)
M.PATTERNS = {
	{ "lone_druid_bear", "bear" },
	{ "lycan_wolf", "wolf" },
	{ "beastmaster_boar", "boar" }, { "beastmaster_greater_boar", "boar" }, { "razorback", "boar" },
	{ "beastmaster_hawk", "hawk" }, { "raptor", "hawk" },
	{ "thunderhide", "brute" },
	{ "broodmother_spiderling", "swarm" }, { "broodmother_spiderite", "swarm" },
	{ "eidolon", "eidolon" },
	{ "visage_familiar", "familiar" },
	{ "warlock_golem", "brute" },
	{ "warlock_minor_imp", "imp" }, { "warlock_imp", "imp" },
	{ "brewmaster_earth", "brew_earth" }, { "brewmaster_storm", "brew_storm" }, { "brewmaster_fire", "brew_fire" },
	{ "brewmaster_void", "brew_void" },
	{ "furion_treant", "brute" },
	{ "invoker_forged_spirit", "spirit" },
	{ "dark_troll_warlord_skeleton", "skeleton" },
	{ "tusk_frozen_sigil", "sigil" },
	{ "lich_ice_spire", "static" },
	{ "juggernaut_healing_ward", "healward" },
	{ "shadow_shaman_ward", "ward" }, { "venomancer_plague_ward", "ward" }, { "witch_doctor_death_ward", "ward" },
	{ "pugna_nether_ward", "static" },
	{ "observer_wards", "skip" }, { "sentry_wards", "skip" },
	{ "undying_zombie", "skip" }, { "unit_tombstone", "skip" }, { "phoenix_sun", "skip" },
	{ "npc_dota_neutral_", "creep" },
	{ "npc_dota_creep_", "creep" },                                                     -- a dominated lane creep
}

local function index(u, f) return u[f] end
local function call(u, f, ...)
	if u == nil then return nil end
	local okI, fn = pcall(index, u, f)
	if not okI or type(fn) ~= "function" then return nil end
	local ok, v = pcall(fn, u, ...)
	if ok then return v end
	return nil
end
M.call = call

-- The kind of a unit: "illusion", "wolf", ..., and its row from M.KIND. Cached on the handle.
-- `decl` is the owner hero module's H.units (a hero module may name its own units and their kind).
function M.Of(unit, decl)
	local k = unit.klKind
	if k ~= nil then return k, M.KIND[k] or M.KIND.fighter end
	local name = call(unit, "GetUnitName") or ""
	if type(decl) == "table" then
		for pat, d in pairs(decl) do
			if type(pat) == "string" and name:find(pat, 1, true) and type(d) == "table" and M.KIND[d.kind or ""] ~= nil then
				k = d.kind
				break
			end
		end
	end
	if k == nil and call(unit, "HasModifier", "modifier_arc_warden_tempest_double") == true then k = "tempest" end
	if k == nil and call(unit, "IsIllusion") == true then k = "illusion" end
	if k == nil then
		for _, p in ipairs(M.PATTERNS) do
			if name:find(p[1], 1, true) then k = p[2] break end
		end
	end
	if k == nil and name:sub(1, 14) == "npc_dota_hero_" and call(unit, "IsHero") == true then k = "clone" end
	if k == nil then k = "fighter" end
	unit.klKind = k
	return k, M.KIND[k]
end

-- What a unit's spells are for. use:
--   disable  stun / root / hex / cyclone on an enemy hero (channels first, chained with the team's other disables)
--   nuke     damage on an enemy hero (or several creeps while farming)
--   aoe      no-target or ground area that hurts / slows enemies around
--   heal     an ally hero that is hurt
--   buff     an ally hero (or the hero) in a fight or being hit
--   save     pushes / hides an enemy that is on a hurt ally (Hurricane, Cyclone on a diver)
--   purge    slow / dispel an enemy hero that is running or buffed
--   burn     mana burn
--   disarm   on the enemy right-clicker
--   summon   more units (fight or farm)
--   escape   the unit itself runs (Wind Walk, Hightail)
--   dispel   ground dispel (Storm's Dispel Magic: kills enemy illusions and summons, frees allies)
--   tower    on an enemy building while pushing
--   pull     drags an enemy (Fire spirit's Pull, the bear's Fetch)
--   manual   only a hero module or the layer's kind logic casts it (Stone Form, Return, perch)
--   skip     never
-- shape: "target" | "point" | "self" (the live ability's behaviour wins when the API answers), radius, delay (s
-- before it lands), pierce (through spell immunity). GUESS marks a purpose read from the name and tooltip only
-- (the neutral creeps' spells are not in kl/data/abilities.lua; their names are, from kl/data/units.lua).
M.SPELLS = {
	-- neutral creeps (dominated, persuaded, enchanted)
	centaur_khan_war_stomp = { use = "disable", shape = "self", radius = 250 },                 -- GUESS radius
	big_thunder_lizard_slam = { use = "aoe", shape = "self", radius = 300 },                    -- GUESS
	big_thunder_lizard_frenzy = { use = "buff", shape = "target" },                             -- GUESS
	polar_furbolg_ursa_warrior_thunder_clap = { use = "aoe", shape = "self", radius = 300 },    -- GUESS
	spawnlord_master_stomp = { use = "disable", shape = "self", radius = 300 },                 -- GUESS
	spawnlord_master_freeze = { use = "disable", shape = "target" },                            -- GUESS
	eimermole_miners_slam = { use = "aoe", shape = "self", radius = 250 },                      -- GUESS
	giant_wolf_intimidate = { use = "aoe", shape = "self", radius = 300 },                      -- GUESS
	mud_golem_hurl_boulder = { use = "disable", shape = "target" },
	mud_golem_hurl_big_boulder = { use = "disable", shape = "target" },
	dark_troll_warlord_ensnare = { use = "disable", shape = "target" },
	dark_troll_warlord_raise_dead = { use = "summon", shape = "self" },
	satyr_trickster_purge = { use = "purge", shape = "target" },
	satyr_soulstealer_mana_burn = { use = "burn", shape = "target" },
	satyr_hellcaller_shockwave = { use = "nuke", shape = "point", farm = 3 },
	harpy_storm_chain_lightning = { use = "nuke", shape = "target", farm = 3 },
	ice_shaman_incendiary_bomb = { use = "tower", shape = "target" },                           -- GUESS (anti-building)
	kobold_disarm = { use = "disarm", shape = "target" },
	warpine_raider_seed_shot = { use = "nuke", shape = "target" },                              -- GUESS
	enraged_wildkin_hurricane = { use = "save", shape = "target" },
	enraged_wildkin_tornado = { use = "aoe", shape = "point", radius = 300 },                   -- GUESS
	black_dragon_fireball = { use = "nuke", shape = "point", farm = 3 },
	ogre_bruiser_ogre_smash = { use = "disable", shape = "point", radius = 200, delay = 1 },    -- GUESS delay
	ogre_magi_frost_armor = { use = "buff", shape = "target", every = 40 },
	forest_troll_high_priest_heal = { use = "heal", shape = "target" },
	fel_beast_haunt = { use = "nuke", shape = "target" },                                       -- GUESS
	frogmen_water_bubble_small = { use = "buff", shape = "target" },                            -- GUESS (ally bubble)
	frogmen_water_bubble_medium = { use = "buff", shape = "target" },                           -- GUESS
	frogmen_water_bubble_large = { use = "buff", shape = "target" },                            -- GUESS
	frogmen_arm_of_the_deep = { use = "nuke", shape = "point" },                                -- GUESS
	frogmen_tendrils_of_the_deep = { use = "disable", shape = "point", radius = 250 },           -- GUESS
	frogmen_congregation_of_the_deep = { use = "aoe", shape = "point", radius = 300 },          -- GUESS
	odobenus_blight = { use = "nuke", shape = "target" },                                       -- GUESS
	ogre_seal_flop = { use = "aoe", shape = "point", radius = 250 },                            -- GUESS
	radigull_eggstremism = { use = "nuke", shape = "point" },                                   -- GUESS
	harpy_scout_take_off = { use = "skip" }, mud_golem_rock_destroy = { use = "skip" },
	kobold_tunneler_prospecting = { use = "skip" },
	-- Brewmaster's spirits (7.42a data)
	brewmaster_earth_hurl_boulder = { use = "disable", shape = "target" },
	brewmaster_storm_cyclone = { use = "save", shape = "target", alsoDisable = true },
	brewmaster_storm_dispel_magic = { use = "dispel", shape = "point", radius = 600 },
	brewmaster_storm_wind_walk = { use = "escape", shape = "self" },
	brewmaster_fire_pull = { use = "pull", shape = "target" },        -- a vector cast in the client; the API casts it on the unit
	brewmaster_void_astral_pulse = { use = "aoe", shape = "self", radius = 500 },
	brewmaster_primal_split_cancel = { use = "skip" },
	-- Visage, Lycan, Beastmaster, Lone Druid's bear (the bear normally runs as its own bot: see minion/sub.lua)
	visage_summon_familiars_stone_form = { use = "manual" },
	lycan_summon_wolves_hightail = { use = "escape", shape = "self" },
	lycan_summon_wolves_hamstring = { use = "skip" },                 -- an autocast attack modifier: the game fires it
	beastmaster_hawk_dive = { use = "disable", shape = "target" },
	beastmaster_hawk_perch = { use = "manual" },
	beastmaster_summon_raptor_attack = { use = "disable", shape = "target", radius = 400 },
	lone_druid_spirit_bear_fetch = { use = "pull", shape = "target" },
	lone_druid_savage_roar_bear = { use = "save", shape = "self", radius = 375 },
	lone_druid_spirit_bear_return = { use = "manual" },
}

-- Purpose of an ability on a controlled unit: the owner hero module's declaration, the table above, else what the
-- data row says (tags and effects), else nil (unknown: not cast).
function M.SpellUse(name, row, decl)
	if type(decl) == "table" and type(decl[name]) == "table" then return decl[name] end
	local s = M.SPELLS[name]
	if s ~= nil then return s end
	if type(row) ~= "table" or row.behavior == "passive" or row.behavior == nil then return nil end
	local e = row.effect or {}
	local shape = (row.behavior == "target" and "target") or (row.behavior == "point" and "point") or "self"
	if row.team == "ally" or row.team == "self" then
		if e.heal ~= nil then return { use = "heal", shape = shape } end
		if row.team == "self" and (e.invis ~= nil or e.haste ~= nil) then return { use = "escape", shape = "self" } end
		return { use = "buff", shape = shape }
	end
	if e.stun or e.root or e.hex or e.cyclone or e.sleep or e.taunt or e.fear then
		return { use = "disable", shape = shape, pierce = row.pierce == true }
	end
	if e.summon or e.illusion then return { use = "summon", shape = shape } end
	if row.dmgType ~= nil or e.slow ~= nil then return { use = "nuke", shape = shape, pierce = row.pierce == true } end
	return nil
end

return M
