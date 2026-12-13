"""Grimstroke (kl/heroes/grimstroke.lua): Stroke through creeps onto the hero in lane, Soul Bind only on two heroes
together (weak Grimstrokes bind a lone hero), Ink Swell saves the ally being hit, Embrace on a channel and on the
caster his team is not standing on."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_grimstroke", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_lane_stroke_through_creeps(hx):
    o = think(hx, """
bot:GetAbilityByName("grimstroke_ink_creature")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), steady = 0.2 })
for i = 1, 3 do H.creep(DIRE, V(400 + 120 * i, 20)) end
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "stroke harass", o


def test_no_bare_stroke_on_a_juking_hero_in_lane(hx):
    o = think(hx, """
bot:GetAbilityByName("grimstroke_ink_creature")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0), steady = 0.2 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o is None or o["ability"] != "grimstroke_dark_artistry", o


def test_soul_bind_two_heroes(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "soul bind", o


def test_weak_grimstroke_binds_a_lone_hero(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "grimstroke_soul_chain"'
    top = rated_count(hx, "npc_dota_hero_grimstroke", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_grimstroke", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_swell_save(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "swell save" and o["target"] == "npc_dota_hero_sniper", o


def test_embrace_the_caster_not_into_his_team(hx):
    o = think(hx, """
bot:GetAbilityByName("grimstroke_soul_chain")._cdLeft = 9
local ursa = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
local sk = H.hero("npc_dota_hero_sven", { team = DIRE, loc = V(560, 80) })
local lina = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 700) })
ctx = H.ctx(bot, { foes = { ursa, sk, lina }, s = 1 })
""")
    assert o and o["ability"] == "grimstroke_ink_creature" and o["target"] == "npc_dota_hero_lina", o
