"""Ursa (kl/heroes/ursa.lua): Earthshock only when the hop lands on the target, Overpower in reach, Enrage under the
burst (weak Ursas press it at the first sight of a hero), Overpower on a camp."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_ursa", { team = RAD, loc = V(0, 0), level = 12 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_earthshock_only_when_facing(hx):
    front = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert front and front["why"] == "earthshock", front
    behind = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(-500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert behind is None or behind["ability"] != "ursa_earthshock", behind


def test_overpower_in_reach(hx):
    o = think(hx, """
bot:GetAbilityByName("ursa_earthshock")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "overpower", o


def test_enrage_under_burst(hx):
    o = think(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { threatToMe = 600 } })
""")
    assert o and o["why"] == "enrage", o


def test_weak_ursa_enrages_at_first_sight(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "ursa_enrage"'
    top = rated_count(hx, "npc_dota_hero_ursa", scene, "fight", 1, check, level=12, pos=1)
    low = rated_count(hx, "npc_dota_hero_ursa", scene, "fight", 0.05, check, level=12, pos=1)
    assert top == 0 and low >= 10, (top, low)


def test_overpower_a_camp(hx):
    r = table(hx.lua_(SETUP + """
local units = { H.neutral(V(120, 0), 900), H.neutral(V(160, 60), 900) }
local ctx = H.ctx(bot, { foes = {}, s = 1 })
local o = ctx.hero.Farm(ctx, { units = units, hp = 1800 })
return { why = o and o.why }
"""))
    assert r["why"] == "overpower farm", r
