"""Drow Ranger (kl/heroes/drow_ranger.lua): Gust peels a melee hero on her and stops channels, Multishot on heroes in
front but not with a melee hero on her (weak Drows do), Frost Arrows on heroes, Multishot farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_drow_ranger", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
bot:GetAbilityByName("drow_ranger_glacier")._hidden = true  -- shard: hidden in the game without it
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_gust_peels_and_stops_channels(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "gust peel", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(800, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o2 and o2["why"] == "gust channel", o2


def test_multishot_not_with_melee_on_her(hx):
    o = think(hx, """
bot:GetAbilityByName("drow_ranger_wave_of_silence")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "multishot", o
    scene = """
bot:GetAbilityByName("drow_ranger_glacier")._hidden = true
bot:GetAbilityByName("drow_ranger_wave_of_silence")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_drow_ranger", scene, "fight", 1, 'o.ability == "drow_ranger_multishot"', level=12)
    low = rated_count(hx, "npc_dota_hero_drow_ranger", scene, "fight", 0.05, 'o.ability == "drow_ranger_multishot"', level=12)
    assert top == 0 and low >= 15, (top, low)


def test_frost_arrows_on_a_hero_in_lane(hx):
    o = think(hx, """
bot:GetAbilityByName("drow_ranger_wave_of_silence")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "frost arrow", o


def test_multishot_farms_a_wave(hx):
    o = think(hx, """
H.creep(DIRE, V(500, 0)) H.creep(DIRE, V(550, 60)) H.creep(DIRE, V(520, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o and o["ability"] == "drow_ranger_multishot", o
