"""Faceless Void (kl/heroes/faceless_void.lua): Chronosphere on two without his own team inside (weak Voids chrono
one), blink -> Chrono, Time Walk out after a burst, Dilation after they cast."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_faceless_void", { team = RAD, loc = V(0, 0), level = 12, damage = 100 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_chrono_two_not_with_own_team_inside(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "chrono 2", o
    o2 = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(650, 150) })
local c = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(550, 50) })
local d = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(600, -50) })
ctx = H.ctx(bot, { foes = { a, b }, allies = { c, d }, s = 1 })
""")
    assert o2 is None or o2["ability"] != "faceless_void_chronosphere", o2


def test_weak_voids_chrono_one_full_hero(hx):
    scene = """
local a = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(500, 0), hp = 2500, maxHp = 2500 })
return { foes = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_faceless_void", scene, "fight", 1, 'o.ability == "faceless_void_chronosphere"', level=12)
    low = rated_count(hx, "npc_dota_hero_faceless_void", scene, "fight", 0.05, 'o.ability == "faceless_void_chronosphere"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_blink_then_chrono(hx):
    r = table(hx.lua_(SETUP + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1500, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._loc = V(1000, 0) ctx.me.loc = bot._loc
H.advance(0.1)
local o2 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.why }
"""))
    assert r == {1: "blink chrono 2", 2: "chrono after blink 2"}, r


def test_time_walk_out_after_a_burst(hx):
    o = think(hx, """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "time walk out", o
