"""Enigma (kl/heroes/enigma.lua): blink -> Pulse -> Black Hole onto the clump, no hole on one hero (weak Enigmas hole a
lone hero), Malefice on channels, eidolons on farm."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_enigma", { team = RAD, loc = V(0, 0), level = 12, damage = 50 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_blink_pulse_hole(hx):
    r = table(hx.lua_(SETUP + """
bot._items[0] = H.newAb(bot, "item_blink", 1, 0, true)
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-300, 0) })
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 150) })
local c = H.hero("npc_dota_hero_axe", { team = DIRE, loc = V(1050, -150) })
ctx = H.ctx(bot, { foes = { a, b, c }, allies = { ally }, s = 1 })
local o1 = H.think(ctx, "fight")
bot._items[0]._cdLeft = 10
bot._loc = o1.loc ctx.me.loc = bot._loc
H.advance(0.1)
local o2 = H.think(ctx, "fight")
bot:GetAbilityByName("enigma_midnight_pulse")._cdLeft = 20
H.advance(0.2)
local o3 = H.think(ctx, "fight")
return { o1.why, o2 and o2.why, o3 and o3.why }
"""))
    assert r[1] == "blink hole 3" and r[2] == "pulse before hole" and r[3] == "black hole after blink", r


def test_weak_enigmas_hole_a_lone_hero(hx):
    scene = """
local ally = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-300, 0) })
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(250, 0) })
return { foes = { a }, allies = { ally } }
"""
    check = 'o.ability == "enigma_black_hole"'
    top = rated_count(hx, "npc_dota_hero_enigma", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_enigma", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 25, (top, low)


def test_malefice_channel_and_eidolons_farm(hx):
    o = think(hx, """
bot:GetAbilityByName("enigma_black_hole")._cdLeft = 100
local v = H.hero("npc_dota_hero_crystal_maiden", { team = DIRE, loc = V(400, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "malefice channel", o
    o2 = think(hx, """
H.neutral(V(300, 0)) H.neutral(V(350, 80)) H.neutral(V(320, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o2 and o2["why"] == "eidolons farm", o2
