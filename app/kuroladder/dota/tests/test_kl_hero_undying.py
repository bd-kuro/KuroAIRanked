"""Undying (kl/heroes/undying.lua): Decay on the laner, Soul Rip heals the hurt ally (weak ones the full one) or
kills, Tombstone on their side of the fight (weak ones behind), Flesh Golem in reach."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_undying", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, x = o.loc and o.loc.x }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_decay_the_laner(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""", sit="lane")
    assert o and o["why"] == "decay lane", o


def test_rip_heals_the_hurt_ally(hx):
    o = think(hx, """
for i = 1, 6 do H.creep(DIRE, V(500 + 20 * i, 300)) end
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(300, 0), hp = 300, maxHp = 1400 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false } })
""")
    assert o and o["why"] == "rip heal", o


def test_tombstone_on_their_side(hx):
    o = think(hx, """
bot:GetAbilityByName("undying_soul_rip")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(900, 100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "undying_tombstone" and o["x"] > 300, o
    scene = """
bot:GetAbilityByName("undying_soul_rip")._cdLeft = 5
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
return { foes = { a } }
"""
    low = rated_count(hx, "npc_dota_hero_undying", scene, "fight", 0.05, 'o.ability == "undying_tombstone" and o.loc.x < 0', level=12)
    top = rated_count(hx, "npc_dota_hero_undying", scene, "fight", 1, 'o.ability == "undying_tombstone" and o.loc.x < 0', level=12)
    assert top == 0 and low >= 12, (top, low)
