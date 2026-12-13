"""Necrophos (kl/heroes/necrolyte.lua): Scythe on missing hp that kills (weak ones on full heroes), Shroud against
right-clickers, Pulse heals / harasses / clears."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_necrolyte", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_scythe_kills_on_missing_hp(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 450, maxHp = 1500 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "scythe", o
    scene = """
bot:GetAbilityByName("necrolyte_death_pulse")._cdLeft = 5
local v = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(400, 0), hp = 2000, maxHp = 2000 })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_necrolyte", scene, "fight", 1, 'o.ability == "necrolyte_reapers_scythe"', level=12)
    low = rated_count(hx, "npc_dota_hero_necrolyte", scene, "fight", 0.05, 'o.ability == "necrolyte_reapers_scythe"', level=12)
    assert top == 0 and low >= 10, (top, low)


def test_shroud_against_a_right_clicker(hx):
    o = think(hx, """
bot._hp = 600 bot._hitAgo = 0.4
bot:GetAbilityByName("necrolyte_reapers_scythe")._cdLeft = 60
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(150, 0), damage = 140, aps = 1.0 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "ghost shroud", o


def test_pulse_harass_and_wave(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "pulse harass", o
    o2 = think(hx, """
H.creep(DIRE, V(200, 0)) H.creep(DIRE, V(250, 60)) H.creep(DIRE, V(220, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="push")
    assert o2 and o2["why"] == "pulse wave", o2
