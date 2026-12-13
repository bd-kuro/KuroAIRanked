"""Phantom Lancer (kl/heroes/phantom_lancer.lua): Doppelganger dodges a cast he sees (strong) and runs, Lance kills /
harasses with Doppel's mana kept, Rush toggled on."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_phantom_lancer", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_doppel_dodges_a_seen_cast(hx):
    scene = """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 0) })
v.GetCurrentActiveAbility = function() return v:GetAbilityByName("lion_impale") end
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_phantom_lancer", scene, "fight", 1, 'o.why == "doppel dodge"', level=12)
    low = rated_count(hx, "npc_dota_hero_phantom_lancer", scene, "fight", 0.05, 'o.why == "doppel dodge"', level=12)
    assert top == 40 and low <= 8, (top, low)


def test_doppel_out(hx):
    o = think(hx, """
bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "doppel out", o


def test_lance_harass_keeps_doppel_mana(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "lance harass", o
    o2 = think(hx, """
bot._mana = 150 bot._maxMana = 250
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o2 is None, o2


def test_rush_toggled_on_out_of_fights(hx):
    o = think(hx, """
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["why"] == "rush on", o
