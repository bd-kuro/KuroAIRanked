"""Void Spirit (kl/heroes/void_spirit.lua): Astral Step out of a retreat and in onto a target (not into three at the
top; weak Voids do), the remnant placed with the hero already in its line, Dissimilate dodges a stun, Pulse farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_void_spirit", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x, y = o.loc and o.loc.y }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_astral_out(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o and o["why"] == "astral out" and o["x"] < 0, o


def test_remnant_in_front_of_the_hero(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "aether remnant" and abs(o["x"] - 380) < 1, o


def test_weak_void_steps_into_three(hx):
    scene = """
bot:GetAbilityByName("void_spirit_aether_remnant")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 200) })
local c = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(900, -200) })
return { foes = { a, b, c }, target = a }
"""
    check = 'o.why == "astral in"'
    top = rated_count(hx, "npc_dota_hero_void_spirit", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_void_spirit", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_dissimilate_dodges_a_stun(hx):
    r = table(hx.lua_(SETUP + """
local sven = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(500, 0), level = 12 })
local ctx = H.ctx(bot, { foes = { sven }, s = 1 })
local o = ctx.hero.Dodge(ctx, { kind = "tracking", src = sven, ability = sven:GetAbilityByName("sven_storm_bolt"), loc = V(300, 0), eta = 0.5 })
return { a = o and o.ability or "none" }
"""))
    assert r["a"] == "void_spirit_dissimilate", r


def test_pulse_farm(hx):
    r = table(hx.lua_(SETUP + """
local units = {}
for i = 1, 3 do units[#units + 1] = H.neutral(V(100 + 80 * i, 40)) end
local ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 1200 })
return { why = o and o.why }
"""))
    assert r["why"] == "pulse farm 3", r
