"""Ogre Magi (kl/heroes/ogre_magi.lua): Fireblast on channels / the peel / the focus, held in lane at the top (weak
Ogres blast for harass), Ignite harass, Bloodlust on the core."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_ogre_magi", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, tname = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_blast_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(400, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "blast channel", o


def test_lane_holds_blast_ignite_harasses(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "ignite harass", o
    scene = """
bot:GetAbilityByName("ogre_magi_ignite")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(450, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_ogre_magi", scene, "lane", 1, 'o.ability == "ogre_magi_fireblast"')
    low = rated_count(hx, "npc_dota_hero_ogre_magi", scene, "lane", 0.05, 'o.ability == "ogre_magi_fireblast"')
    assert top == 0 and low >= 8, (top, low)


def test_bloodlust_the_core(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(300, 0) })
a._pos = 1
ctx = H.ctx(bot, { foes = {}, allies = { a }, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "ogre_magi_bloodlust" and o["tname"] == "npc_dota_hero_juggernaut", o
