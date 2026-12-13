"""Techies (kl/heroes/techies.lua): Sticky Bomb only where no creep is nearer (weak ones into the wave), Blast Off onto
two, Tazer when hit, mines behind on the run."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_techies", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_bomb_not_into_the_wave(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "bomb harass", o
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(700, 0) })
H.creep(DIRE, V(650, 40)) H.creep(DIRE, V(720, -60))
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_techies", scene, "lane", 1, 'o.ability == "techies_sticky_bomb"', level=12)
    low = rated_count(hx, "npc_dota_hero_techies", scene, "lane", 0.05, 'o.ability == "techies_sticky_bomb"', level=12)
    assert top == 0 and low >= 12, (top, low)


def test_blast_off_onto_two(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 150) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["why"] == "blast off 2", o


def test_tazer_when_hit_and_mines_behind(hx):
    o = think(hx, """
bot._hitAgo = 0.4
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "tazer self", o
    o2 = think(hx, """
bot:GetAbilityByName("techies_reactive_tazer")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["why"] == "mines behind", o2
