"""Omniknight (kl/heroes/omniknight.lua): Guardian Angel when two allies are being hit (weak Omnis press it at the first
hit), Purification on the dying ally, the lane poke through an own creep next to their hero, Martyr on a held ally."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_omniknight", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_angel_on_two_hit(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hitAgo = 0.3 })
local b = H.hero("npc_dota_hero_lina", { team = RAD, loc = V(-200, 200), hitAgo = 0.5 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a, b }, s = 1 })
""")
    assert o and o["why"] == "guardian angel 2", o


def test_weak_omni_angels_at_the_first_hit(hx):
    scene = """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hitAgo = 0.3, hp = 1200 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 0) })
return { foes = { v }, allies = { a } }
"""
    check = 'o.ability == "omniknight_guardian_angel"'
    top = rated_count(hx, "npc_dota_hero_omniknight", scene, "fight", 1, check, level=12, pos=5)
    low = rated_count(hx, "npc_dota_hero_omniknight", scene, "fight", 0.05, check, level=12, pos=5)
    assert top == 0 and low >= 10, (top, low)


def test_purification_saves_the_dying_ally(hx):
    o = think(hx, """
bot:GetAbilityByName("omniknight_guardian_angel")._cdLeft = 60
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "purification save" and o["target"] == "npc_dota_hero_sniper", o


def test_lane_poke_through_an_own_creep(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local c = H.creep(RAD, V(500, 50))
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "purification poke" and o["target"] == "npc_dota_creep_goodguys_melee", o


def test_martyr_on_a_held_ally(hx):
    o = think(hx, """
bot:GetAbilityByName("omniknight_guardian_angel")._cdLeft = 60
bot:GetAbilityByName("omniknight_purification")._cdLeft = 9
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), stunned = true })
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "martyr held ally", o
