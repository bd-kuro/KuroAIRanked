"""Mirana (kl/heroes/mirana.lua): Arrow on a held hero with a clear line, not through creeps (weak ones do), Leap out
facing safety, Moonlight Shadow when the fight is lost, Starfall in fights."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_mirana", { team = RAD, loc = V(0, 0), level = 12 })
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_arrow_clear_line_on_held_hero(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0), stunned = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "sacred arrow", r
    scene = """
bot:GetAbilityByName("mirana_starfall")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(1200, 0), stunned = true })
H.creep(DIRE, V(600, 20))
return { foes = { v } }
"""
    check = 'o.ability == "mirana_arrow"'
    top = rated_count(hx, "npc_dota_hero_mirana", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_mirana", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_leap_out_and_moonlight(hx):
    r = run(hx, """
bot._facing = 225
bot:GetAbilityByName("mirana_invis")._cdLeft = 90
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
return o and o.why
""")
    assert r == "leap out", r
    r2 = run(hx, """
local a = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(-200, 0) })
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a }, s = 1, fight = { shouldFight = false, shouldLeave = true } })
local o = H.think(ctx, "retreat")
return o and o.why
""")
    assert r2 == "moonlight out", r2


def test_starfall_in_a_fight(hx):
    r = run(hx, """
bot:GetAbilityByName("mirana_arrow")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "starfall 1", r
