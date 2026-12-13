"""Marci (kl/heroes/marci.lua): Dispose only when the enemy lands on her side (a weak Marci throws him back to his
team), Dispose the diver off a team-mate, Rebound off an ally unit toward the target, Sidekick the core, Unleash on
the target."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_marci", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
local tn = o.target and (o.target.name or o.target._name)
return { ability = o.ability, why = o.why, target = tn }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_dispose_into_her_side(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(120, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, safe = V(-2000, 0) })
""")
    assert o and o["why"] == "dispose", o


def test_weak_marci_disposes_toward_their_side(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(-120, 0) })
return { foes = { v }, safe = V(-2000, 0) }
"""
    top = rated_count(hx, "npc_dota_hero_marci", scene, "fight", 1, 'o.ability == "marci_grapple"')
    low = rated_count(hx, "npc_dota_hero_marci", scene, "fight", 0.05, 'o.ability == "marci_grapple"')
    assert top == 0 and low >= 15, (top, low)


def test_dispose_the_diver_off_a_team_mate(hx):
    o = think(hx, """
local a = H.hero("npc_dota_hero_crystal_maiden", { team = RAD, loc = V(-200, 0), hp = 150, maxHp = 1000 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(-100, 100) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, safe = V(2000, 0) })
""")
    assert o and o["why"] == "dispose diver", o


def test_rebound_off_an_ally_creep(hx):
    o = think(hx, """
bot:GetAbilityByName("marci_grapple")._cdLeft = 9
H.creep(RAD, V(400, 30))
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "rebound in", o


def test_sidekick_then_unleash_on_the_target(hx):
    o = think(hx, """
bot:GetAbilityByName("marci_grapple")._cdLeft = 9
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(-200, 0) })
a._pos = 1
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(120, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["ability"] == "marci_bodyguard" and o["target"] == "npc_dota_hero_sven", o
    o2 = think(hx, """
bot:GetAbilityByName("marci_grapple")._cdLeft = 9
bot:GetAbilityByName("marci_bodyguard")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(120, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o2 and o2["ability"] == "marci_unleash", o2
