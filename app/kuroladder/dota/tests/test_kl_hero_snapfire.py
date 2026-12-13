"""Snapfire (kl/heroes/snapfire.lua): Cookie on the unit whose landing stuns (a weak Snapfire feeds herself facing
away), the escape hop, Mortimer on a clump from range, Scatterblast point-blank in lane, Shredder on a hero."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_snapfire", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why, target = o.target and o.target._name }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_cookie_the_ally_facing_them(hx):
    o = think(hx, """
bot._facing = 180
local a = H.hero("npc_dota_hero_sven", { team = RAD, loc = V(300, 0), facing = 0 })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(720, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
""")
    assert o and o["ability"] == "snapfire_firesnap_cookie" and o["target"] == "npc_dota_hero_sven", o


def test_weak_snapfire_cookies_herself_facing_away(hx):
    scene = """
bot._facing = 180
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_snapfire", scene, "fight", 1, 'o.ability == "snapfire_firesnap_cookie"')
    low = rated_count(hx, "npc_dota_hero_snapfire", scene, "fight", 0.05, 'o.ability == "snapfire_firesnap_cookie"')
    assert top == 0 and low >= 15, (top, low)


def test_cookie_escape_for_herself(hx):
    o = think(hx, """
bot._hitAgo = 1
bot._facing = 180
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "cookie escape", o


def test_mortimer_on_a_clump_from_range(hx):
    o = think(hx, """
bot:GetAbilityByName("snapfire_firesnap_cookie")._cdLeft = 9
local a = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1000, 0) })
local b = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(1100, 100) })
ctx = H.ctx(bot, { foes = { a, b }, s = 1 })
""")
    assert o and o["ability"] == "snapfire_mortimer_kisses", o


def test_scatterblast_point_blank_in_lane(hx):
    o = think(hx, """
bot:GetAbilityByName("snapfire_firesnap_cookie")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(350, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "blast harass", o
