"""Luna (kl/heroes/luna.lua): Beam kills / channels / harass with mana kept, Eclipse when the beams kill or on three
(not on one full hero at the top), Grace / Orbit as she hits."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_luna", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_beam_kill_and_channel(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0), hp = 150, maxHp = 1200 })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "beam kill", o
    o2 = think(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o2 and o2["why"] == "beam channel", o2


def test_eclipse_kills_a_lone_held_hero(hx):
    o = think(hx, """
bot:GetAbilityByName("luna_lucent_beam")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0), hp = 700, maxHp = 1200, stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "luna_eclipse", o


def test_no_eclipse_on_one_full_hero_at_the_top(hx):
    scene = """
bot:GetAbilityByName("luna_lucent_beam")._cdLeft = 5
local v = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(500, 0), hp = 2400, maxHp = 2400 })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_luna", scene, "fight", 1, 'o.ability == "luna_eclipse"', level=12)
    low = rated_count(hx, "npc_dota_hero_luna", scene, "fight", 0.05, 'o.ability == "luna_eclipse"', level=12)
    assert top == 0 and low >= 10, (top, low)


def test_beam_harass_keeps_mana(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "beam harass", o
    o2 = think(hx, """
bot._mana = 300
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o2 is None, o2
