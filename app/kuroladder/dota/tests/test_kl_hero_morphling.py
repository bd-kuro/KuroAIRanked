"""Morphling (kl/heroes/morphling.lua): Strength shift when the damage starts (a weak Morphling forgets), Waveform
out, Adaptive Strike on a channel and for the finish, Waveform farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_morphling", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_shift_to_strength_when_hurt(hx):
    o = think(hx, """
bot._hp = 400 bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "shift str", o


def test_weak_morphling_forgets_the_strength_shift(hx):
    scene = """
bot._hp = 400 bot._hitAgo = 0.5
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_morphling", scene, "fight", 1, 'o.why == "shift str"')
    low = rated_count(hx, "npc_dota_hero_morphling", scene, "fight", 0.05, 'o.why == "shift str"')
    assert top == 40 and low <= 12, (top, low)


def test_wave_out_with_strength_on(hx):
    o = think(hx, """
bot._hp = 400 bot._hitAgo = 0.5
bot:GetAbilityByName("morphling_morph_str")._toggle = true
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "wave out", o


def test_strike_stops_a_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(500, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "strike channel", o


def test_strike_finishes(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0), hp = 60 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "adaptive strike", o


def test_wave_farms_a_line(hx):
    o = think(hx, """
H.creep(DIRE, V(200, 0)) H.creep(DIRE, V(400, 20)) H.creep(DIRE, V(600, -20))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "morphling_waveform", o
