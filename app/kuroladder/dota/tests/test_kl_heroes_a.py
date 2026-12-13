"""heroes_a batch: the helper (heroes/lib/hlib_heroes_a.lua) compiles under LuaJIT 2.1 and Lua 5.1, and every heroes_a
module runs every situation at the top and at the bottom with its orders going through the real Cast.Issue without
an error (smoke over a busy scene: two enemies, an ally, both waves, a camp, trees)."""
import os

import pytest
import lupa.lua51
import lupa.luajit21

from kl_heroes_common import ENGINE, hx, table  # noqa: F401

HEROES = ["disruptor", "grimstroke", "lina", "tidehunter", "omniknight", "jakiro", "nyx_assassin", "void_spirit", "ursa", "furion",
          "bristleback", "primal_beast", "ringmaster", "dark_willow", "dawnbreaker", "warlock", "night_stalker", "clinkz", "kunkka"]


@pytest.mark.parametrize("mod", [lupa.luajit21, lupa.lua51], ids=["luajit21", "lua51"])
def test_lib_compiles(mod):
    lua = mod.LuaRuntime()
    check = lua.eval("function(src, name) local f, err = loadstring(src, name) return err end")
    path = os.path.join(ENGINE, "heroes", "lib", "hlib_heroes_a.lua")
    assert check(open(path, encoding="utf-8").read(), "hlib_heroes_a") is None


@pytest.mark.parametrize("hero", HEROES)
def test_every_situation_runs(hx, hero):
    r = table(hx.lua_("""
local out = {}
for _, s in ipairs({ 1, 0.1 }) do
  for _, sit in ipairs({ "lane", "fight", "retreat", "farm", "push", "defend", "travel" }) do
    H.reset()
    local V = H.V
    local bot = H.hero("npc_dota_hero_%s", { team = 2, loc = V(0, 0), level = 14, items = { "item_blink" } })
    local a = H.hero("npc_dota_hero_lina", { team = 3, loc = V(500, 100), hp = 700 })
    local b = H.hero("npc_dota_hero_sven", { team = 3, loc = V(650, -150) })
    local al = H.hero("npc_dota_hero_sniper", { team = 2, loc = V(-200, 100), hp = 400, hitAgo = 0.5 })
    for i = 1, 3 do H.creep(3, V(300 + 60 * i, 20)) H.creep(2, V(200 + 50 * i, -20)) end
    H.neutral(V(900, 900))
    H.trees[1] = V(400, 400) H.trees[2] = V(450, 420)
    local ctx = H.ctx(bot, { foes = { a, b }, allies = { al }, s = s, perfect = s >= 1 })
    local ok, o = pcall(H.think, ctx, sit)
    if not ok then out[#out + 1] = sit .. ":" .. tostring(o) end
    if ok and o ~= nil then
      local ok2, err = pcall(H.issue, ctx, o)
      if not ok2 then out[#out + 1] = sit .. " issue " .. tostring(o.ability) .. ":" .. tostring(err) end
    end
    if ctx.hero.Farm then
      local ok3, err3 = pcall(ctx.hero.Farm, ctx, { units = ctx.creeps.enemy, hp = 1500 })
      if not ok3 then out[#out + 1] = "farm:" .. tostring(err3) end
    end
    if ctx.hero.Propose then
      local ok4, err4 = pcall(ctx.hero.Propose, ctx, {})
      if not ok4 then out[#out + 1] = "propose:" .. tostring(err4) end
    end
  end
end
return { n = #out, errs = table.concat(out, " | ") }
""" % hero))
    assert r["n"] == 0, r["errs"]
