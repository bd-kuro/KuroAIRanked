"""Shared setup for the hero-layer tests (test_kl_heroes*.py): a Lua runtime with the Dota mock, the engine's
modules from the source tree and the hero harness (lua/kl_heroes_mock.lua).

The engine's core (kl/util, rating, mech/cast, heroes/init ...) is built on branch `engine`. When this tree does not
have a core file yet, the harness looks in KL_CORE_DIR (a checkout of the core's bots/kl folder); without either the
tests are skipped with the reason."""
import importlib
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
ENGINE = os.path.join(DOTA, "engine", "bots", "kl")
OVERLAY = os.path.join(DOTA, "overlay", "bots", "kuro")
LUA = os.path.join(HERE, "lua")
RUNTIMES = ("luajit21", "lua51")
CORE_FILES = ("util.lua", "rating.lua", "mech/cast.lua", "heroes/init.lua", "heroes/generic.lua", "fight.lua", "world.lua")


def core_dir():
    """Where the core's files are: this tree, else KL_CORE_DIR, else None."""
    if all(os.path.exists(os.path.join(ENGINE, f)) for f in CORE_FILES):
        return None
    alt = os.environ.get("KL_CORE_DIR")
    if alt and all(os.path.exists(os.path.join(alt, f)) for f in CORE_FILES):
        return alt
    return False


def need_core():
    c = core_dir()
    if c is False:
        pytest.skip("engine core (kl/util, rating, mech/cast, heroes/init ...) not in this tree yet and KL_CORE_DIR not set")
    return c


class Harness:
    def __init__(self, kind="luajit21"):
        core = need_core()
        mod = importlib.import_module("lupa." + kind)
        self.lua = mod.LuaRuntime(unpack_returned_tuples=True)
        mock = self.lua.eval("dofile(...)", os.path.join(LUA, "mock_api.lua"))
        make = self.lua.eval("dofile(...)", os.path.join(LUA, "kl_heroes_mock.lua"))
        self.H = make(mock, ENGINE, core or None, OVERLAY)
        self.mock = mock
        self.run = self.lua.eval("function(src, H) local f = assert(loadstring(src)) setfenv(f, setmetatable({ H = H }, { __index = H.G })) return f() end")

    def lua_(self, src):
        """Run a chunk inside the team VM with `H` (the harness) in scope; returns what it returns."""
        return self.run(src, self.H)


def table(o):
    """Lua table -> Python dict (shallow, recursive for nested tables)."""
    if o is None or isinstance(o, (int, float, str, bool)):
        return o
    try:
        items = list(o.items())
    except AttributeError:
        return o
    return {k: table(v) for k, v in items}


@pytest.fixture(params=RUNTIMES)
def hx(request):
    return Harness(request.param)


def rated_count(hx, hero, scene, sit, s, check, n=40, level=10, pos=2):
    """How many of `n` bots (different seeds) at rating `s` give an order that passes `check` (a Lua expression on
    `o`) in the same scene. `scene` is Lua that makes the other units and returns the ctx options table (opts.foes,
    opts.allies ...; s and perfect are filled in)."""
    src = """
local n = 0
for i = 1, %(n)d do
  H.reset()
  local V = H.V
  local RAD, DIRE = 2, 3
  local bot = H.hero("%(hero)s", { team = RAD, loc = V(0, 0), level = %(level)d })
  bot.klRng = { s = 1000 + i * 7919 }
  local sp = bot:GetAbilityByName("monkey_king_primal_spring")
  if sp ~= nil then sp._hidden = true end
  local opts = (function(bot) %(scene)s end)(bot)
  opts.s, opts.perfect, opts.pos = %(s)s, %(perfect)s, opts.pos or %(pos)d
  local ctx = H.ctx(bot, opts)
  local o = H.think(ctx, "%(sit)s")
  if o ~= nil and (%(check)s) then n = n + 1 end
end
return n
""" % {"n": n, "hero": hero, "level": level, "scene": scene, "s": repr(float(s)), "perfect": "true" if s >= 1 else "false",
       "sit": sit, "check": check, "pos": pos}
    return hx.lua_(src)
