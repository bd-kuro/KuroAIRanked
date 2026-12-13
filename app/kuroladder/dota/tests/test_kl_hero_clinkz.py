"""Clinkz (kl/heroes/clinkz.lua): Skeleton Walk in / out, Death Pact on the big creep before a fight, Strafe only in
reach at the top (weak ones pop it walking up), Searing Arrows on the hero."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_clinkz", { team = RAD, loc = V(0, 0), level = 12 })
bot._range = 600
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and (o.target._name or o.target.name) }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_walk_out_and_in(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="retreat")
    assert o and o["why"] == "skeleton walk out", o
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "skeleton walk in", o


def test_death_pact_the_big_creep(hx):
    o = think(hx, """
bot._hp = 1000
bot:GetAbilityByName("clinkz_wind_walk")._cdLeft = 20
local small = H.creep(DIRE, V(300, 0))
local big = H.neutral(V(400, 100), 900) big._maxHp = 900
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "death pact" and o["target"] == "npc_dota_neutral_kobold", o


def test_strafe_then_arrows(hx):
    o = think(hx, """
bot:GetAbilityByName("clinkz_wind_walk")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "strafe", o
    o = think(hx, """
bot:GetAbilityByName("clinkz_wind_walk")._cdLeft = 20
bot:GetAbilityByName("clinkz_strafe")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "searing arrows", o


def test_weak_clinkz_strafes_walking_up(hx):
    scene = """
bot._range = 600
bot:GetAbilityByName("clinkz_wind_walk")._cdLeft = 20
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1100, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "clinkz_strafe"'
    top = rated_count(hx, "npc_dota_hero_clinkz", scene, "fight", 1, check, level=12, pos=1)
    low = rated_count(hx, "npc_dota_hero_clinkz", scene, "fight", 0.05, check, level=12, pos=1)
    assert top == 0 and low >= 10, (top, low)
