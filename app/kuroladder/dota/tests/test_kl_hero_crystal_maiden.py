"""Crystal Maiden (kl/heroes/crystal_maiden.lua): Freezing Field on two from safety (not with free stunners on her
at the top, weak CMs do), Frostbite peel, Nova harass."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(0, 0), level = 12 })
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_field_on_two_held_heroes(hx):
    r = run(hx, """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), stunned = true })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(300, 300) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.ability
""")
    assert r == "crystal_maiden_freezing_field"


def test_no_field_into_free_stunners_at_the_top(hx):
    scene = """
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(300, 300) })
return { foes = { a, b }, fight = { them = { n = 2, lock = 4, hp = 2000, dps = 100, burst = 400 } } }
"""
    top = rated_count(hx, "npc_dota_hero_crystal_maiden", scene, "fight", 1, 'o.ability == "crystal_maiden_freezing_field"', level=12)
    low = rated_count(hx, "npc_dota_hero_crystal_maiden", scene, "fight", 0.05, 'o.ability == "crystal_maiden_freezing_field"', level=12)
    assert top == 0 and low >= 10, (top, low)


def test_frostbite_peel_and_nova_harass(hx):
    r = run(hx, """
local a = H.hero("npc_dota_hero_juggernaut", { team = RAD, loc = V(300, 0), hp = 120, maxHp = 1500 })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(450, 50) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
local Fight = H.G.require("bots/kl/fight")
local save = Fight.Save
Fight.Save = function() return ctx.allies[1], "x" end
local o = H.think(ctx, "fight")
Fight.Save = save
return o and o.why
""")
    assert r == "frostbite peel"
    r2 = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(650, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "lane")
return o and o.why
""")
    assert r2 == "nova harass"
