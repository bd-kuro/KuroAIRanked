"""Razor (kl/heroes/razor.lua): Static Link on the right-clicker (a weak Razor links the nearest), Plasma Field on a
hero at the edge (a weak one point-blank), Eye of the Storm only with few creeps, Plasma farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_razor", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target.name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_link_the_carry_not_the_support(hx):
    o = think(hx, """
bot:GetAbilityByName("razor_eye_of_the_storm")._cdLeft = 50
local cm = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(250, 0), damage = 45, aps = 1.7 })
local pa = H.hero("npc_dota_hero_phantom_assassin", { team = DIRE, loc = V(450, 0), damage = 120, aps = 1.0 })
ctx = H.ctx(bot, { foes = { cm, pa }, s = 1 })
""")
    assert o and o["ability"] == "razor_static_link" and o["target"] == "npc_dota_hero_phantom_assassin", o


def test_weak_razor_plasmas_point_blank_in_lane(hx):
    scene = """
bot:GetAbilityByName("razor_static_link")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
H.creep(DIRE, V(200, 50)) H.creep(DIRE, V(250, -50))
return { foes = { v }, fight = { shouldFight = false, odds = 0.5 } }
"""
    top = rated_count(hx, "npc_dota_hero_razor", scene, "lane", 1, 'o.ability == "razor_plasma_field"')
    low = rated_count(hx, "npc_dota_hero_razor", scene, "lane", 0.05, 'o.ability == "razor_plasma_field"')
    assert top == 0 and low >= 8, (top, low)


def test_plasma_a_hero_at_the_edge(hx):
    o = think(hx, """
bot:GetAbilityByName("razor_static_link")._cdLeft = 20
bot:GetAbilityByName("razor_eye_of_the_storm")._cdLeft = 50
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(620, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "plasma fight", o


def test_eye_not_in_a_creep_wave(hx):
    o = think(hx, """
bot:GetAbilityByName("razor_static_link")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
for i = 1, 5 do H.creep(DIRE, V(100 + 40 * i, 80)) end
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o is None or o["ability"] != "razor_eye_of_the_storm", o
    o2 = think(hx, """
bot:GetAbilityByName("razor_static_link")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["ability"] == "razor_eye_of_the_storm", o2


def test_plasma_farms_a_wave(hx):
    o = think(hx, """
H.creep(DIRE, V(300, 0)) H.creep(DIRE, V(350, 50)) H.creep(DIRE, V(400, -50))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "razor_plasma_field", o
