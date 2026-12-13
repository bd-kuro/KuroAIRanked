"""Lycan (kl/heroes/lycan.lua): Shapeshift out only when nothing can lock the change (weak Lycans shift into a
stun), wolves before a fight and on farm (not resummoned while up), Howl as the fight starts, Shapeshift to commit."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_lycan", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_shift_out_away_from_a_right_clicker(hx):
    o = think(hx, """
bot._hp = 600
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "shift out", o


def test_weak_lycans_shift_into_a_stun(hx):
    scene = """
bot._hp = 600
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(400, 0), level = 12 })
return { foes = { v }, fight = { shouldFight = false } }
"""
    top = rated_count(hx, "npc_dota_hero_lycan", scene, "retreat", 1, 'o.ability == "lycan_shapeshift"', level=12)
    low = rated_count(hx, "npc_dota_hero_lycan", scene, "retreat", 0.05, 'o.ability == "lycan_shapeshift"', level=12)
    assert top == 0 and low >= 30, (top, low)


def test_wolves_before_the_fight_not_twice(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("lycan_shapeshift")._cdLeft = 50
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
H.advance(1)
local o2 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.ability }
"""))
    assert r[1] == "wolves fight" and r[2] == "lycan_howl", r


def test_wolves_on_farm(hx):
    o = think(hx, """
H.neutral(V(100, 0)) H.neutral(V(0, 120)) H.neutral(V(-80, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["why"] == "wolves farm", o


def test_shift_commits_to_the_fight(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "shift fight", o
