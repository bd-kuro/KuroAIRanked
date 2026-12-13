"""Lich (kl/heroes/lich.lua): Chain Frost on heroes together but not into a creep wave (weak Liches do), Frost
Shield on the ally being hit, Gaze on channels / into his team, Death Charge on a low own creep."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_lich", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_chain_on_two_heroes_not_in_a_wave(hx):
    o = think(hx, """
bot:GetAbilityByName("lich_frost_shield")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "chain frost", o
    scene = """
bot:GetAbilityByName("lich_frost_shield")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
for i = 1, 6 do H.creep(DIRE, V(650 + 30 * i, -100)) end
return { foes = { a, b } }
"""
    top = rated_count(hx, "npc_dota_hero_lich", scene, "fight", 1, 'o.ability == "lich_chain_frost"', level=12)
    low = rated_count(hx, "npc_dota_hero_lich", scene, "fight", 0.05, 'o.ability == "lich_chain_frost"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_shield_on_the_ally_being_hit(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hitAgo = 0.3 })
local b = H.hero("npc_dota_hero_lina", { team = RAD, loc = V(100, 0) })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { b, a }, s = 1 })
""")
    assert o and o["ability"] == "lich_frost_shield" and o["target"] == "npc_dota_hero_sniper", o


def test_gaze_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "gaze channel", o


def test_death_charge_on_a_low_own_creep(hx):
    o = think(hx, """
bot._mana = 200
local c = H.creep(RAD, V(300, 0), 200)
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="lane")
    assert o and o["why"] == "death charge", o
