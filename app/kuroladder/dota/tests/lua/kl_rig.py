"""Python side of kl_rig.lua: a Lua runtime (luajit21 or lua51) with the mock API and the engine's team brain loaded
from the source tree, and a way to run a Lua test body against a fresh game.

    rig = Rig("luajit21")
    value = rig.run('''
        rig.kill(g, 5) ...
        local S = rig.teamTick(g, K.TEAM_RADIANT)
        return S.mine
    ''', at=1500, mmrAll=3000)

The body sees: rig (kl_rig.lua), g (the game), W (the mock world), K (the API constants), V(x, y) (a Vector),
RAD / DIRE (team ids), Mock (mock_api.lua). Keyword arguments become the game's cfg (see kl_rig.lua newGame)."""
import importlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(os.path.dirname(HERE))
KL = os.path.join(DOTA, "engine", "bots", "kl")
KURO = os.path.join(DOTA, "overlay", "bots", "kuro")
RUNTIMES = ("luajit21", "lua51")
RADIANT = ["npc_dota_hero_juggernaut", "npc_dota_hero_lina", "npc_dota_hero_centaur", "npc_dota_hero_lion", "npc_dota_hero_crystal_maiden"]
DIRE = ["npc_dota_hero_phantom_assassin", "npc_dota_hero_zuus", "npc_dota_hero_axe", "npc_dota_hero_witch_doctor", "npc_dota_hero_lich"]


class Rig:
    def __init__(self, kind="luajit21", kuro=True):
        mod = importlib.import_module("lupa." + kind)
        self.kind = kind
        self.lua = mod.LuaRuntime(unpack_returned_tuples=True)
        self.mock = self.lua.eval("dofile(...)", os.path.join(HERE, "mock_api.lua"))
        self.rig = self.lua.eval("dofile(...)", os.path.join(HERE, "kl_rig.lua"))
        self.rig.init(self.mock, KL, KURO)
        if not kuro:
            self.rig.noSkill = True             # kuro/skill.lua not installed (report.lua still is)
        self._fns = {}

    def table(self, d):
        if isinstance(d, dict):
            t = self.lua.eval("{}")
            for k, v in d.items():
                t[k] = self.table(v)
            return t
        if isinstance(d, (list, tuple)):
            t = self.lua.eval("{}")
            for i, v in enumerate(d):
                t[i + 1] = self.table(v)
            return t
        return d

    def game(self, **cfg):
        cfg.setdefault("radiant", RADIANT)
        cfg.setdefault("dire", DIRE)
        humans = cfg.pop("humans", None)
        t = self.table(cfg)
        if humans:
            h = self.lua.eval("{}")
            for pid in humans:
                h[int(pid)] = True
            t["humans"] = h
        self.mock.Diag.reset()
        return self.rig.newGame(t)

    def fn(self, body):
        f = self._fns.get(body)
        if f is None:
            src = ("return function(rig, g, Mock)\n"
                   "local W, K = g.W, Mock.K\n"
                   "local RAD, DIRE = K.TEAM_RADIANT, K.TEAM_DIRE\n"
                   "local function V(x, y) return rig.Vector(g, x, y) end\n"
                   + body + "\nend")
            loader = self.lua.eval("function(s) local f, e = loadstring(s, '@test') if f == nil then error(e, 0) end return f() end")
            f = loader(src)
            self._fns[body] = f
        return f

    def run(self, body, **cfg):
        g = self.game(**cfg)
        return self.fn(body)(self.rig, g, self.mock)

    def run_in(self, g, body):
        return self.fn(body)(self.rig, g, self.mock)

    def chat(self):
        return list(self.rig.chatLog().values())

    def py(self, v):
        """A Lua table as Python (dicts; arrays as lists)."""
        if self.lua.eval("type")(v) != "table":
            return v
        keys = list(v.keys())
        if keys and all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
            return [self.py(v[k]) for k in sorted(keys)]
        return {k: self.py(v[k]) for k in keys}
