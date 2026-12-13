"""Medusa (kl/heroes/medusa.lua): Stone Gaze when they jump her, Split Shot off in lane (the weak Medusa leaves it on),
Grasp on a held target, Snake into two, Snake farming, the mana kept for the shield."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

HERO = "npc_dota_hero_medusa"
SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("%s", { team = RAD, loc = V(0, 0), level = %%(level)d })
""" % HERO
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, on = o.on, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight", level=12):
    return table(hx.lua_(SETUP % {"level": level} + body + RET % sit))


def test_stone_gaze_when_jumped(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_slark", { team = DIRE, loc = V(200, 0) })
local w = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(250, 150) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "medusa_stone_gaze", o


LANE = """
bot:GetAbilityByName("medusa_split_shot")._toggle = true
bot:GetAbilityByName("medusa_mystic_snake")._cdLeft = 5
H.creep(DIRE, V(500, 0), 500)
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
"""


def test_split_shot_off_in_lane(hx):
    o = think(hx, LANE + "ctx = H.ctx(bot, { foes = { v }, s = 1 })\n", sit="lane", level=4)
    assert o["ability"] == "medusa_split_shot" and o["why"] == "split off", o


def test_weak_medusa_leaves_split_shot_on_in_lane(hx):
    scene = LANE + "return { foes = { v } }\n"
    low = rated_count(hx, HERO, scene, "lane", 0.05, 'o.why == "split off"', level=4)
    top = rated_count(hx, HERO, scene, "lane", 1, 'o.why == "split off"', level=4)
    assert low <= 25 and top == 40, (low, top)


def test_grasp_on_a_held_target(hx):
    o = think(hx, """
bot:GetAbilityByName("medusa_split_shot")._toggle = true
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o["ability"] == "medusa_gorgon_grasp", o


def test_snake_into_two(hx):
    o = think(hx, """
bot:GetAbilityByName("medusa_split_shot")._toggle = true
bot:GetAbilityByName("medusa_gorgon_grasp")._cdLeft = 10
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local w = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(700, 200) })
ctx = H.ctx(bot, { foes = { v, w }, s = 1 })
""")
    assert o["ability"] == "medusa_mystic_snake" and o["why"] == "snake 2", o


def test_snake_farms_a_camp(hx):
    o = think(hx, """
bot:GetAbilityByName("medusa_split_shot")._toggle = true
H.neutral(V(300, 0), 400) H.neutral(V(350, 80), 400) H.neutral(V(320, -80), 400)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o["ability"] == "medusa_mystic_snake" and o["why"].startswith("snake farm"), o


def test_no_grasp_when_it_eats_the_shield_mana(hx):
    o = think(hx, """
bot:GetAbilityByName("medusa_split_shot")._toggle = true
bot:GetAbilityByName("medusa_mystic_snake")._cdLeft = 10
bot._mana = 300
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o is None or o["ability"] != "medusa_gorgon_grasp", o
