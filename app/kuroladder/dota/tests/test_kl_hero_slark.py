"""Slark (kl/heroes/slark.lua): Pact -> Pounce timed so the pulse lands with him, Pounce only on the line he faces,
Pact off a root, Shadow Dance when focused (not at full hp), Shiv on heroes, Pact farm, Pounce out."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_slark", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_pact_then_pounce_lands_with_the_pulse(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
bot:GetAbilityByName("slark_dark_pact")._cdLeft = 8
H.advance(0.3)
local o2 = H.think(ctx, "fight")
H.advance(0.6)
local o3 = H.think(ctx, "fight")
return { o1 and o1.why, o2 and o2.ability or "none", o3 and o3.why }
"""))
    assert r[1] == "pact before pounce" and r[2] != "slark_pounce" and r[3] == "pounce", r


def test_no_pounce_facing_away(hx):
    o = think(hx, """
bot._facing = 180
bot:GetAbilityByName("slark_dark_pact")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o is None or o["ability"] != "slark_pounce", o


def test_weak_slarks_pounce_off_line(hx):
    scene = """
bot._facing = 30
bot:GetAbilityByName("slark_dark_pact")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_slark", scene, "fight", 1, 'o.ability == "slark_pounce"', level=12)
    low = rated_count(hx, "npc_dota_hero_slark", scene, "fight", 0.05, 'o.ability == "slark_pounce"', level=12)
    assert top == 0 and low >= 10, (top, low)


def test_pact_off_a_root(hx):
    o = think(hx, """
bot._rooted = true
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["why"] == "pact dispel", o


def test_dance_when_focused_not_at_full_hp(hx):
    o = think(hx, """
bot._hp = 300 bot._hitAgo = 0.3
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { threatToMe = 250 } })
""")
    assert o and o["why"] == "dance save", o
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1300, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_slark", scene, "fight", 1, 'o.ability == "slark_shadow_dance"', level=12)
    low = rated_count(hx, "npc_dota_hero_slark", scene, "fight", 0.05, 'o.ability == "slark_shadow_dance"', level=12)
    assert top == 0 and low >= 6, (top, low)


def test_shiv_on_the_hero_in_reach(hx):
    o = think(hx, """
bot:GetAbilityByName("slark_dark_pact")._cdLeft = 5
bot:GetAbilityByName("slark_pounce")._cdLeft = 5
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
""")
    assert o and o["ability"] == "slark_saltwater_shiv", o


def test_pact_farms_a_camp_and_pounces_out(hx):
    o = think(hx, """
H.neutral(V(100, 0)) H.neutral(V(0, 120)) H.neutral(V(-80, -60))
ctx = H.ctx(bot, { foes = {}, s = 1 })
""", sit="farm")
    assert o and o["ability"] == "slark_dark_pact", o
    o2 = think(hx, """
bot._facing = 225
bot:GetAbilityByName("slark_shadow_dance")._cdLeft = 20
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(500, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o2 and o2["why"] == "pounce out", o2
