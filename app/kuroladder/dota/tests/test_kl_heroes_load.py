"""Every hero-layer file this branch adds loads under LuaJIT 2.1 and Lua 5.1 (what Dota and the harness run), and
every hero module returns a table named after its hero with spells that exist in the 7.42a data."""
import os

import pytest
import lupa.lua51
import lupa.luajit21

from kl_heroes_common import ENGINE, Harness, need_core, table

HEROES = os.path.join(ENGINE, "heroes")
# hero-layer files that are not hero modules: the loader, the generic player, the shared helpers (hlib*.lua) and
# anything under a subfolder (heroes/lib/: per-batch helpers). They are compiled but never asked for a hero name.
CORE_HEROES = {"init.lua", "generic.lua"}


def files():
    """Every .lua file of the hero layer, subfolders included, as paths relative to heroes/."""
    out = []
    for root, _dirs, names in os.walk(HEROES):
        for f in names:
            if f.endswith(".lua"):
                out.append(os.path.relpath(os.path.join(root, f), HEROES).replace(os.sep, "/"))
    return sorted(out)


def is_hero_module(f):
    return "/" not in f and f not in CORE_HEROES and not f.startswith("hlib")


@pytest.mark.parametrize("mod", [lupa.luajit21, lupa.lua51], ids=["luajit21", "lua51"])
def test_every_hero_file_compiles(mod):
    assert "lib/hlib_heroes_a.lua" in files() and "lib/hlib_heroes_d.lua" in files()
    lua = mod.LuaRuntime()
    check = lua.eval("function(src, name) local f, err = loadstring(src, name) return err end")
    bad = {}
    for f in files():
        err = check(open(os.path.join(HEROES, f), encoding="utf-8").read(), f)
        if err is not None:
            bad[f] = err
    assert not bad, bad


def test_hero_modules_name_their_hero_and_real_spells():
    need_core()
    hx = Harness("luajit21")
    mods = [f for f in files() if is_hero_module(f)]
    assert len(mods) >= 128, len(mods)
    for f in mods:
        short = f[:-4]
        src = """
local mod = H.G.require("bots/kl/heroes/%s")
local D = H.Data
local bad = {}
for name in pairs(mod.spells or {}) do if D[name] == nil and name:sub(1, 5) ~= "item_" then bad[#bad + 1] = name end end
return { name = mod.name, nbad = #bad, bad = table.concat(bad, ",") }
""" % short
        r = table(hx.lua_(src))
        assert r["name"] == "npc_dota_hero_" + short, (f, r)
        assert r["nbad"] == 0, (f, r["bad"])
