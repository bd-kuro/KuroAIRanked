"""Core role brains (pos 1 carry, pos 2 mid, pos 3 offlane): kl/roles/cores.lua, pos1.lua, pos2.lua, pos3.lua.

Every decision rule named in the role files' headers (P1-*, P2-*, P3-*) has a test in lua/roles_core_tests.lua; each
Lua test runs here on LuaJIT 2.1 and Lua 5.1. Module lookup: `bots/kl/x` -> engine/bots/kl/x.lua, then the overlay
(bots/kuro/...).

    python3 -m pytest -q app/kuroladder/dota/tests/test_roles_core.py
"""
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
ENGINE = os.path.join(DOTA, "engine")
KL = os.path.join(ENGINE, "bots", "kl")
ROLE_FILES = ["roles/cores.lua", "roles/pos1.lua", "roles/pos2.lua", "roles/pos3.lua"]


def _runtimes():
    out = []
    for name in ("luajit21", "lua51"):
        try:
            out.append((name, __import__("lupa." + name, fromlist=["LuaRuntime"])))
        except ImportError:
            pass
    return out


RUNTIMES = _runtimes()
_rt_cache = {}


def _lua(name):
    if name in _rt_cache:
        return _rt_cache[name]
    mod = dict(RUNTIMES)[name]
    rt = mod.LuaRuntime(unpack_returned_tuples=True)
    paths = [os.path.join(ENGINE, "?.lua"), os.path.join(DOTA, "overlay", "?.lua"),
             os.path.join(HERE, "lua", "?.lua")]
    rt.execute("package.path = %s" % _quote(";".join(paths)))
    tests = rt.execute("return require('roles_core_tests')")
    run = rt.eval("function(T, name) local ok, err = pcall(T[name]) "
                  "require('roles_env').restore() return ok, tostring(err) end")
    _rt_cache[name] = (rt, tests, run)
    return _rt_cache[name]


def _quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _names():
    if not RUNTIMES:
        return []
    _, tests, _ = _lua(RUNTIMES[0][0])
    return sorted(str(k) for k in tests.keys())


NAMES = _names()


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
@pytest.mark.parametrize("name", NAMES)
def test_rule(runtime, name):
    _, tests, run = _lua(runtime)
    ok, err = run(tests, name)
    assert ok, "%s [%s]: %s" % (name, runtime, err)


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_role_files_compile(runtime):
    """Every role file compiles with loadstring (the bot VM's loader) and returns a table."""
    rt = dict(RUNTIMES)[runtime].LuaRuntime(unpack_returned_tuples=True)
    load = rt.eval("function(s, n) local f, e = loadstring(s, '=' .. n) return f ~= nil, tostring(e) end")
    for rel in ROLE_FILES:
        src = open(os.path.join(KL, rel), encoding="utf-8").read()
        ok, err = load(src, rel)
        assert ok, "%s: %s" % (rel, err)
        assert "goto " not in src and "//" not in src.replace("://", ""), "%s: Lua 5.1 only" % rel


def test_every_rule_has_a_test():
    """The rule ids in the role files' headers each appear in a test name."""
    import re
    names = " ".join(NAMES)
    for rel in ROLE_FILES[1:]:
        src = open(os.path.join(KL, rel), encoding="utf-8").read()
        head = src.split("local U =")[0]
        ids = set(re.findall(r"\bP[123]-[A-Z]+\b", head))
        assert ids, rel
        missing = sorted(i for i in ids if i not in names)
        assert not missing, "%s: rules without a test: %s" % (rel, missing)


# ------------------------------------------------------------------------------------------------ in the core's arena
# The role brains running inside the real engine loop (brain.lua, acts.lua) in the physical arena (lua/kl_sim.lua).
# The arena is strict about API it does not model; the map objects these tests need are defined per test.
def _arena(kind, **kw):
    import sys
    sys.path.insert(0, os.path.join(HERE, "lua"))
    import kl_harness as kh
    a = kh.Arena(kind, **kw)
    return a, kh


