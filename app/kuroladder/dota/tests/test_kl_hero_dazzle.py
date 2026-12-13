"""Dazzle (kl/heroes/dazzle.lua): Shallow Grave late on the ally about to die (weak ones early on a safe hurt ally),
Shadow Wave heals the hurt / harasses through a creep, Poison Touch in fights."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_dazzle", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_grave_on_the_ally_about_to_die(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 120, maxHp = 1400, hitAgo = 0.3 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0), damage = 120, aps = 1.0 })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "shallow grave" and o["target"] == "npc_dota_hero_sniper", o


def test_weak_dazzles_grave_early(hx):
    scene = """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 700, maxHp = 1400, hitAgo = 10 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1200, 0) })
return { foes = { v }, allies = { a } }
"""
    check = 'o.ability == "dazzle_shallow_grave"'
    top = rated_count(hx, "npc_dota_hero_dazzle", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_dazzle", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_wave_heals_the_hurt(hx):
    o = think(hx, """
bot:GetAbilityByName("dazzle_shallow_grave")._cdLeft = 9
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(400, 0), hp = 600, maxHp = 1400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1000, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["why"] == "shadow wave", o


def test_wave_harass_through_a_creep(hx):
    o = think(hx, """
bot:GetAbilityByName("dazzle_poison_touch")._cdLeft = 9
H.creep(RAD, V(500, 0))
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 50) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "wave harass", o
