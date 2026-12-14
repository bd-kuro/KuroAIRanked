"""Lane-phase rules from the pro notes (kl/roles/prolane.lua, called from pos1..pos5).

Every rule id in prolane.lua's header (PL-*) has a test in lua/prolane_tests.lua (checked by PL-DISCIPLINE), each with
its kl_pl_* knob turned off as well; each Lua test runs here on LuaJIT 2.1 and Lua 5.1, in the core roles' test world
(lua/roles_env.lua). The arena tests below run the rules through the real brain (Brain.Decide / Brain.Act).

    python3 -m pytest -q app/kuroladder/dota/tests/test_prolane.py
"""
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
ENGINE = os.path.join(DOTA, "engine")
KL = os.path.join(ENGINE, "bots", "kl")
ROLE_FILES = ["roles/prolane.lua", "roles/pos1.lua", "roles/pos2.lua", "roles/pos3.lua", "roles/pos4.lua", "roles/pos5.lua", "roles/support.lua"]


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
    tests = rt.execute("return require('prolane_tests')")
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




# ------------------------------------------------------------------------------------------------ through the brain
# The rules inside the real engine loop (brain.lua, acts.lua) in the core's physical arena (lua/kl_sim.lua), with the
# map API the supports' arena tests use (camps, lane paths, lane fronts).
def _arena(kind, **kw):
    import sys
    sys.path.insert(0, os.path.join(HERE, "lua"))
    import kl_harness as kh
    from test_roles_sup_arena import SUP_API
    a = kh.Arena(kind, **kw)
    a.run(SUP_API)
    a.run(r"""
rawset(_G, "RUNE_POWERUP_1", 0) rawset(_G, "RUNE_POWERUP_2", 1) rawset(_G, "RUNE_STATUS_MISSING", 2)
local spots = { [0] = Vector(-1600, 1100, 0), [1] = Vector(1200, -1300, 0) }
rawset(_G, "GetRuneSpawnLocation", function(id) return spots[id] end)
rawset(_G, "GetRuneStatus", function(id) return 0 end)
""")
    return a, kh


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_carry_pulls_when_the_support_is_away(runtime):
    """PL-CARRYPULL through the whole loop (the lane cap lets a `lanePlay` intent through): no pos 5 in the game, the
    carry hits its small camp at 2:15 and leads it toward the lane."""
    a, kh = _arena(runtime, perfect=True)
    out = a.run("""
        S.W.time = 127
        S.W.front[LANE_BOT] = Vector(3300, -6300, 0)
        SUP_CAMPS = { { type = "small", team = TEAM_RADIANT, location = Vector(3100, -5300, 0) } }
        hero = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = { 3300, -6150 }, pos = 1, lane = LANE_BOT,
            hp = 700, dmg = 60, range = 150, ap = 0.4, spa = 1.6, level = 3, facing = 90 })
        local n = S.neutral({ loc = { 3100, -5300 }, hp = 400 })
        local hitAt, pulled
        S.run(13, brain_think, 1/30, function()
            if hitAt == nil and n._hp < 400 then hitAt = S.W.time end
            local it = hero.klMem.intent
            if it and it.kind == "pull" then pulled = true end
            return false
        end)
        return hitAt or -1, pulled == true, hero.klStats and hero.klStats.errors or 0""")
    t_hit, pulled, errors = out
    assert pulled and errors == 0, out
    assert 134.8 <= t_hit <= 137.0, out


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_mid_blocks_the_first_wave(runtime):
    """PL-BLOCK through the whole loop: from 0:00 the mid stays just in front of our lead creep on its way up."""
    a, kh = _arena(runtime, perfect=True)
    out = a.run("""
        S.W.time = 0
        S.W.front[LANE_MID] = Vector(0, 0, 0)
        -- (the arena has no unit collision: a blocked creep does not slow down, so the hero is given the pace to stay
        -- in front of it; what is tested is where the block puts the hero)
        hero = S.hero({ name = "npc_dota_hero_viper", team = TEAM_RADIANT, pid = 0, loc = { -3900, -3600 }, hp = 700, mana = 400, dmg = 55, range = 550,
            ap = 0.35, spa = 1.5, pos = 2, level = 1, ms = 345 })
        local c = S.creep({ team = TEAM_RADIANT, loc = { -4200, -4200 }, goal = Vector(4000, 4000, 0) })
        local ahead, near, n, blocking = 0, 0, 0, false
        S.run(8, brain_think, 1/30, function()
            local it = hero.klMem.intent
            if it and it.why == "pos2 creep block" then blocking = true end
            if S.W.time > 3 then
                n = n + 1
                local h, cl = hero._loc, c._loc
                if (h.x + h.y) > (cl.x + cl.y) then ahead = ahead + 1 end
                if S.dist(h, cl) < 260 then near = near + 1 end
            end
            return false
        end)
        return blocking, ahead / n, near / n, hero.klStats and hero.klStats.errors or 0""")
    blocking, ahead, near, errors = out
    assert blocking and errors == 0, out
    assert ahead > 0.9 and near > 0.8, out


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_support_takes_the_power_rune_in_the_cycle(runtime):
    """PL-CYCLE through the whole loop: at 5:55 the pos 5 walks to the near power-rune spot for 6:00."""
    a, kh = _arena(runtime, perfect=True)
    out = a.run("""
        S.W.time = 352
        SUP_FRONT = 0.3
        hero = S.hero({ name = "npc_dota_hero_vengefulspirit", team = TEAM_RADIANT, pid = 0, loc = { 1500, -2500 }, pos = 5, lane = LANE_BOT,
            range = 400, ap = 0.33, spa = 1.7, projSpeed = 1500, hp = 600, level = 6, facing = 90 })
        local kinds = {}
        while S.W.time < 361 do
            S.frame(1 / 30, brain_think)
            local it = hero.klMem.intent
            if it then kinds[it.kind] = true end
        end
        return kinds.rune == true, S.dist(hero._loc, Vector(1200, -1300, 0)), hero.klStats and hero.klStats.errors or 0""")
    took, d, errors = out
    assert took and d < 250 and errors == 0, out


