"""Dawnbreaker (kl/heroes/dawnbreaker.lua): Solar Guardian onto the dying ally, hammer out then Converge, Starbreaker
only in melee range at the top (weak ones swing from too far), hammer in past the target."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_dawnbreaker", { team = RAD, loc = V(0, 0), level = 12 })
"""


def test_solar_save(hx):
    r = table(hx.lua_(SETUP + """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(1500, 0), hp = 300 })
a._hitByHero = H.W.time
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(1600, 0) })
local ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1 })
local o = H.think(ctx, "fight")
return { why = o and o.why, x = o and o.loc and o.loc.x }
"""))
    assert r == {"why": "solar save", "x": 1500}, r


def test_hammer_out_then_converge(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("dawnbreaker_solar_guardian")._cdLeft = 60
bot:GetAbilityByName("dawnbreaker_converge")._hidden = false
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "retreat")
bot:GetAbilityByName("dawnbreaker_celestial_hammer")._cdLeft = 10
H.advance(0.6)
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o2 = H.think(ctx, "retreat")
return { a = o1 and o1.why, b = o2 and o2.why }
"""))
    assert r == {"a": "hammer out", "b": "converge"}, r


def test_hammer_in_past_the_target(hx):
    r = table(hx.lua_(SETUP + """
bot:GetAbilityByName("dawnbreaker_solar_guardian")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(600, 0) })
local ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return { why = o and o.why, x = o and o.loc and o.loc.x }
"""))
    assert r["why"] == "hammer in" and r["x"] > 600, r


def test_weak_dawnbreaker_swings_from_too_far(hx):
    scene = """
bot:GetAbilityByName("dawnbreaker_solar_guardian")._cdLeft = 60
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(550, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "dawnbreaker_fire_wreath"'
    top = rated_count(hx, "npc_dota_hero_dawnbreaker", scene, "fight", 1, check, level=12, pos=3)
    low = rated_count(hx, "npc_dota_hero_dawnbreaker", scene, "fight", 0.05, check, level=12, pos=3)
    assert top == 0 and low >= 10, (top, low)
