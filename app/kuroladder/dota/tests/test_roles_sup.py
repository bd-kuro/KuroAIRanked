"""Support brains (engine bots/kl/roles: support.lua, vision.lua, pos4.lua, pos5.lua): every decision rule has a
test in tests/lua/sup_tests.lua, run here under LuaJIT 2.1 and Lua 5.1, plus the compile and API-discipline checks.

The roles need the core's util / rating / world / fight modules: they come from the engine tree when it has them,
else from the core's worktree named by KL_CORE (optional), else from the stand-ins in tests/lua/klstub."""
import os
import re

import pytest

lupa = pytest.importorskip("lupa")

HERE = os.path.dirname(os.path.abspath(__file__))
LUA = os.path.join(HERE, "lua")
ENGINE = os.path.join(os.path.dirname(HERE), "engine", "bots")
STUB = os.path.join(LUA, "klstub")
ROLES = ["kl/roles/support.lua", "kl/roles/vision.lua", "kl/roles/pos4.lua", "kl/roles/pos5.lua", "kl/data/wardspots.lua"]
RUNTIMES = ["luajit21", "lua51"]


def _runtime(kind):
    import importlib
    mod = importlib.import_module("lupa." + kind)
    lua = mod.LuaRuntime(unpack_returned_tuples=True)
    H = lua.eval("dofile(...)", os.path.join(LUA, "kl_sup_harness.lua"))
    paths = [ENGINE]
    core = os.environ.get("KL_CORE")
    if core:
        paths.append(os.path.join(core, "app", "kuroladder", "dota", "engine", "bots"))
    paths.append(STUB)
    t = lua.eval("{}")
    for i, p in enumerate(paths):
        t[i + 1] = p
    H.init(t)
    T = lua.eval("dofile(...)", os.path.join(LUA, "sup_tests.lua"))
    T.setup(H)
    return lua, H, T


def _names():
    text = open(os.path.join(LUA, "sup_tests.lua"), encoding="utf-8").read()
    return re.findall(r"^function T\.([a-z0-9_]+)\(\)", text, flags=re.M)


_cache = {}


def _get(kind):
    if kind not in _cache:
        _cache[kind] = _runtime(kind)
    return _cache[kind]


@pytest.mark.parametrize("kind", RUNTIMES)
@pytest.mark.parametrize("name", _names())
def test_rule(kind, name):
    lua, H, T = _get(kind)
    H.reset()
    lua.globals()["__t"] = T[name]
    r = lua.eval("function() local ok, err = pcall(__t) if ok then return 'ok' end return tostring(err) end")()
    assert r == "ok", "%s [%s]: %s" % (name, kind, r)


@pytest.mark.parametrize("kind", RUNTIMES)
def test_role_files_compile(kind):
    import importlib
    mod = importlib.import_module("lupa." + kind)
    lua = mod.LuaRuntime()
    check = lua.eval("function(src, name) local f, err = loadstring(src, name) return err end")
    for rel in ROLES:
        src = open(os.path.join(ENGINE, rel), encoding="utf-8").read()
        assert check(src, "@" + rel) is None, rel


def test_role_discipline():
    """No Action_* from a role file, no reading enemy cooldowns / gold / items through handles, no goto, no
    math.random (INTERFACES section 0)."""
    bad = re.compile(r"Action_|GetCooldownTimeRemaining|IsCooldownReady|:GetGold\(|GetNetWorth|GetBuybackCooldown|HasBuyback|math\.random|\bgoto\b|RandomFloat|RandomInt")
    for rel in ROLES[:4]:
        for n, line in enumerate(open(os.path.join(ENGINE, rel), encoding="utf-8"), 1):
            code = line.split("--")[0]
            assert not bad.search(code), "%s:%d: %s" % (rel, n, line.strip())


def test_trace_lines_short():
    """KL trace lines stay under 100 characters (the core's rule) and carry the KLs tag."""
    text = open(os.path.join(ENGINE, "kl/roles/support.lua"), encoding="utf-8").read()
    assert '"KLs "' in text and "line:sub(1, 99)" in text


def test_wardspots_generated_matches_points():
    """The committed Lua was made from the committed points (tools/wards/gen_spots.py)."""
    import gzip
    import json
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
    pts = os.path.join(root, "tools", "wards", "wards_7.41_7.42.json.gz")
    data = json.load(gzip.open(pts, "rt", encoding="utf-8"))
    lua = open(os.path.join(ENGINE, "kl/data/wardspots.lua"), encoding="utf-8").read()
    assert "matches = %d" % data["matches"] in lua
    assert data["patches"] == ["7.41", "7.42"]
