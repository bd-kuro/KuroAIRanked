"""Python side of the engine arena (kl_sim.lua): one Lua state per game, the engine loaded from the source tree
(engine/bots/kl) with kuro/skill.lua from the overlay and a lineup table standing in for game/Customize/general."""
import importlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(os.path.dirname(HERE))
ENGINE = os.path.join(DOTA, "engine")
OVERLAY = os.path.join(DOTA, "overlay")
RUNTIMES = ("luajit21", "lua51")
R, D = 2, 3

PRELUDE = r"""
local engine, overlay, sim = ...
package.path = engine .. "/?.lua;" .. overlay .. "/?.lua;" .. package.path
S = dofile(sim)
function knobs(t) for k, v in pairs(t) do Customize.KuroKnobs[k] = v end end
-- think functions: the brain directly
function brain_think(bot)
	if E.Active(bot) then
		Brain.Decide(bot)
		Brain.Act(bot)
	end
end
function load_engine()
	E = require("bots/kl/entry")
	Brain = require("bots/kl/brain")
	U = require("bots/kl/util")
	Rating = require("bots/kl/rating")
	World = require("bots/kl/world")
	Predict = require("bots/kl/predict")
	Attack = require("bots/kl/mech/attack")
	Cast = require("bots/kl/mech/cast")
	Fight = require("bots/kl/fight")
	Move = require("bots/kl/move")
	Threat = require("bots/kl/threat")
end
function ctx_of(bot) return S.as(bot, Brain.Context, bot) end
"""


class Arena:
    def __init__(self, kind="luajit21", mmr=8000, knobs=None, traits=None, engine="kl", lineup_id="L-arena", skill=None, perfect=False):
        mod = importlib.import_module("lupa." + kind)
        self.lua = mod.LuaRuntime(unpack_returned_tuples=True)
        self.kind = kind
        g = self.lua.globals()
        k = dict(knobs or {})
        if perfect:
            k["kl_perfect"] = 1
        cust = self.table({"KuroLineupId": lineup_id, "KuroSkill": skill or {"radiant": mmr, "dire": mmr}, "KuroKnobs": k,
                           "KuroEngine": engine})
        if traits:
            cust["KuroTraits"] = self.table(traits)
        g.Customize = cust
        self.lua.execute('package.preload["game/Customize/general"] = function() return Customize end')
        self.lua.eval("function(...) %s end" % PRELUDE)(ENGINE, OVERLAY, os.path.join(HERE, "kl_sim.lua"))
        self.S = g.S
        self.lua.execute("S.new({ offset = 0 })")
        self.lua.execute("load_engine()")

    def table(self, d):
        t = self.lua.eval("{}")
        if isinstance(d, dict):
            for key, v in d.items():
                t[key] = self.table(v) if isinstance(v, (dict, list, tuple)) else v
        else:
            for i, v in enumerate(d):
                t[i + 1] = self.table(v) if isinstance(v, (dict, list, tuple)) else v
        return t

    def run(self, code, *args):
        """Run Lua code (a chunk; `...` are the args); returns what it returns."""
        return self.lua.eval("function(...) %s end" % code)(*args)

    def W(self):
        return self.S.W

