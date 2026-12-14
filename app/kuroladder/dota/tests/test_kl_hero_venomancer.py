"""Venomancer (kl/heroes/venomancer.lua): Noxious Plague on the hero inside their team (weak ones on the lone one),
Gale through two / on steady targets, wards in lane and on pushes."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_venomancer", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_plague_the_middle_hero(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 300) })
local c = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(1300, 0) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
""")
    assert o and o["ability"] == "venomancer_noxious_plague" and o["target"] == "npc_dota_hero_lion", o
    scene = """
local a = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(600, 0), hp = 2500, maxHp = 2500 })
return { foes = { a } }
"""
    check = 'o.ability == "venomancer_noxious_plague"'
    top = rated_count(hx, "npc_dota_hero_venomancer", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_venomancer", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_gale_through_two(hx):
    o = think(hx, """
bot:GetAbilityByName("venomancer_noxious_plague")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 30) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "gale 2", o


def test_wards_in_lane_and_push(hx):
    o = think(hx, """
bot:GetAbilityByName("venomancer_venomous_gale")._cdLeft = 9
bot:GetAbilityByName("venomancer_snakebite")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "ward lane", o
    o2 = think(hx, """
H.creep(DIRE, V(800, 0))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o2 and o2["why"] == "ward push", o2
