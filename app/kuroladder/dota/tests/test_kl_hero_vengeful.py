"""Vengeful Spirit (kl/heroes/vengefulspirit.lua): swap save kept, Missile channel / chaser / start of the kill (weak
ones waste it in lane), Swap pulls a lone enemy into her team, Wave of Terror."""
from kl_heroes_common import hx, rated_count, table  # noqa: F401

SETUP = """
H.reset()
local V = H.V
local RAD, DIRE = 2, 3
bot = H.hero("npc_dota_hero_vengefulspirit", { team = RAD, loc = V(0, 0), level = 12 })
"""


def run(hx, body):
    return table(hx.lua_(SETUP + body))


def test_missile_channel_and_chaser(hx):
    r = run(hx, """
local v = H.hero("npc_dota_hero_lion", { team = DIRE, loc = V(600, 0), channeling = true })
ctx = H.ctx(bot, { foes = { v }, s = 1 })
local o = H.think(ctx, "lane") return o and o.why
""")
    assert r == "missile channel", r
    r2 = run(hx, """
local v = H.hero("npc_dota_hero_ursa", { team = DIRE, loc = V(300, 0) })
ctx = H.ctx(bot, { foes = { v }, s = 1, fight = { shouldFight = false } })
local o = H.think(ctx, "retreat") return o and o.why
""")
    assert r2 == "missile chaser", r2


def test_weak_vs_wastes_missile_in_lane(hx):
    scene = """
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(500, 0) })
return { foes = { v } }
"""
    check = 'o.ability == "vengefulspirit_magic_missile"'
    top = rated_count(hx, "npc_dota_hero_vengefulspirit", scene, "lane", 1, check, level=8)
    low = rated_count(hx, "npc_dota_hero_vengefulspirit", scene, "lane", 0.05, check, level=8)
    assert top == 0 and low >= 10, (top, low)


def test_swap_pulls_a_lone_enemy(hx):
    r = run(hx, """
bot:GetAbilityByName("vengefulspirit_magic_missile")._cdLeft = 9
local a = H.hero("npc_dota_hero_axe", { team = RAD, loc = V(-100, 100) })
local b = H.hero("npc_dota_hero_sniper", { team = RAD, loc = V(-150, -100) })
local v = H.hero("npc_dota_hero_lina", { team = DIRE, loc = V(900, 0) })
ctx = H.ctx(bot, { foes = { v }, allies = { a, b }, s = 1 })
local o = H.think(ctx, "fight") return o and o.why
""")
    assert r == "swap pull", r
