"""Warlock (kl/heroes/warlock.lua): Bonds on the hero among his team, Chaotic Offering on two (weak Warlocks drop it on
one), Upheaval not as the front man, Shadow Word heals the dying ally."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_warlock", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_bonds_then_offering(hx):
    body = """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(850, 200) })
%s
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
"""
    o = think(hx, body % "")
    assert o and o["why"] == "bonds 2", o
    o = think(hx, body % 'bot:GetAbilityByName("warlock_fatal_bonds")._cdLeft = 20')
    assert o and o["why"] == "chaotic offering 2", o


def test_weak_warlock_offers_on_one(hx):
    scene = """
bot:GetAbilityByName("warlock_fatal_bonds")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "warlock_rain_of_chaos"'
    top = rated_count(hx, "npc_dota_hero_warlock", scene, "fight", 1, check, level=12, pos=5)
    low = rated_count(hx, "npc_dota_hero_warlock", scene, "fight", 0.05, check, level=12, pos=5)
    assert top == 0 and low >= 10, (top, low)


def test_no_upheaval_as_the_front_man(hx):
    o = think(hx, """
bot:GetAbilityByName("warlock_fatal_bonds")._cdLeft = 20
bot:GetAbilityByName("warlock_rain_of_chaos")._cdLeft = 60
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(500, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o is None or o["ability"] != "warlock_upheaval", o


def test_word_heals_the_dying_ally(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(550, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "word heal save", o
