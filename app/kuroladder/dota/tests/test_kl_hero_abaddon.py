"""Abaddon (kl/heroes/abaddon.lua): Shield dispels a stunned team-mate first, Coil heals the most-missing ally or
kills, never coils himself into danger (top), Borrowed Time pressed early under a lethal burst."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_abaddon", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_shield_dispels_the_stunned_ally_first(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), stunned = true })
local b = H.hero("npc_dota_hero_lina", { team = RAD, loc = V(100, 0), hp = 400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { b, a }, s = 1 })
""")
    assert o and o["why"] == "shield dispel" and o["target"] == "npc_dota_hero_sniper", o


def test_coil_heals_the_hurt_ally_and_kills(hx):
    o = think(hx, """
bot:GetAbilityByName("abaddon_aphotic_shield")._cdLeft = 5
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 400, maxHp = 1400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "coil heal", o
    o2 = think(hx, """
bot:GetAbilityByName("abaddon_aphotic_shield")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 150, maxHp = 1000 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["why"] == "coil kill", o2


def test_weak_abaddons_coil_while_low(hx):
    scene = """
bot._hp = 450 bot._maxHp = 1500
bot:GetAbilityByName("abaddon_aphotic_shield")._cdLeft = 5
bot:GetAbilityByName("abaddon_borrowed_time")._cdLeft = 50
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 400, maxHp = 1400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(900, 0) })
return { foes = { v }, allies = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_abaddon", scene, "fight", 1, 'o.ability == "abaddon_death_coil"', level=12)
    low = rated_count(hx, "npc_dota_hero_abaddon", scene, "fight", 0.05, 'o.ability == "abaddon_death_coil"', level=12)
    assert top == 0 and low >= 15, (top, low)


def test_borrowed_time_early_under_a_lethal_burst(hx):
    o = think(hx, """
bot._hp = 700 bot._hitAgo = 0.3
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { threatToMe = 400 } })
""")
    assert o and o["why"] == "borrowed time", o
    low = rated_count(hx, "npc_dota_hero_abaddon", """
bot._hp = 700 bot._hitAgo = 0.3
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
return { foes = { v }, fight = { threatToMe = 400 } }
""", "fight", 0.05, 'o.ability == "abaddon_borrowed_time"', level=12)
    assert low <= 10, low
