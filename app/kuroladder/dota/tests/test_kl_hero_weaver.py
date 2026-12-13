"""Weaver (kl/heroes/weaver.lua): Time Lapse when dying with hp to get back (weak ones with nothing to gain), Swarm
through heroes, Geminate on heroes, Shukuchi out."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_weaver", { team = RAD, loc = V(0, 0), level = 12, damage = 90 })
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_lapse_gives_hp_back(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
bot:GetAbilityByName("weaver_shukuchi")._cdLeft = 9
bot:GetAbilityByName("weaver_the_swarm")._cdLeft = 9
H.think(ctx, "fight")
H.advance(3)
bot._hp = 250 bot._hitAgo = 0.3 ctx.me.hp = 250 ctx.me.hpPct = 250 / 1500 ctx.me.lastHitByHero = 0.3
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "time lapse", r


def test_weak_weavers_lapse_with_nothing_to_gain(hx):
    scene = """
bot._hp = 250 bot._hitAgo = 0.3
bot:GetAbilityByName("weaver_shukuchi")._cdLeft = 9
bot:GetAbilityByName("weaver_the_swarm")._cdLeft = 9
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(200, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "weaver_time_lapse"'
    top = rated_count(hx, "npc_dota_hero_weaver", scene, "fight", 1, check, level=12)
    low = rated_count(hx, "npc_dota_hero_weaver", scene, "fight", 0.05, check, level=12)
    assert top == 0 and low >= 12, (top, low)


def test_swarm_geminate_shukuchi(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(800, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "fight")
return o and o.why
""")
    assert r == "swarm 1", r
    r2 = run(hx, """
bot:GetAbilityByName("weaver_the_swarm")._cdLeft = 9
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "lane")
return o and o.why
""")
    assert r2 == "geminate", r2
    r3 = run(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(400, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat")
return o and o.why
""")
    assert r3 == "shukuchi out", r3