ARENA_RUNES = r"""
rawset(_G, "RUNE_POWERUP_1", 0) rawset(_G, "RUNE_POWERUP_2", 1) rawset(_G, "RUNE_STATUS_MISSING", 2)
local spots = { [0] = Vector(-1600, 1100, 0), [1] = Vector(1200, -1300, 0) }
rawset(_G, "GetRuneSpawnLocation", function(id) return spots[id] end)
rawset(_G, "GetRuneStatus", function(id) return 0 end)
"""


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_three_cores_lane_clean(runtime):
    """Pos 1, 2 and 3 engine heroes (their own role files) in a lane with waves for 90 s: no engine error, the role
    module is the core role's own, and the carry takes last hits."""
    a, kh = _arena(runtime, perfect=False, skill={"radiant": 5000, "dire": 3000})
    a.run(kh.WAVES)
    out = a.run("""
        S.W.time = 30
        S.W.front[LANE_MID] = Vector(0, 0, 0)
        local hs = {}
        for i = 1, 3 do
            hs[i] = S.hero({ name = ({ "npc_dota_hero_sniper", "npc_dota_hero_viper", "npc_dota_hero_sven" })[i], team = TEAM_RADIANT, pid = i - 1,
                loc = { -700 - 80 * i, -700 + 40 * i }, hp = 700, mana = 400, dmg = 55, range = i == 3 and 150 or 550, ap = 0.35, spa = 1.5, pos = i, level = 3 })
        end
        local foe = S.hero({ name = "npc_dota_hero_sven", team = TEAM_DIRE, pid = 5, loc = { 900, 900 }, hp = 700, pos = 1, level = 3, script = function() end })
        lane_minutes(1.5)
        local r = { errors = 0, own = 0, lh = hs[1]._lastHits or 0 }
        for i = 1, 3 do
            r.errors = r.errors + (hs[i].klStats and hs[i].klStats.errors or 0) + (hs[i].klErrors or 0)
            local ctx = hs[i].klMem and hs[i].klMem.ctx
            if ctx and ctx.role and ctx.role.own then r.own = r.own + 1 end
        end
        r.sim = #S.W.errors
        return r""")
    assert (out["errors"], out["sim"], out["own"]) == (0, 0, 3), dict(out)
    assert out["lh"] >= 1, dict(out)


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_mid_goes_for_the_water_rune(runtime):
    """P2-RUNE through the whole loop: at 1:50 the mid leaves the lane and stands at the nearer rune spot at 2:00."""
    a, kh = _arena(runtime, perfect=True)
    a.run(ARENA_RUNES)
    out = a.run("""
        S.W.time = 108
        S.W.front[LANE_MID] = Vector(0, 0, 0)
        hero = S.hero({ name = "npc_dota_hero_viper", team = TEAM_RADIANT, pid = 0, loc = { -300, -300 }, hp = 700, mana = 400, dmg = 55, range = 550,
            ap = 0.35, spa = 1.5, pos = 2, level = 3 })
        local kinds = {}
        while S.W.time < 121 do
            S.frame(1 / 30, brain_think)
            local it = hero.klMem.intent
            if it then kinds[it.kind] = true end
        end
        return kinds.rune == true, S.dist(hero._loc, Vector(1200, -1300, 0)), hero.klStats and hero.klStats.errors or 0""")
    took, d, errors = out
    assert took and d < 250 and errors == 0, out


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_carry_farms_a_camp_after_the_lane(runtime):
    """P1-FARM through the whole loop: at 15:00 with no wave near, the carry walks to our camp and hits its creeps."""
    a, kh = _arena(runtime, perfect=True)
    out = a.run("""
        S.W.time = 900
        S.W.front[LANE_MID] = Vector(5000, 5000, 0)
        rawset(_G, "GetNeutralSpawners", function() return { { team = TEAM_RADIANT, type = "medium", location = Vector(-2500, -1200, 0) } } end)
        hero = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = { -1000, -1000 }, hp = 1500, mana = 400, dmg = 120, range = 150,
            ap = 0.4, spa = 1.0, pos = 1, level = 13 })
        local n = {}
        for i = 1, 3 do n[i] = S.neutral({ loc = { -2500 + i * 40, -1200 }, hp = 500 }) end
        S.run(15, brain_think)
        local hurt = 0
        for i = 1, 3 do if not n[i]._alive or n[i]._hp < 500 then hurt = hurt + 1 end end
        return hurt, hero.klMem.intent and hero.klMem.intent.kind, hero.klStats and hero.klStats.errors or 0""")
    hurt, kind, errors = out
    assert hurt >= 1 and errors == 0, out
