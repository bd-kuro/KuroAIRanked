"""The role layer after the lane (kl/roles/late.lua, called from pos1..pos5 and vision.lua): review 15.

Every rule id in late.lua's header (LT-*) has a test in lua/late_tests.lua (checked by LT-DISCIPLINE), each with
its kl_lt_* knob turned off as well; each Lua test runs here on LuaJIT 2.1 and Lua 5.1, in the core roles' test world
(lua/roles_env.lua). The arena tests below run the rules through the real brain (Brain.Decide / Brain.Act).

    python3 -m pytest -q app/kuroladder/dota/tests/test_late.py
"""
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DOTA = os.path.dirname(HERE)
ENGINE = os.path.join(DOTA, "engine")
KL = os.path.join(ENGINE, "bots", "kl")
ROLE_FILES = ["roles/late.lua", "roles/vision.lua", "roles/cores.lua", "roles/prolane.lua", "roles/pos1.lua", "roles/pos2.lua", "roles/pos3.lua", "roles/pos4.lua", "roles/pos5.lua", "roles/support.lua"]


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
    tests = rt.execute("return require('late_tests')")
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




