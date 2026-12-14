"""Gyrocopter (kl/heroes/gyrocopter.lua): Barrage only with nothing to soak the rockets (weak Gyros barrage in the
wave), Call Down on clumps / held heroes, Homing Missile on a lone hero not one with his team, Flak on two."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_gyrocopter", { team = RAD, loc = V(0, 0), level = 12, damage = 70 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def cds(*names):
    return "".join('bot:GetAbilityByName("gyrocopter_%s")._cdLeft = 20\n' % n for n in names)


def test_barrage_on_a_lone_hero(hx):
    o = think(hx, cds("call_down", "homing_missile", "flak_cannon") + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "gyrocopter_rocket_barrage", o


def test_weak_gyros_barrage_into_the_wave(hx):
    scene = cds("call_down", "homing_missile", "flak_cannon") + """
for i = 1, 4 do H.creep(DIRE, V(200 + i * 30, 80 - i * 40), 500) end
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_gyrocopter", scene, "lane", 1, 'o.ability == "gyrocopter_rocket_barrage"', level=12)
    low = rated_count(hx, "npc_dota_hero_gyrocopter", scene, "lane", 0.05, 'o.ability == "gyrocopter_rocket_barrage"', level=12)
    assert top == 0 and low >= 15, (top, low)


def test_call_down_on_a_clump(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "gyrocopter_call_down", o


def test_missile_on_the_lone_hero_not_the_grouped_one(hx):
    o = think(hx, cds("call_down") + """
local lone = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(-900, 0) })
local a = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 0) })
local b = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(900, 150) })
ctx = H.ctx(bot, { foes = { a, b, lone }, s = 1 })
""")
    assert o and o["ability"] == "gyrocopter_homing_missile" and o["target"] == "npc_dota_hero_lina", o


def test_flak_on_two(hx):
    o = think(hx, cds("call_down", "homing_missile") + """
local a = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(650, 300) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "gyrocopter_flak_cannon", o
