"""Bounty Hunter (kl/heroes/bounty_hunter.lua): Track on the heroes in a fight once each (a weak BH forgets Track),
Shadow Walk out and in, Shuriken finish, Jinada harass, Friendly Shadow save."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_bounty_hunter", { team = RAD, loc = V(0, 0), level = 10 })
"""
RET = """
local o = H.think(ctx, "%s")
if o == nil then return nil end
return { ability = o.ability, why = o.why }
"""


def think(hx, body, sit="fight"):
    return table(hx.lua_(SETUP + body + RET % sit))


def test_track_once_then_hit(hx):
    r = table(hx.lua_(SETUP + """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o1 = H.think(ctx, "fight")
ctx.mem.casting = { name = "bounty_hunter_track", at = GameTime(), till = GameTime(), target = ctx.fight.target }
H.advance(0.5)
local o2 = H.think(ctx, "fight")
return { a = o1 and o1.ability, b = o2 and o2.ability }
"""))
    assert r["a"] == "bounty_hunter_track" and r["b"] not in (None, "bounty_hunter_track"), r


def test_weak_bh_forgets_track(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(300, 0) })
return { foes = { v } }
"""
    top = rated_count(hx, "npc_dota_hero_bounty_hunter", scene, "fight", 1, 'o.ability == "bounty_hunter_track"')
    low = rated_count(hx, "npc_dota_hero_bounty_hunter", scene, "fight", 0.05, 'o.ability == "bounty_hunter_track"')
    assert top == 40 and low <= 10, (top, low)


def test_walk_out_when_chased(hx):
    o = think(hx, """
bot._hitAgo = 1
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="retreat")
    assert o and o["why"] == "walk out", o


def test_shuriken_finishes(hx):
    o = think(hx, """
bot:GetAbilityByName("bounty_hunter_track")._cdLeft = 3
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0), hp = 150 })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="gank")
    assert o and o["ability"] == "bounty_hunter_shuriken_toss", o


def test_jinada_harass_in_lane(hx):
    o = think(hx, """
bot:GetAbilityByName("bounty_hunter_track")._cdLeft = 3
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(150, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
""", sit="lane")
    assert o and o["why"] == "jinada harass", o