WAVES = r"""
-- lane creeps meeting at the middle of the map every 30 s, as in a real lane
-- GEOM (optional, set before the scene): distances along the lane from the middle (0, 0): towerR / towerD = where
-- each tier 1 stands (default 2970 each, the old arena), meet = where the waves meet (negative = toward Radiant).
-- The real map (review 14): a safe lane's tier 1s are about 5800 apart with the first waves meeting about 1300 in
-- front of the safe tier 1; the mid tier 1s are about 2900 apart.
local SQ = math.sqrt(2)
S.optional.GEOM = true
function lane_towers()
	local g = GEOM or {}
	local r, d = (g.towerR or 2970) / SQ, (g.towerD or 2970) / SQ
	towerR = S.tower({ team = TEAM_RADIANT, loc = { -r, -r } })
	towerD = S.tower({ team = TEAM_DIRE, loc = { d, d } })
end
function spawn_wave()
	local g = GEOM or {}
	local m = (g.meet or 0) / SQ
	for i = 1, 3 do
		S.creep({ team = TEAM_RADIANT, loc = { m - 2500 - i * 40, m - 2500 + i * 45 }, goal = Vector(4000, 4000, 0) })
		S.creep({ team = TEAM_DIRE, loc = { m + 2500 + i * 40, m + 2500 - i * 45 }, goal = Vector(-4000, -4000, 0) })
	end
	S.creep({ team = TEAM_RADIANT, loc = { m - 2750, m - 2750 }, goal = Vector(4000, 4000, 0), ranged = true })
	S.creep({ team = TEAM_DIRE, loc = { m + 2750, m + 2750 }, goal = Vector(-4000, -4000, 0), ranged = true })
end
function lane_minutes(minutes, think)
	local t0 = S.W.time
	local nextWave = t0
	if towerR == nil then lane_towers() end
	while S.W.time < t0 + minutes * 60 do
		if S.W.time >= nextWave then spawn_wave() nextWave = nextWave + 30 end
		S.frame(1 / 30, think or brain_think)
	end
	local died = 0
	for _, u in ipairs(S.W.units) do
		if u._kind == "creep" and u._team == TEAM_DIRE and not u._alive then died = died + 1 end
	end
	return died
end
"""

MIRROR = r"""
-- a mid lane from 0:00 with one engine hero a side (same rating unless told otherwise), ten minutes, respawns.
-- o: melee (both), ranged stats as a typical ranged mid; returns per side { lh, dn, deaths } at each minute asked.
function mirror_lane(o)
	S.W.time = 0
	S.W.respawn = o.respawn or 20
	S.W.front[LANE_MID] = Vector(0, 0, 0)
	lane_towers()
	local function mk(team, pid, s, melee)
		-- real heroes, so each side reads the other's kit from the same tables it knows its own from
		local def = { name = "npc_dota_hero_viper", team = team, pid = pid, loc = { s * 1700, s * 1700 }, hp = o.hp or 700, mana = 400,
			dmg = o.dmg or 56, dmgVar = 6, range = 575, ap = 0.33, spa = 1.6, projSpeed = 1200, pos = 2, level = 3, hpRegen = o.regen or 2.5, armor = 3,
			abilities = { { name = "viper_poison_attack", behavior = "target", range = 575, castPoint = 0.33, mana = 25, cd = 0, damage = 20 },
				{ name = "viper_nethertoxin", behavior = "point", range = 900, castPoint = 0.2, mana = 70, cd = 14, radius = 380, damage = 80 },
				{ name = "viper_corrosive_skin", behavior = "passive" } } }
		if melee then
			def.name, def.range, def.projSpeed, def.ap, def.hp = "npc_dota_hero_sven", 150, 0, 0.4, (o.hp or 700) + 100
			def.abilities = { { name = "sven_storm_bolt", behavior = "target", range = 600, castPoint = 0.3, mana = 110, cd = 18, damage = 80, stun = 1.4 },
				{ name = "sven_great_cleave", behavior = "passive" }, { name = "sven_warcry", behavior = "none", castPoint = 0.2, mana = 60, cd = 30 } }
		end
		return S.hero(def)
	end
	local a = mk(TEAM_RADIANT, 0, -1, o.melee or o.meleeA)
	local b = mk(TEAM_DIRE, 5, 1, o.melee or o.meleeB)
	local out = {}
	local nextWave, nextMark = 0, 1
	local marks = o.marks or { 5, 10 }
	while nextMark <= #marks do
		if S.W.time >= nextWave then spawn_wave() nextWave = nextWave + 30 end
		S.frame(1 / 30, brain_think)
		if S.W.time >= marks[nextMark] * 60 then
			out[nextMark] = { a._lastHits or 0, a._denies or 0, a._deaths or 0, b._lastHits or 0, b._denies or 0, b._deaths or 0 }
			nextMark = nextMark + 1
		end
	end
	out.errors, out.violations = #S.W.errors, #S.W.violations
	out.cancels = (a._swingCancels or 0) + (b._swingCancels or 0)
	return out
end
"""
