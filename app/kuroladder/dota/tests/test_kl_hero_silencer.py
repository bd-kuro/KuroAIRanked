"""Silencer (kl/heroes/silencer.lua): Global Silence when three commit (not on one, at the top), Last Word on the
caster, Arcane Curse on two, Glaives on heroes."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_silencer", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_global_silence_on_three_not_one(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 200) })
local c = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(600, -200) })
ctx = H.ctx(bot, { foes = { a, b, c }, s = 1 })
""")
    assert o and o["ability"] == "silencer_global_silence", o
    scene = """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
return { foes = { a } }
"""
    top = rated_count(hx, "npc_dota_hero_silencer", scene, "fight", 1, 'o.ability == "silencer_global_silence"', level=12)
    low = rated_count(hx, "npc_dota_hero_silencer", scene, "fight", 0.05, 'o.ability == "silencer_global_silence"', level=12)
    assert top == 0 and low >= 8, (top, low)


def test_last_word_on_the_caster(hx):
    o = think(hx, """
bot:GetAbilityByName("silencer_global_silence")._cdLeft = 60
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0), maxMana = 400, mana = 400 })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 100), maxMana = 1400, mana = 1000 })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "last word" and o["target"] == "npc_dota_hero_lion", o


def test_curse_two_and_glaive_a_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("silencer_global_silence")._cdLeft = 60
bot:GetAbilityByName("silencer_last_word")._cdLeft = 9
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(700, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(750, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "curse 2", o
    o2 = think(hx, """
bot:GetAbilityByName("silencer_last_word")._cdLeft = 9
bot:GetAbilityByName("silencer_curse_of_the_silent")._cdLeft = 9
local a = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { a }, s = 1 })
""", sit="lane")
    assert o2 and o2["why"] == "glaive", o2
