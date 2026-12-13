"""Core role brains (pos 1 carry, pos 2 mid, pos 3 offlane): kl/roles/cores.lua, pos1.lua, pos2.lua, pos3.lua.

Every decision rule named in the role files' headers (P1-*, P2-*, P3-*) has a test in lua/roles_core_tests.lua; each
Lua test runs here on LuaJIT 2.1 and Lua 5.1. Module lookup: `bots/kl/x` -> engine/bots/kl/x.lua, then the overlay
(bots/kuro/...), then lua/kl_stubs (test fallbacks for core files not yet on the branch; the real ones win).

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
             os.path.join(HERE, "lua", "kl_stubs", "?.lua"), os.path.join(HERE, "lua", "?.lua")]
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
