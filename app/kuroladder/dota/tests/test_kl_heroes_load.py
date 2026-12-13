"""Every hero-layer file this branch adds loads under LuaJIT 2.1 and Lua 5.1 (what Dota and the harness run), and
every hero module returns a table named after its hero with spells that exist in the 7.42a data."""
import os

import pytest
import lupa.lua51
import lupa.luajit21

from kl_heroes_common import ENGINE, Harness, need_core, table

HEROES = os.path.join(ENGINE, "heroes")
CORE_HEROES = {"init.lua", "generic.lua"}


def files():
    return sorted(f for f in os.listdir(HEROES) if f.endswith(".lua"))


@pytest.mark.parametrize("mod", [lupa.luajit21, lupa.lua51], ids=["luajit21", "lua51"])
def test_every_hero_file_compiles(mod):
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
    for f in files():
        if f in CORE_HEROES or f == "hlib.lua":
            continue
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
