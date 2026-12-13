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
function lane_towers()
	towerR = S.tower({ team = TEAM_RADIANT, loc = { -2100, -2100 } })
	towerD = S.tower({ team = TEAM_DIRE, loc = { 2100, 2100 } })
end
function spawn_wave()
	for i = 1, 3 do
		S.creep({ team = TEAM_RADIANT, loc = { -2500 - i * 40, -2500 + i * 45 }, goal = Vector(4000, 4000, 0) })
		S.creep({ team = TEAM_DIRE, loc = { 2500 + i * 40, 2500 - i * 45 }, goal = Vector(-4000, -4000, 0) })
	end
	S.creep({ team = TEAM_RADIANT, loc = { -2750, -2750 }, goal = Vector(4000, 4000, 0), ranged = true })
	S.creep({ team = TEAM_DIRE, loc = { 2750, 2750 }, goal = Vector(-4000, -4000, 0), ranged = true })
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