@pytest.mark.parametrize("runtime", [r[0] for r in RUNTIMES])
def test_arena_carry_takes_the_rune_at_six(runtime):
    """PL-RUNE6 through the whole loop: a level 6 carry walks to the near power rune for 6:00 when their mid is seen far
    from it (our mid shows him) and the rune is on its way to its wave (PL-WAVEFIRST); it stays when their mid is not
    in sight, and when the rune is off its way."""
    def run(seen, front=(300, -500)):
        a, kh = _arena(runtime, perfect=True)
        return a.run("""
            local seen, fx, fy = ...
            S.W.time = 350
            S.W.front[LANE_MID] = Vector(0, 0, 0)
            S.W.front[LANE_BOT] = Vector(fx, fy, 0)
            hero = S.hero({ name = "npc_dota_hero_sven", team = TEAM_RADIANT, pid = 0, loc = { 2200, -2600 }, pos = 1, lane = LANE_BOT,
                hp = 900, dmg = 70, range = 150, ap = 0.4, spa = 1.6, level = 6 })
            S.hero({ name = "npc_dota_hero_dragon_knight", team = TEAM_DIRE, pid = 5, loc = { 1500, 1500 }, pos = 2, level = 6, script = function() end })
            if seen then
                S.hero({ name = "npc_dota_hero_lina", team = TEAM_RADIANT, pid = 1, loc = { 900, 900 }, pos = 2, level = 6, script = function() end })
            end
            local kinds = {}
            while S.W.time < 361 do
                S.frame(1 / 30, brain_think)
                local it = hero.klMem.intent
                if it then kinds[it.kind] = true end
            end
            return kinds.rune == true, S.dist(hero._loc, Vector(1200, -1300, 0)), hero.klStats and hero.klStats.errors or 0""", seen, front[0], front[1])
    took, d, errors = run(True)
    assert took and d < 300 and errors == 0, (took, d, errors)
    took2, d2, errors2 = run(False)
    assert not took2 and errors2 == 0, (took2, d2, errors2)
    took3, d3, errors3 = run(True, (4200, -5200))
    assert not took3 and errors3 == 0, (took3, d3, errors3)
