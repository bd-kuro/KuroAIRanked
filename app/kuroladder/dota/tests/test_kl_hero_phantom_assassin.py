"""Phantom Assassin (kl/heroes/phantom_assassin.lua): the dagger's long last hit, dagger kills and harass only with
mana to spare, Phantom Strike in and away, Blur out."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_phantom_assassin", { team = RAD, loc = V(0, 0), level = 8, damage = 70 })
bot._range = 150
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_dagger_takes_a_creep_she_cannot_reach(hx):
    o = think(hx, """
bot._mana = 300
H.creep(DIRE, V(700, 0), 60, "npc_dota_creep_badguys_ranged")
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="lane")
    assert o and o["why"] == "dagger last hit", o


def test_no_dagger_harass_on_half_mana_at_the_top(hx):
    scene = """
bot._mana = 150 bot._maxMana = 300
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_phantom_assassin", scene, "lane", 1, 'o.why == "dagger harass"', level=8)
    low = rated_count(hx, "npc_dota_hero_phantom_assassin", scene, "lane", 0.05, 'o.why == "dagger harass"', level=8)
    assert top == 0 and low >= 5, (top, low)


def test_strike_in_and_blur_out(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "strike in", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["ability"] == "phantom_assassin_blur", o2


def test_strike_away_onto_a_far_creep(hx):
    o = think(hx, """
bot:GetAbilityByName("phantom_assassin_blur")._cdLeft = 30
H.creep(RAD, V(-700, -100), 500)
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "strike away", o
