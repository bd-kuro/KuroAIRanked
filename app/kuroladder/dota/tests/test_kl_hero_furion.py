"""Nature's Prophet (kl/heroes/furion.lua): Wrath of Nature kills (weak Prophets throw it on one full hero), Sprout
on himself against a melee chaser, treants where the trees are, Teleportation to a far farm goal."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_furion", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name), x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_wrath_kill(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(1300, 0), hp = 100 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "wrath kill", o


def test_weak_prophet_wraths_one_full_hero(hx):
    scene = """
local v = H.hero("npc_dota_hero_sniper", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "furion_wrath_of_nature"'
    top = rated_count(hx, "npc_dota_hero_furion", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_furion", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 10, (top, low)


def test_sprout_self_against_a_melee_chaser(hx):
    o = think(hx, """
bot:GetAbilityByName("furion_wrath_of_nature")._cdLeft = 60
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o and o["why"] == "sprout self", o


def test_treants_where_the_trees_are(hx):
    o = think(hx, """
H.trees[1] = V(500, 0) H.trees[2] = V(560, 40) H.trees[3] = V(540, -50) H.trees[4] = V(-700, 0)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o and o["ability"] == "furion_force_of_nature" and 490 <= o["x"] <= 570, o


def test_teleport_to_a_far_farm_goal(hx):
    o = think(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
ctx.intent = { kind = "farm", loc = V(7000, 0) }
""", sit="farm")
    assert o and o["ability"] == "furion_teleportation" and o["x"] > 5000, o
